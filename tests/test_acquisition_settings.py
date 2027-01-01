import importlib
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "firmware"))

from acquisition_settings import (
    AcquisitionSettings,
    CONVERSION_TIMES_US,
    DEFAULT_CONVERSION_TIME_US,
)
from calibration import VoltageCalibration
from scpi import SCPI


class AcquisitionSettingsTests(unittest.TestCase):
    def test_default_persistence_and_conversion_time_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "acquisition.json"
            settings = AcquisitionSettings(str(path))
            self.assertEqual(settings.conversion_time_us, DEFAULT_CONVERSION_TIME_US)
            self.assertEqual(settings.average_samples, 16)

            for value in CONVERSION_TIMES_US:
                settings.set_conversion_time_us(value)
                restored = AcquisitionSettings(str(path))
                self.assertEqual(restored.conversion_time_us, value)
                self.assertEqual(restored.average_samples, 16)

            for value in (0, 141, 2116.0, True, float("nan")):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        settings.set_conversion_time_us(value)
            for value in (0, 2, 16.0, True, 2048):
                with self.subTest(average=value):
                    with self.assertRaises(ValueError):
                        settings.set_average_samples(value)

            settings.set_average_samples(64)
            restored = AcquisitionSettings(str(path))
            self.assertEqual(restored.average_samples, 64)
            self.assertEqual(restored.conversion_time_us, 8244)

    def test_conversion_only_settings_file_defaults_averaging_for_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "acquisition.json"
            path.write_text('{"conversion_time_us": 588}')
            settings = AcquisitionSettings(str(path))
            self.assertEqual(settings.conversion_time_us, 588)
            self.assertEqual(settings.average_samples, 16)
            settings.set_average_samples(128)
            restored = AcquisitionSettings(str(path))
            self.assertEqual(restored.conversion_time_us, 588)
            self.assertEqual(restored.average_samples, 128)

    def test_scpi_queries_persists_applies_and_rejects_conversion_time(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "acq.json"
            settings = AcquisitionSettings(str(path))
            calibration = VoltageCalibration(str(pathlib.Path(directory) / "voltage.json"))

            class Sensor:
                def set_conversion_time(self, value):
                    self.conversion_time_us = value

                def set_average(self, value):
                    self.average_samples = value

            sensor = Sensor()
            scpi = SCPI(sensor, calibration, acquisition_settings=settings)
            self.assertEqual(scpi.handle("CONF:AVG?"), "16")
            self.assertEqual(scpi.handle("CONF:AVG 64"), "OK")
            self.assertEqual(sensor.average_samples, 64)
            self.assertEqual(scpi.handle("CONF:CONV?"), "2116")
            self.assertEqual(scpi.handle("CONF:CONV 8244"), "OK")
            self.assertEqual(sensor.conversion_time_us, 8244)
            restored = AcquisitionSettings(str(path))
            self.assertEqual(restored.conversion_time_us, 8244)
            self.assertEqual(restored.average_samples, 64)
            for command in ("CONF:AVG 0", "CONF:AVG 3.5", "CONF:AVG 2"):
                with self.subTest(command=command):
                    self.assertEqual(scpi.handle(command), "ERR:INVALID_AVG")
            for command in ("CONF:CONV 0", "CONF:CONV 2116.5", "CONF:CONV 1400"):
                with self.subTest(command=command):
                    self.assertEqual(scpi.handle(command), "ERR:INVALID_CONV")

    def test_sensor_programs_both_conversion_fields_and_sample_period(self):
        class FakePin:
            def __init__(self, pin):
                self.pin = pin

        class FakeI2C:
            def __init__(self, *args, **kwargs):
                self.writes = []

            def scan(self):
                return [0x40]

            def writeto_mem(self, address, register, value):
                self.writes.append((address, register, value))

        with patch.dict(
            sys.modules,
            {"machine": SimpleNamespace(Pin=FakePin, I2C=FakeI2C)},
        ):
            sensor_module = importlib.import_module("ina226")
            try:
                restored_sensor = sensor_module.INA226(
                    acquisition_settings=SimpleNamespace(
                        average_samples=64, conversion_time_us=588
                    )
                )
                self.assertEqual(restored_sensor.sample_period_us, 2 * 588 * 64)
                restored_config = int.from_bytes(
                    restored_sensor._i2c.writes[-1][2], "big"
                )
                self.assertEqual((restored_config >> 9) & 0x7, 3)
                self.assertEqual((restored_config >> 6) & 0x7, 3)
                self.assertEqual((restored_config >> 3) & 0x7, 3)

                sensor = sensor_module.INA226()
                for code, conversion_time in enumerate(CONVERSION_TIMES_US):
                    sensor.set_conversion_time(conversion_time)
                    self.assertEqual(
                        sensor.sample_period_us, 2 * conversion_time * 16
                    )
                    register_value = int.from_bytes(sensor._i2c.writes[-1][2], "big")
                    self.assertEqual((register_value >> 6) & 0x7, code)
                    self.assertEqual((register_value >> 3) & 0x7, code)
                for code, average_samples in enumerate(
                    (1, 4, 16, 64, 128, 256, 512, 1024)
                ):
                    sensor.set_average(average_samples)
                    self.assertEqual(
                        sensor.sample_period_us, 2 * 8244 * average_samples
                    )
                    register_value = int.from_bytes(sensor._i2c.writes[-1][2], "big")
                    self.assertEqual((register_value >> 9) & 0x7, code)
            finally:
                sys.modules.pop("ina226", None)


if __name__ == "__main__":
    unittest.main()
