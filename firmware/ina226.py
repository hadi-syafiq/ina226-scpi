from machine import Pin, I2C


SDA_PIN = 4
SCL_PIN = 3
INA226_ADDR = 0x40
SHUNT_OHMS = 0.0186


class INA226:
    def __init__(self, current_settings=None):
        self._current_settings = current_settings
        self._i2c = I2C(0, scl=Pin(SCL_PIN), sda=Pin(SDA_PIN), freq=400000)
        if INA226_ADDR not in self._i2c.scan():
            raise RuntimeError("INA226 not found! Check SDA/SCL wiring.")
        self._average_samples = 1
        self._sampled = False
        self._bus_raw = 0
        self._shunt_raw = 0
        self._read_buf = bytearray(2)
        self.set_average(1)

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
        return 2 * 2116 * self._average_samples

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
        config = 0x4000 | (avg_map[samples] << 9) | 0x016F
        self._i2c.writeto_mem(
            INA226_ADDR, 0x00, bytes([(config >> 8) & 0xFF, config & 0xFF])
        )
        self._average_samples = samples
