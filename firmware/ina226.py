from machine import Pin, I2C

from acquisition_settings import (
    CONVERSION_TIMES_US,
    DEFAULT_CONVERSION_TIME_US,
)


SDA_PIN = 4
SCL_PIN = 3
INA226_ADDR = 0x40
SHUNT_OHMS = 0.1
CONVERSION_MAP = {
    140: 0,
    204: 1,
    332: 2,
    588: 3,
    1100: 4,
    2116: 5,
    4156: 6,
    8244: 7,
}


class INA226:
    def __init__(self, current_settings=None, acquisition_settings=None):
        self._current_settings = current_settings
        self._i2c = I2C(0, scl=Pin(SCL_PIN), sda=Pin(SDA_PIN), freq=400000)
        if INA226_ADDR not in self._i2c.scan():
            raise RuntimeError("INA226 not found! Check SDA/SCL wiring.")
        self._average_samples = 1
        self._conversion_time_us = DEFAULT_CONVERSION_TIME_US
        self._sampled = False
        self._bus_raw = 0
        self._shunt_raw = 0
        self._read_buf = bytearray(2)
        if acquisition_settings is None:
            self.set_average(16)
        else:
            self.set_average(acquisition_settings.average_samples)
            self.set_conversion_time(acquisition_settings.conversion_time_us)

    def read_reg(self, reg, signed=False):
        self._i2c.readfrom_mem_into(INA226_ADDR, reg, self._read_buf)
        value = (self._read_buf[0] << 8) | self._read_buf[1]
        if signed and (value & 0x8000):
            value -= 65536
        return value

    def is_ready(self):
        return bool(self.read_reg(0x06) & 0x0008)

    @property
    def sample_period_us(self):
        return 2 * self._conversion_time_us * self._average_samples

    def sample(self):
        self._bus_raw = self.read_reg(0x02)
        self._shunt_raw = self.read_reg(0x01, signed=True)
        self._sampled = True

    def measurements(self):
        if not self._sampled:
            raise RuntimeError("INA226 has not produced a sample yet")
        bus_v = self._bus_raw * 0.00125
        shunt_v = self._shunt_raw * 0.0000025
        shunt_ohms = SHUNT_OHMS
        gain = 1.0
        if self._current_settings is not None:
            shunt_ohms = self._current_settings.shunt_ohms
            gain = self._current_settings.gain
        curr_ma = (shunt_v / shunt_ohms) * 1000.0 * gain
        return bus_v, curr_ma, bus_v * curr_ma

    def set_average(self, samples):
        avg_map = {1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7}
        if samples not in avg_map:
            raise ValueError("Unsupported averaging sample count")
        self._write_config(avg_map[samples], self._conversion_time_us)
        self._average_samples = samples

    def set_conversion_time(self, conversion_time_us):
        if (
            not isinstance(conversion_time_us, int)
            or isinstance(conversion_time_us, bool)
            or conversion_time_us not in CONVERSION_TIMES_US
        ):
            raise ValueError("Unsupported INA226 conversion time")
        avg_map = {
            1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7
        }
        self._write_config(avg_map[self._average_samples], conversion_time_us)
        self._conversion_time_us = conversion_time_us

    def _write_config(self, average_code, conversion_time_us):
        conversion_code = CONVERSION_MAP[conversion_time_us]
        config = (
            0x4000
            | (average_code << 9)
            | (conversion_code << 6)
            | (conversion_code << 3)
            | 0x0007
        )
        self._i2c.writeto_mem(
            INA226_ADDR, 0x00, bytes([(config >> 8) & 0xFF, config & 0xFF])
        )
