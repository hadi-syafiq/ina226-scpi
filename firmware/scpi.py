import math


AVG_MAP = {1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7}


class SCPI:
    def __init__(self, sensor, calibration):
        self._sensor = sensor
        self._calibration = calibration

    def handle(self, command):
        command = command.strip()
        upper = command.upper()
        if not upper:
            return None
        if upper == "*IDN?":
            return "DIY,ESP32C3-INA226,001,1.0"
        if upper == "MEAS:VOLT:RAW?":
            return "{:.4f}".format(self._sensor.measurements()[0])
        if upper in ("MEAS:VOLT?", "MEAS:VOLT:DC?"):
            voltage = self._sensor.measurements()[0]
            return "{:.4f}".format(self._calibration.correct(voltage))
        if upper in ("MEAS:CURR?", "MEAS:CURR:DC?"):
            return "{:.3f}".format(self._sensor.measurements()[1])
        if upper in ("MEAS:POW?", "MEAS:POWER?"):
            voltage, current, _ = self._sensor.measurements()
            return "{:.3f}".format(self._calibration.correct(voltage) * current)
        if upper == "MEAS:ALL?":
            voltage, current, _ = self._sensor.measurements()
            voltage = self._calibration.correct(voltage)
            return "{:.4f},{:.3f},{:.3f}".format(
                voltage, current, voltage * current
            )
        if upper == "CAL:POINTS?":
            return ";".join(
                "{:.6f},{:.6f}".format(measured, reference)
                for measured, reference in self._calibration.points()
            )
        if upper.startswith("CAL:ADD "):
            try:
                values = command[8:].split(",")
                if len(values) != 2:
                    return "ERR:INVALID_CAL"
                measured = float(values[0].strip())
                reference = float(values[1].strip())
                if math.isnan(measured) or math.isinf(measured):
                    return "ERR:INVALID_CAL"
                if math.isnan(reference) or math.isinf(reference):
                    return "ERR:INVALID_CAL"
                if len(self._calibration.points()) >= 10:
                    return "ERR:CAL_FULL"
                self._calibration.add(measured, reference)
                return "OK"
            except ValueError:
                return "ERR:INVALID_CAL"
            except OSError:
                return "ERR:CAL_STORAGE"
        if upper == "CAL:CLEAR":
            try:
                self._calibration.clear()
                return "OK"
            except OSError:
                return "ERR:CAL_STORAGE"
        if upper.startswith("CONF:AVG "):
            try:
                samples = int(command.split()[1])
                if samples not in AVG_MAP:
                    return "ERR:INVALID_AVG"
                self._sensor.set_average(samples)
                return "OK"
            except (ValueError, IndexError):
                return "ERR:INVALID_AVG"
        return "ERR:UNKNOWN_CMD"
