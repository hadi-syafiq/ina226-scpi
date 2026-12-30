import importlib
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "firmware"))

from calibration import VoltageCalibration
from current_settings import CurrentSettings
from scpi import SCPI


class CurrentSettingsTests(unittest.TestCase):
    def test_default_persistence_and_reference_fine_tuning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "current_settings.json"
            settings = CurrentSettings(str(path))
            self.assertEqual(settings.shunt_ohms, 0.0186)
            self.assertEqual(settings.gain, 1.0)

            settings.set_shunt(0.0372)
            settings.set_reference(500.0, 550.0)
            restored = CurrentSettings(str(path))
            self.assertEqual(restored.shunt_ohms, 0.0372)
            self.assertAlmostEqual(restored.gain, 1.1)

            restored.clear_reference()
            self.assertEqual(CurrentSettings(str(path)).gain, 1.0)

    def test_invalid_settings_and_reference_readings_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CurrentSettings(str(pathlib.Path(directory) / "current.json"))
            for value in (0, -1, 101, float("nan"), float("inf"), True):
                with self.subTest(shunt=value):
                    with self.assertRaises(ValueError):
                        settings.set_shunt(value)
            for measured, reference in (
                (0, 1),
                (100, 0),
                (100, -100),
                (100, 2000),
                (float("nan"), 100),
            ):
                with self.subTest(measured=measured, reference=reference):
                    with self.assertRaises(ValueError):
                        settings.set_reference(measured, reference)
            self.assertEqual(settings.shunt_ohms, 0.0186)
            self.assertEqual(settings.gain, 1.0)

    def test_ina226_uses_configured_shunt_and_gain(self):
        class FakePin:
            def __init__(self, pin):
                self.pin = pin

        class FakeI2C:
            def __init__(self, *args, **kwargs):
                self.registers = {0x01: 7440, 0x02: 3000, 0x06: 0x0008}
                self.read_buffers = []

            def scan(self):
                return [0x40]

            def readfrom_mem_into(self, address, register, buffer):
                self.read_buffers.append(buffer)
                value = self.registers[register]
                buffer[0] = value >> 8
                buffer[1] = value & 0xFF

            def writeto_mem(self, address, register, value):
                pass

        machine = SimpleNamespace(Pin=FakePin, I2C=FakeI2C)
        with tempfile.TemporaryDirectory() as directory:
            settings = CurrentSettings(str(pathlib.Path(directory) / "current.json"))
            with patch.dict(sys.modules, {"machine": machine}):
                sensor_module = importlib.import_module("ina226")
                try:
                    sensor = sensor_module.INA226(settings)
                    self.assertEqual(sensor.sample_period_us, 4232)
                    sensor.sample()
                    self.assertAlmostEqual(sensor.measurements()[1], 1000.0)
                    self.assertEqual(sensor.read_reg(0x01, signed=True), 7440)
                    sensor._i2c.registers[0x01] = 0xFFFF
                    self.assertEqual(sensor.read_reg(0x01, signed=True), -1)
                    self.assertTrue(sensor.is_ready())
                    sensor._i2c.registers[0x06] = 0x0007
                    self.assertFalse(sensor.is_ready())
                    self.assertTrue(all(
                        buffer is sensor._read_buf
                        for buffer in sensor._i2c.read_buffers
                    ))
                    settings.set_shunt(0.0372)
                    self.assertAlmostEqual(sensor.measurements()[1], 500.0)
                    settings.set_reference(500.0, 550.0)
                    self.assertAlmostEqual(sensor.measurements()[1], 550.0)
                    sensor.set_average(16)
                    self.assertEqual(sensor.sample_period_us, 67712)
                finally:
                    sys.modules.pop("ina226", None)


class CurrentScpiTests(unittest.TestCase):
    def test_shunt_commands_and_reference_calibration(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CurrentSettings(str(pathlib.Path(directory) / "current.json"))
            voltage_calibration = VoltageCalibration(str(pathlib.Path(directory) / "voltage.json"))

            class Sensor:
                def measurements(self):
                    current = 500.0 * settings.gain
                    return 12.0, current, 12.0 * current

                def set_average(self, samples):
                    self.average = samples

            scpi = SCPI(Sensor(), voltage_calibration, settings)
            self.assertEqual(scpi.handle("CONF:SHUNT?"), "0.018600000")
            self.assertEqual(scpi.handle("CONF:SHUNT 0.0372"), "OK")
            self.assertEqual(scpi.handle("CAL:CURR 550"), "OK")
            self.assertAlmostEqual(float(scpi.handle("CAL:CURR?")), 1.1)
            self.assertEqual(scpi.handle("MEAS:ALL?"), "12.0000,550.000,6600.000")
            self.assertEqual(scpi.handle("CAL:CURR:CLEAR"), "OK")
            self.assertEqual(scpi.handle("CAL:CURR?"), "1.000000")
            self.assertEqual(scpi.handle("CONF:SHUNT nan"), "ERR:INVALID_SHUNT")

    def test_current_sensor_errors_are_not_reported_as_storage_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = CurrentSettings(str(pathlib.Path(directory) / "current.json"))
            calibration = VoltageCalibration(str(pathlib.Path(directory) / "voltage.json"))

            class Sensor:
                def measurements(self):
                    raise OSError("sensor read failed")

            scpi = SCPI(Sensor(), calibration, settings)
            with self.assertRaisesRegex(OSError, "sensor read failed"):
                scpi.handle("CAL:CURR 100")


if __name__ == "__main__":
    unittest.main()
