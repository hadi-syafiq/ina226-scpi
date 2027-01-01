import math

try:
    import ujson as json
except ImportError:
    import json


SETTINGS_FILE = "acquisition_settings.json"
DEFAULT_CONVERSION_TIME_US = 2116
CONVERSION_TIMES_US = (140, 204, 332, 588, 1100, 2116, 4156, 8244)
DEFAULT_AVERAGE_SAMPLES = 16
AVERAGE_SAMPLE_COUNTS = (1, 4, 16, 64, 128, 256, 512, 1024)


class AcquisitionSettings:
    def __init__(self, path=SETTINGS_FILE):
        self._path = path
        self._conversion_time_us = DEFAULT_CONVERSION_TIME_US
        self._average_samples = DEFAULT_AVERAGE_SAMPLES
        self._load()

    @property
    def conversion_time_us(self):
        return self._conversion_time_us

    @property
    def average_samples(self):
        return self._average_samples

    def set_conversion_time_us(self, value):
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value not in CONVERSION_TIMES_US
        ):
            raise ValueError("Unsupported INA226 conversion time")
        self._save(value, self._average_samples)
        self._conversion_time_us = value

    def set_average_samples(self, value):
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value not in AVERAGE_SAMPLE_COUNTS
        ):
            raise ValueError("Unsupported INA226 averaging sample count")
        self._save(self._conversion_time_us, value)
        self._average_samples = value

    def _load(self):
        try:
            with open(self._path, "r") as file:
                values = json.load(file)
        except OSError as error:
            if error.args and error.args[0] == 2:
                return
            raise
        if not isinstance(values, dict):
            raise ValueError("Invalid saved acquisition settings")
        value = values.get("conversion_time_us")
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or math.isnan(value)
            or math.isinf(value)
            or value not in CONVERSION_TIMES_US
        ):
            raise ValueError("Invalid saved acquisition settings")
        average_samples = values.get("average_samples", DEFAULT_AVERAGE_SAMPLES)
        if (
            not isinstance(average_samples, (int, float))
            or isinstance(average_samples, bool)
            or math.isnan(average_samples)
            or math.isinf(average_samples)
            or average_samples not in AVERAGE_SAMPLE_COUNTS
        ):
            raise ValueError("Invalid saved acquisition settings")
        self._conversion_time_us = int(value)
        self._average_samples = int(average_samples)

    def _save(self, conversion_time_us, average_samples):
        with open(self._path, "w") as file:
            file.write(json.dumps({
                "conversion_time_us": conversion_time_us,
                "average_samples": average_samples,
            }))
