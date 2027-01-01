import importlib
import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "firmware"))

from sample_stream import decode_sample_packet


class FakeTime:
    now = 0

    @classmethod
    def ticks_us(cls):
        return cls.now * 1000

    @classmethod
    def sleep_ms(cls, milliseconds):
        cls.now += milliseconds

    @classmethod
    def ticks_ms(cls):
        return cls.now

    @staticmethod
    def ticks_diff(first, second):
        return first - second

    @staticmethod
    def ticks_add(first, second):
        return first + second


class FakeBLE:
    def __init__(self):
        self.writes = {}
        self.notifications = []

    def config(self, **kwargs):
        pass

    def active(self, enabled):
        pass

    def irq(self, handler):
        self.handler = handler

    def gatts_register_services(self, services):
        self.services = services
        return ((10, 12, 13),)

    def gatts_write(self, handle, value):
        self.writes[handle] = value

    def gatts_set_buffer(self, *args):
        pass

    def gap_advertise(self, *args, **kwargs):
        pass

    def gatts_read(self, handle):
        return b"STREAM:START\n"

    def gatts_notify(self, connection, handle, value):
        self.notifications.append((connection, handle, value))
        FakeTime.now += 3


class BLEStreamTests(unittest.TestCase):
    def test_stream_control_and_sample_notifications_keep_scpi_separate(self):
        def make_uuid(value):
            if isinstance(value, str):
                return bytes.fromhex(value.replace("-", ""))
            return value

        fake_bluetooth = SimpleNamespace(
            UUID=make_uuid,
            FLAG_READ=1,
            FLAG_NOTIFY=2,
            FLAG_WRITE=4,
            FLAG_WRITE_NO_RESPONSE=8,
        )
        fake_time = type("FakeTimeModule", (), {
            "sleep_ms": staticmethod(FakeTime.sleep_ms),
            "ticks_ms": staticmethod(FakeTime.ticks_ms),
            "ticks_us": staticmethod(FakeTime.ticks_us),
            "ticks_diff": staticmethod(FakeTime.ticks_diff),
            "ticks_add": staticmethod(FakeTime.ticks_add),
        })
        fake_ble = FakeBLE()

        class Scpi:
            streaming = False

            def handle(self, command):
                if command == "STREAM:START":
                    self.streaming = True
                    return "OK"
                return "ERR:UNKNOWN_CMD"

        with patch.dict(sys.modules, {"bluetooth": fake_bluetooth, "time": fake_time}):
            module = importlib.import_module("ble_scpi")
            try:
                server = module.BLESCPI(fake_ble, Scpi())
                server.tick()
                server._irq(1, (7,))
                server._irq(21, (7, 256))
                server._irq(3, (7, 12))
                server.tick()
                self.assertEqual(fake_ble.writes[10], b"\x01OK\n")

                for index in range(6):
                    server.queue_sample(12.5 + index, 250.0 + index)
                server.tick()
                self.assertEqual(fake_ble.notifications, [])
                FakeTime.sleep_ms(20)
                server.tick()
                connection, handle, packet = fake_ble.notifications[0]
                samples, flags = decode_sample_packet(packet)
                self.assertEqual((connection, handle, flags), (7, 13, 0))
                self.assertEqual(len(samples), 6)
                self.assertEqual(samples[-1][1:], (17.5, 255.0))
                self.assertEqual(server.max_notify_us, 3000)
                server.reset_notify_max()
                self.assertEqual(server.max_notify_us, 0)
            finally:
                sys.modules.pop("ble_scpi", None)


if __name__ == "__main__":
    unittest.main()
