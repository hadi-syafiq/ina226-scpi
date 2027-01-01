import math

try:
    import ujson as json
except ImportError:
    import json


CALIBRATION_FILE = "calibration.json"
MAX_POINTS = 10
MAX_VOLTAGE = 36.0
MIN_POINT_SEPARATION = 0.0001


def _valid_voltage(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and not math.isnan(value)
        and not math.isinf(value)
        and 0.0 <= value <= MAX_VOLTAGE
    )


class VoltageCalibration:
    def __init__(self, path=CALIBRATION_FILE):
        self._path = path
        self._points = self._load()

    def _load(self):
        try:
            with open(self._path, "r") as file:
                points = json.load(file)
        except OSError as error:
            if error.args and error.args[0] == 2:
                return []
            raise
        return self._validated_points(points)

    def _validated_points(self, points):
        if not isinstance(points, list) or len(points) > MAX_POINTS:
            raise ValueError("Invalid saved calibration point list")
        validated = []
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("Invalid saved calibration point")
            measured, reference = point
            if not _valid_voltage(measured) or not _valid_voltage(reference):
                raise ValueError("Invalid saved calibration voltage")
            validated.append([float(measured), float(reference)])
        validated.sort(key=lambda point: point[0])
        for index in range(1, len(validated)):
            if validated[index][0] - validated[index - 1][0] < MIN_POINT_SEPARATION:
                raise ValueError("Saved calibration points are too close")
        return validated

    def points(self):
        return self._points

    def add(self, measured, reference):
        if not _valid_voltage(measured) or not _valid_voltage(reference):
            raise ValueError("Voltage must be between 0 and 36 V")
        if len(self._points) >= MAX_POINTS:
            raise ValueError("Calibration supports at most 10 points")
        for point in self._points:
            if abs(point[0] - measured) < MIN_POINT_SEPARATION:
                raise ValueError("A calibration point already exists near this reading")
        updated = self._points + [[float(measured), float(reference)]]
        updated.sort(key=lambda point: point[0])
        self._save(updated)
        self._points = updated

    def clear(self):
        self._save([])
        self._points = []

    def delete(self, index):
        if not isinstance(index, int) or isinstance(index, bool):
            raise ValueError("Calibration point index must be an integer")
        if index < 1 or index > len(self._points):
            raise ValueError("Calibration point index is out of range")
        updated = self._points[:index - 1] + self._points[index:]
        self._save(updated)
        self._points = updated

    def correct(self, measured):
        points = self._points
        if not points:
            return measured
        if len(points) == 1:
            return measured + points[0][1] - points[0][0]

        segment = 0
        if measured >= points[-1][0]:
            segment = len(points) - 2
        else:
            for index in range(len(points) - 1):
                if measured <= points[index + 1][0]:
                    segment = index
                    break

        x1, y1 = points[segment]
        x2, y2 = points[segment + 1]
        return y1 + (measured - x1) * (y2 - y1) / (x2 - x1)

    def _save(self, points):
        with open(self._path, "w") as file:
            file.write(json.dumps(points))
