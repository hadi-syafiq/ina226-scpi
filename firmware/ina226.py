from machine import Pin, I2C


SDA_PIN = 4
SCL_PIN = 3
INA226_ADDR = 0x40
SHUNT_OHMS = 0.1


class INA226:
    def __init__(self):
        self._i2c = I2C(0, scl=Pin(SCL_PIN), sda=Pin(SDA_PIN), freq=400000)
        if INA226_ADDR not in self._i2c.scan():
            raise RuntimeError("INA226 not found! Check SDA/SCL wiring.")
        self.set_average(64)

    def read_reg(self, reg, signed=False):
        raw = self._i2c.readfrom_mem(INA226_ADDR, reg, 2)
        value = (raw[0] << 8) | raw[1]
        if signed and (value & 0x8000):
            value -= 65536
        return value

    def measurements(self):
        bus_v = self.read_reg(0x02) * 0.00125
        shunt_v = self.read_reg(0x01, signed=True) * 0.0000025
        curr_ma = (shunt_v / SHUNT_OHMS) * 1000.0
        return bus_v, curr_ma, bus_v * curr_ma

    def set_average(self, samples):
        avg_map = {1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7}
        if samples not in avg_map:
            raise ValueError("Unsupported averaging sample count")
        config = 0x4000 | (avg_map[samples] << 9) | 0x016F
        self._i2c.writeto_mem(
            INA226_ADDR, 0x00, bytes([(config >> 8) & 0xFF, config & 0xFF])
        )
