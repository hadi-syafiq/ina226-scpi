import bluetooth
import struct
import time
from sample_stream import SampleBatchBuffer


DEVICE_NAME = "INA226-SCPI"
_NUS_UUID = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
_RX_UUID = bluetooth.UUID("6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
_TX_UUID = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")
_SAMPLE_UUID = bluetooth.UUID("6E400004-B5A3-F393-E0A9-E50E24DCCA9E")
_NUS_SERVICE = (
    _NUS_UUID,
    (
        (_TX_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_NOTIFY),
        (_RX_UUID, bluetooth.FLAG_WRITE | bluetooth.FLAG_WRITE_NO_RESPONSE),
        (_SAMPLE_UUID, bluetooth.FLAG_READ | bluetooth.FLAG_NOTIFY),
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
        ((self._tx_handle, self._rx_handle, self._sample_handle),) = (
            self._ble.gatts_register_services((_NUS_SERVICE,))
        )
        self._ble.gatts_set_buffer(self._rx_handle, 128, True)
        self._ble.gatts_set_buffer(self._tx_handle, 256, False)
        self._ble.gatts_set_buffer(self._sample_handle, 256, False)
        self._ble.gatts_write(self._tx_handle, b"\x00READY\n")
        self._rx_buf = ""
        self._seq = 0
        self._conn_handle = None
        self._mtu = 23
        self._sample_batch_since = None
        self._commands = []
        self._samples = SampleBatchBuffer()
        self._notify_retry_at = None
        self._max_notify_us = 0
        self._need_adv = True

        nus_bytes = bytes(_NUS_UUID)
        self._adv_data = (bytearray(b"\x02\x01\x06")
                          + struct.pack("BB", len(nus_bytes) + 1, 0x07)
                          + nus_bytes)
        name_bytes = name.encode()
        self._resp_data = struct.pack("BB", len(name_bytes) + 1, 0x09) + name_bytes

    def _irq(self, event, data):
        if event == 1:
            self._conn_handle = data[0]
            print("BLE Connected:", data[0])
        elif event == 2:
            print("BLE Disconnected:", data[0])
            self._rx_buf = ""
            self._commands = []
            self._conn_handle = None
            self._sample_batch_since = None
            self._scpi.streaming = False
            self._samples.clear()
            self._need_adv = True
        elif event == 3:
            _, value_handle = data
            if value_handle == self._rx_handle:
                chunk = self._ble.gatts_read(self._rx_handle).decode("utf-8", "ignore")
                self._rx_buf += chunk
                while "\n" in self._rx_buf:
                    line, self._rx_buf = self._rx_buf.split("\n", 1)
                    print("SCPI RX:", line)
                    self._commands.append(line)
        elif event == 21 and len(data) >= 2:
            self._mtu = data[1]

    def queue_sample(self, voltage, current):
        if self._scpi.streaming and self._conn_handle is not None:
            if len(self._samples) == 0:
                self._sample_batch_since = time.ticks_ms()
            self._samples.push(voltage, current)

    def mark_sample_gap(self, count):
        if self._scpi.streaming and self._conn_handle is not None:
            self._samples.skip(count)

    @property
    def max_notify_us(self):
        return self._max_notify_us

    def reset_notify_max(self):
        self._max_notify_us = 0

    def tick(self):
        if self._need_adv:
            self._need_adv = False
            time.sleep_ms(100)
            self._ble.gap_advertise(
                100_000, adv_data=self._adv_data, resp_data=self._resp_data
            )
            print("Advertising...")
            return

        while self._commands:
            response = self._scpi.handle(self._commands.pop(0))
            if response is not None:
                print("SCPI TX:", response)
                self._seq = (self._seq + 1) % 255
                out = bytes([self._seq]) + (response + "\n").encode("utf-8")
                self._ble.gatts_write(self._tx_handle, out)

        if not self._scpi.streaming or self._conn_handle is None:
            self._samples.clear()
            self._sample_batch_since = None
            return

        now_ms = time.ticks_ms()
        payload_size = max(20, min(253, self._mtu - 3))
        target_count = payload_size // 10
        if len(self._samples) == 0:
            self._sample_batch_since = None
            return
        if (len(self._samples) < target_count
                and self._sample_batch_since is not None
                and time.ticks_diff(now_ms, self._sample_batch_since) < 20):
            return

        packet = self._samples.packet(payload_size)
        if packet is None:
            return
        if self._notify_retry_at is not None and time.ticks_diff(now_ms, self._notify_retry_at) < 0:
            return
        notify_started = time.ticks_us()
        try:
            self._ble.gatts_notify(self._conn_handle, self._sample_handle, packet)
        except OSError:
            self._notify_retry_at = time.ticks_add(now_ms, 20)
            return
        finally:
            notify_us = time.ticks_diff(time.ticks_us(), notify_started)
            if notify_us > self._max_notify_us:
                self._max_notify_us = notify_us
        self._notify_retry_at = None
        self._samples.sent()
        self._sample_batch_since = now_ms if len(self._samples) else None
