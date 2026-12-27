import math

try:
    import ujson as json
except ImportError:
    import json


SETTINGS_FILE = "current_settings.json"
DEFAULT_SHUNT_OHMS = 0.0186
MIN_SHUNT_OHMS = 0.000001
MAX_SHUNT_OHMS = 100.0
MIN_CURRENT_GAIN = 0.1
MAX_CURRENT_GAIN = 10.0


def _valid_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and not math.isnan(value)
        and not math.isinf(value)
    )


class CurrentSettings:
    def __init__(self, path=SETTINGS_FILE):
        self._path = path
        self._shunt_ohms = DEFAULT_SHUNT_OHMS
        self._gain = 1.0
        self._load()

    @property
    def shunt_ohms(self):
        return self._shunt_ohms

    @property
    def gain(self):
        return self._gain

    def set_shunt(self, shunt_ohms):
        if (
            not _valid_number(shunt_ohms)
            or not MIN_SHUNT_OHMS <= shunt_ohms <= MAX_SHUNT_OHMS
        ):
            raise ValueError("Shunt resistance must be between 0.000001 and 100 ohms")
        self._save(float(shunt_ohms), self._gain)
        self._shunt_ohms = float(shunt_ohms)

    def set_reference(self, measured_ma, reference_ma):
        if (
            not _valid_number(measured_ma)
            or not _valid_number(reference_ma)
            or measured_ma == 0
            or reference_ma == 0
            or measured_ma * reference_ma <= 0
        ):
            raise ValueError("Measured and reference currents must be nonzero and have the same sign")
        gain = self._gain * reference_ma / measured_ma
        if not MIN_CURRENT_GAIN <= gain <= MAX_CURRENT_GAIN:
            raise ValueError("Current correction must be between 0.1 and 10")
        self._save(self._shunt_ohms, gain)
        self._gain = gain

    def clear_reference(self):
        self._save(self._shunt_ohms, 1.0)
        self._gain = 1.0

    def _load(self):
        try:
            with open(self._path, "r") as file:
                values = json.load(file)
        except OSError as error:
            if error.args and error.args[0] == 2:
                return
            raise
        if not isinstance(values, dict):
            raise ValueError("Invalid saved current settings")
        shunt_ohms = values.get("shunt_ohms")
        gain = values.get("gain")
        if (
            not _valid_number(shunt_ohms)
            or not MIN_SHUNT_OHMS <= shunt_ohms <= MAX_SHUNT_OHMS
            or not _valid_number(gain)
            or not MIN_CURRENT_GAIN <= gain <= MAX_CURRENT_GAIN
        ):
            raise ValueError("Invalid saved current settings")
        self._shunt_ohms = float(shunt_ohms)
        self._gain = float(gain)

    def _save(self, shunt_ohms, gain):
        with open(self._path, "w") as file:
            file.write(json.dumps({"shunt_ohms": shunt_ohms, "gain": gain}))
