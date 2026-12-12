import bluetooth
import struct
import time
from machine import Pin, I2C

SDA_PIN = 4
SCL_PIN = 3
INA226_ADDR = 0x40
SHUNT_OHMS = 0.1
DEVICE_NAME = "INA226-SCPI"

i2c = I2C(0, scl=Pin(SCL_PIN), sda=Pin(SDA_PIN), freq=400000)
if INA226_ADDR not in i2c.scan():
    raise RuntimeError("INA226 not found! Check SDA/SCL wiring.")
i2c.writeto_mem(INA226_ADDR, 0x00, bytes([0x47, 0x6F]))

def read_reg(reg, signed=False):
    raw = i2c.readfrom_mem(INA226_ADDR, reg, 2)
    val = (raw[0] << 8) | raw[1]
    if signed and (val & 0x8000):
        val -= 65536
    return val

def get_measurements():
    bus_v = read_reg(0x02, signed=False) * 0.00125
    shunt_v = read_reg(0x01, signed=True) * 0.0000025
    curr_ma = (shunt_v / SHUNT_OHMS) * 1000.0
    pow_mw = bus_v * curr_ma
    return bus_v, curr_ma, pow_mw

def handle_scpi(cmd):
    c = cmd.strip().upper()
    if not c:
        return None
    if c == "*IDN?":
        return "DIY,ESP32C3-INA226,001,1.0"
    elif c in ("MEAS:VOLT?", "MEAS:VOLT:DC?"):
        v, _, _ = get_measurements()
        return f"{v:.4f}"
    elif c in ("MEAS:CURR?", "MEAS:CURR:DC?"):
        _, i, _ = get_measurements()
        return f"{i:.3f}"
    elif c in ("MEAS:POW?", "MEAS:POWER?"):
        _, _, p = get_measurements()
        return f"{p:.3f}"
    elif c == "MEAS:ALL?":
        v, i, p = get_measurements()
        return f"{v:.4f},{i:.3f},{p:.3f}"
    elif c.startswith("CONF:AVG "):
        avg_map = {1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7}
        try:
            n = int(c.split()[1])
            if n in avg_map:
                cfg = 0x4000 | (avg_map[n] << 9) | 0x016F
                i2c.writeto_mem(INA226_ADDR, 0x00, bytes([(cfg >> 8) & 0xFF, cfg & 0xFF]))
                return "OK"
        except Exception:
            pass
        return "ERR:INVALID_AVG"
    return "ERR:UNKNOWN_CMD"

_NUS_UUID  = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
_RX_UUID   = bluetooth.UUID("6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
_TX_UUID   = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")
_CCCD_UUID = bluetooth.UUID(0x2902)

_NUS_SERVICE = (
    _NUS_UUID,
    (
        (_TX_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_NOTIFY, ((_CCCD_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_WRITE),)),
        (_RX_UUID, bluetooth.FLAG_WRITE | bluetooth.FLAG_WRITE_NO_RESPONSE),
    ),
)

class BLESCPI:
    def __init__(self, ble, name=DEVICE_NAME):
        self._ble = ble

        # Set GAP device name BEFORE activating, so Windows shows
        # "INA226-SCPI" instead of the default "mpy-esp32".
        try:
            self._ble.config(gap_name=name)
        except Exception:
            pass

        self._ble.active(True)
        time.sleep_ms(300)

        # ---- IMPORTANT: bonding is intentionally DISABLED ----
        # When bond=True + le_secure=True were enabled, the second-and-later
        # connect from Windows re-used its cached GATT handle for the TX
        # characteristic (0x000F), but the ESP32-C3 NimBLE bond store was
        # out of sync after reboot, so start_notify failed with:
        #     "Could not start notify on 000F: Unreachable"
        # For a simple SCPI bridge, security isn't needed -> run "Just Works".
        try:
            self._ble.config(mtu=256)
        except Exception:
            pass
        try:
            self._ble.config(bond=False)
        except Exception:
            pass

        self._ble.irq(self._irq)
        ((self._tx_handle, self._cccd_handle, self._rx_handle),) = \
            self._ble.gatts_register_services((_NUS_SERVICE,))
        self._ble.gatts_write(self._cccd_handle, b"\x00\x00")
        self._ble.gatts_set_buffer(self._rx_handle, 128, True)
        self._ble.gatts_set_buffer(self._tx_handle, 128, False)
        self._ble.gatts_write(self._tx_handle, b"\x00READY\n")
        self._rx_buf = ""
        self._seq = 0
        self._need_adv = True

        nus_bytes = bytes(_NUS_UUID)
        self._adv_data = (bytearray(b"\x02\x01\x06")
                          + struct.pack("BB", len(nus_bytes) + 1, 0x07)
                          + nus_bytes)
        name_bytes = name.encode()
        self._resp_data = struct.pack("BB", len(name_bytes) + 1, 0x09) + name_bytes

    def _irq(self, event, data):
        if event == 1:
            print("BLE Connected:", data[0])
        elif event == 2:
            print("BLE Disconnected:", data[0])
            self._rx_buf = ""
            self._need_adv = True
        elif event == 3:
            conn_handle, value_handle = data
            if value_handle == self._rx_handle:
                chunk = self._ble.gatts_read(self._rx_handle).decode("utf-8", "ignore")
                self._rx_buf += chunk
                while "\n" in self._rx_buf:
                    line, self._rx_buf = self._rx_buf.split("\n", 1)
                    print("SCPI RX:", line)
                    resp = handle_scpi(line)
                    if resp is not None:
                        print("SCPI TX:", resp)
                        self._seq = (self._seq + 1) % 255
                        out = bytes([self._seq]) + (resp + "\n").encode("utf-8")
                        self._ble.gatts_write(self._tx_handle, out)

    def tick(self):
        if self._need_adv:
            self._need_adv = False
            time.sleep_ms(100)
            self._ble.gap_advertise(100_000, adv_data=self._adv_data, resp_data=self._resp_data)
            print("Advertising...")

ble = bluetooth.BLE()
server = BLESCPI(ble)
print(f"BLE SCPI Server '{DEVICE_NAME}' running...")

while True:
    server.tick()
    time.sleep_ms(50)