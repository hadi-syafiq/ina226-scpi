import bluetooth
import time
from ble_scpi import BLESCPI
from calibration import VoltageCalibration
from current_settings import CurrentSettings
from ina226 import INA226
from scpi import SCPI


DEVICE_NAME = "INA226-SCPI"
current_settings = CurrentSettings()
sensor = INA226(current_settings)
calibration = VoltageCalibration()
scpi = SCPI(sensor, calibration, current_settings)
server = BLESCPI(bluetooth.BLE(), scpi)
print("BLE SCPI Server '{}' running...".format(DEVICE_NAME))

time.sleep_ms(5)
sensor.sample()
sample_period = sensor.sample_period_us
next_sample = time.ticks_add(time.ticks_us(), sample_period)

while True:
    now = time.ticks_us()
    if time.ticks_diff(now, next_sample) >= 0:
        sample_period = sensor.sample_period_us
        lateness = time.ticks_diff(now, next_sample)
        missed = lateness // sample_period
        if missed:
            server.mark_sample_gap(missed)
        sensor.sample()
        voltage, current, _ = scpi.measurements()
        server.queue_sample(voltage, current)
        next_sample = time.ticks_add(time.ticks_us(), sample_period)
    server.tick()
    if sample_period != sensor.sample_period_us:
        sample_period = sensor.sample_period_us
        next_sample = time.ticks_add(time.ticks_us(), sample_period)
    time.sleep_ms(1)