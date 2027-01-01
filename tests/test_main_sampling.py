import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


FIRMWARE = pathlib.Path(__file__).resolve().parents[1] / "firmware"


class StopLoop(Exception):
    pass


class FakeTime:
    def __init__(self):
        self.now = 0

    def ticks_us(self):
        return self.now

    @staticmethod
    def ticks_add(ticks, delta):
        return ticks + delta

    def ticks_diff(self, ticks1, ticks2):
        return ticks1 - ticks2

    def sleep_ms(self, milliseconds):
        self.now += milliseconds * 1000

    def sleep_us(self, microseconds):
        self.now += microseconds


class FakeSensor:
    def __init__(self, sample_period_us, ready_results):
        self.sample_period_us = sample_period_us
        self.ready_results = list(ready_results)
        self.ready_calls = 0
        self.sample_calls = 0
        self.ready_duration_us = 0
        self.sample_duration_us = 0
        self.clock = None

    def is_ready(self):
        self.ready_calls += 1
        self.clock.now += self.ready_duration_us
        if self.ready_results:
            return self.ready_results.pop(0)
        return False

    def sample(self):
        self.sample_calls += 1
        self.clock.now += self.sample_duration_us


class MainSamplingTests(unittest.TestCase):
    def run_main(self, sensor, on_tick, stop_after):
        fake_time = FakeTime()
        sensor.clock = fake_time
        output = []
        namespace = {
            "__name__": "main",
            "print": lambda *values: output.append(" ".join(map(str, values))),
        }
        servers = []

        class FakeServer:
            def __init__(self, ble, scpi):
                self.gaps = []
                self.samples = []
                self.tick_count = 0
                servers.append(self)

            def mark_sample_gap(self, count):
                self.gaps.append(count)

            @property
            def max_notify_us(self):
                return 1800

            def reset_notify_max(self):
                pass

            def queue_sample(self, voltage, current):
                self.samples.append((voltage, current))

            def tick(self):
                self.tick_count += 1
                on_tick(self, namespace)
                if self.tick_count >= stop_after:
                    raise StopLoop

        modules = {
            "bluetooth": SimpleNamespace(BLE=lambda: object()),
            "time": fake_time,
            "ble_scpi": SimpleNamespace(BLESCPI=FakeServer),
            "calibration": SimpleNamespace(VoltageCalibration=lambda: object()),
            "current_settings": SimpleNamespace(CurrentSettings=lambda: object()),
            "acquisition_settings": SimpleNamespace(
                AcquisitionSettings=lambda: SimpleNamespace(conversion_time_us=2116)
            ),
            "ina226": SimpleNamespace(
                INA226=lambda current_settings, acquisition_settings: sensor
            ),
            "scpi": SimpleNamespace(
                SCPI=lambda *args: SimpleNamespace(
                    measurements=lambda: (12.0, 3.0, 36.0)
                )
            ),
        }
        source = (FIRMWARE / "main.py").read_text()
        with patch.dict(sys.modules, modules):
            with self.assertRaises(StopLoop):
                exec(compile(source, str(FIRMWARE / "main.py"), "exec"), namespace)
        return namespace, servers[0], fake_time, output

    def test_not_ready_retries_without_advancing_deadline_or_marking_gap(self):
        sensor = FakeSensor(5000, [False, True])
        observed = {}

        def on_tick(server, namespace):
            if server.tick_count == 10:
                observed["deadline_after_not_ready"] = namespace["next_sample"]
                observed["gaps_after_not_ready"] = list(server.gaps)
                observed["samples_after_not_ready"] = list(server.samples)

        namespace, server, _, _ = self.run_main(sensor, on_tick, stop_after=11)

        self.assertEqual(observed["deadline_after_not_ready"], 5000)
        self.assertEqual(observed["gaps_after_not_ready"], [])
        self.assertEqual(observed["samples_after_not_ready"], [])
        self.assertEqual(sensor.ready_calls, 2)
        self.assertEqual(sensor.sample_calls, 1)
        self.assertEqual(len(server.samples), 1)
        self.assertEqual(server.gaps, [])
        self.assertEqual(namespace["next_sample"], 10000)

    def test_average_change_clears_ready_latch_and_resets_deadline(self):
        sensor = FakeSensor(5000, [True])

        def on_tick(server, namespace):
            if server.tick_count == 1:
                sensor.sample_period_us = 20000

        namespace, server, _, _ = self.run_main(sensor, on_tick, stop_after=2)

        self.assertEqual(namespace["sample_period"], 20000)
        self.assertEqual(namespace["next_sample"], 20000)
        self.assertEqual(sensor.ready_calls, 0)
        self.assertEqual(sensor.sample_calls, 0)
        self.assertEqual(server.samples, [])

    def test_late_ready_sample_marks_only_missed_deadlines(self):
        sensor = FakeSensor(5000, [True])
        sensor.ready_duration_us = 300
        sensor.sample_duration_us = 700

        def on_tick(server, namespace):
            if server.tick_count == 1:
                namespace["time"].now += 11000

        namespace, server, _, output = self.run_main(sensor, on_tick, stop_after=2)

        self.assertEqual(server.gaps, [1])
        self.assertEqual(len(server.samples), 1)
        self.assertEqual(namespace["next_sample"], 15000)
        self.assertTrue(any(
            "GAP n=1 late=6500us tickmax=11000us "
            "readymax=300us readmax=700us notifymax=1800us" in line
            for line in output
        ))


if __name__ == "__main__":
    unittest.main()
