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

while True:
    server.tick()
    time.sleep_ms(50)