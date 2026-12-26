import bluetooth
import struct
import time


DEVICE_NAME = "INA226-SCPI"
_NUS_UUID = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
_RX_UUID = bluetooth.UUID("6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
_TX_UUID = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")
_CCCD_UUID = bluetooth.UUID(0x2902)
_NUS_SERVICE = (
    _NUS_UUID,
    (
        (_TX_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_NOTIFY,
         ((_CCCD_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_WRITE),)),
        (_RX_UUID, bluetooth.FLAG_WRITE | bluetooth.FLAG_WRITE_NO_RESPONSE),
    ),
)


class BLESCPI:
    def __init__(self, ble, scpi, name=DEVICE_NAME):
        self._ble = ble
        self._scpi = scpi
        try:
            self._ble.config(gap_name=name)
        except Exception:
            pass

        self._ble.active(True)
        time.sleep_ms(300)
        try:
            self._ble.config(mtu=256)
        except Exception:
            pass
        try:
            self._ble.config(bond=False)
        except Exception:
            pass

        self._ble.irq(self._irq)
        ((self._tx_handle, self._cccd_handle, self._rx_handle),) = (
            self._ble.gatts_register_services((_NUS_SERVICE,))
        )
        self._ble.gatts_write(self._cccd_handle, b"\x00\x00")
        self._ble.gatts_set_buffer(self._rx_handle, 128, True)
        self._ble.gatts_set_buffer(self._tx_handle, 256, False)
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
            _, value_handle = data
            if value_handle == self._rx_handle:
                chunk = self._ble.gatts_read(self._rx_handle).decode("utf-8", "ignore")
                self._rx_buf += chunk
                while "\n" in self._rx_buf:
                    line, self._rx_buf = self._rx_buf.split("\n", 1)
                    print("SCPI RX:", line)
                    response = self._scpi.handle(line)
                    if response is not None:
                        print("SCPI TX:", response)
                        self._seq = (self._seq + 1) % 255
                        out = bytes([self._seq]) + (response + "\n").encode("utf-8")
                        self._ble.gatts_write(self._tx_handle, out)

    def tick(self):
        if self._need_adv:
            self._need_adv = False
            time.sleep_ms(100)
            self._ble.gap_advertise(
                100_000, adv_data=self._adv_data, resp_data=self._resp_data
            )
            print("Advertising...")
