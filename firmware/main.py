import bluetooth
import time
from ble_scpi import BLESCPI
from acquisition_settings import AcquisitionSettings
from calibration import VoltageCalibration
from current_settings import CurrentSettings
from ina226 import INA226
from scpi import SCPI


DEVICE_NAME = "INA226-SCPI"
current_settings = CurrentSettings()
acquisition_settings = AcquisitionSettings()
sensor = INA226(current_settings, acquisition_settings)
calibration = VoltageCalibration()
scpi = SCPI(sensor, calibration, current_settings, acquisition_settings)
server = BLESCPI(bluetooth.BLE(), scpi)
print("BLE SCPI Server '{}' running...".format(DEVICE_NAME))

sample_period = sensor.sample_period_us
next_sample = time.ticks_add(time.ticks_us(), sample_period)
max_server_tick_us = 0
max_ready_us = 0
max_sample_us = 0

while True:
    now = time.ticks_us()
    gap_report = None
    if time.ticks_diff(now, next_sample) >= 0:
        ready_started = time.ticks_us()
        ready = sensor.is_ready()
        ready_us = time.ticks_diff(time.ticks_us(), ready_started)
        if ready_us > max_ready_us:
            max_ready_us = ready_us
    else:
        ready = False

    if ready:
        lateness = time.ticks_diff(time.ticks_us(), next_sample)
        missed = lateness // sample_period
        if missed:
            gap_report = (missed, lateness)
            server.mark_sample_gap(missed)
        sample_started = time.ticks_us()
        sensor.sample()
        sample_us = time.ticks_diff(time.ticks_us(), sample_started)
        if sample_us > max_sample_us:
            max_sample_us = sample_us
        voltage, current, _ = scpi.measurements()
        server.queue_sample(voltage, current)
        next_sample = time.ticks_add(next_sample, sample_period * (1 + missed))
        if gap_report is not None:
            print(
                "GAP n={} late={}us tickmax={}us readymax={}us "
                "readmax={}us notifymax={}us".format(
                    gap_report[0],
                    gap_report[1],
                    max_server_tick_us,
                    max_ready_us,
                    max_sample_us,
                    server.max_notify_us,
                )
            )
        max_server_tick_us = 0
        max_ready_us = 0
        max_sample_us = 0
        server.reset_notify_max()

    server_tick_started = time.ticks_us()
    server.tick()
    server_tick_us = time.ticks_diff(time.ticks_us(), server_tick_started)
    if server_tick_us > max_server_tick_us:
        max_server_tick_us = server_tick_us

    # Check if SCPI changed averaging/conversion time during server.tick()
    new_period = sensor.sample_period_us
    if new_period != sample_period:
        sample_period = new_period
        next_sample = time.ticks_add(time.ticks_us(), sample_period)

    remaining = time.ticks_diff(next_sample, time.ticks_us())
    if remaining > 1500:
        time.sleep_ms(1)
    else:
        time.sleep_us(200)
