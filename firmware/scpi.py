import math


AVG_MAP = {1: 0, 4: 1, 16: 2, 64: 3, 128: 4, 256: 5, 512: 6, 1024: 7}


class SCPI:
    def __init__(
        self, sensor, calibration, current_settings=None, acquisition_settings=None
    ):
        self._sensor = sensor
        self._calibration = calibration
        self._current_settings = current_settings
        self._acquisition_settings = acquisition_settings
        self.streaming = False

    def measurements(self):
        voltage, current, _ = self._sensor.measurements()
        voltage = self._calibration.correct(voltage)
        return voltage, current, voltage * current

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
            return "{:.3f}".format(self.measurements()[2])
        if upper == "MEAS:ALL?":
            voltage, current, power = self.measurements()
            return "{:.4f},{:.3f},{:.3f}".format(
                voltage, current, power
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
        if upper.startswith("CAL:DELETE "):
            try:
                index = int(command[len("CAL:DELETE "):].strip())
                self._calibration.delete(index)
                return "OK"
            except ValueError:
                return "ERR:INVALID_CAL_INDEX"
            except OSError:
                return "ERR:CAL_STORAGE"
        if self._current_settings is not None:
            if upper == "CONF:SHUNT?":
                return "{:.9f}".format(self._current_settings.shunt_ohms)
            if upper.startswith("CONF:SHUNT "):
                try:
                    value = float(command[len("CONF:SHUNT "):].strip())
                    self._current_settings.set_shunt(value)
                    return "OK"
                except ValueError:
                    return "ERR:INVALID_SHUNT"
                except OSError:
                    return "ERR:CAL_STORAGE"
            if upper == "CAL:CURR?":
                return "{:.6f}".format(self._current_settings.gain)
            if upper.startswith("CAL:CURR "):
                try:
                    reference_ma = float(command[len("CAL:CURR "):].strip())
                except ValueError:
                    return "ERR:INVALID_CURR_CAL"
                measured_ma = self._sensor.measurements()[1]
                try:
                    self._current_settings.set_reference(measured_ma, reference_ma)
                    return "OK"
                except ValueError:
                    return "ERR:INVALID_CURR_CAL"
                except OSError:
                    return "ERR:CAL_STORAGE"
            if upper == "CAL:CURR:CLEAR":
                try:
                    self._current_settings.clear_reference()
                    return "OK"
                except OSError:
                    return "ERR:CAL_STORAGE"
        if self._acquisition_settings is not None:
            if upper == "CONF:AVG?":
                return str(self._acquisition_settings.average_samples)
            if upper == "CONF:CONV?":
                return str(self._acquisition_settings.conversion_time_us)
            if upper.startswith("CONF:CONV "):
                try:
                    value = int(command[len("CONF:CONV "):].strip())
                    self._acquisition_settings.set_conversion_time_us(value)
                except (ValueError, IndexError):
                    return "ERR:INVALID_CONV"
                except OSError:
                    return "ERR:CONV_STORAGE"
                self._sensor.set_conversion_time(value)
                return "OK"
        if upper.startswith("CONF:AVG "):
            try:
                samples = int(command.split()[1])
                if samples not in AVG_MAP:
                    return "ERR:INVALID_AVG"
            except (ValueError, IndexError):
                return "ERR:INVALID_AVG"
            if self._acquisition_settings is not None:
                try:
                    self._acquisition_settings.set_average_samples(samples)
                except ValueError:
                    return "ERR:INVALID_AVG"
                except OSError:
                    return "ERR:AVG_STORAGE"
            self._sensor.set_average(samples)
            return "OK"
        if upper == "STREAM:START":
            self.streaming = True
            return "OK"
        if upper == "STREAM:STOP":
            self.streaming = False
            return "OK"
        return "ERR:UNKNOWN_CMD"
