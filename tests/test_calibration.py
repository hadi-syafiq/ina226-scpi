import math
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "firmware"))

from calibration import VoltageCalibration
from scpi import SCPI


class VoltageCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.temp_dir.name) / "calibration.json"
        self.calibration = VoltageCalibration(str(self.path))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_empty_one_point_and_persistent_curve(self):
        self.assertEqual(self.calibration.correct(3.25), 3.25)
        self.calibration.add(3.0, 3.1)
        self.assertAlmostEqual(self.calibration.correct(3.25), 3.35)

        self.calibration.add(5.0, 5.2)
        self.assertEqual(self.calibration.points(), [[3.0, 3.1], [5.0, 5.2]])
        self.assertAlmostEqual(self.calibration.correct(4.0), 4.15)
        self.assertAlmostEqual(self.calibration.correct(2.0), 2.05)
        self.assertAlmostEqual(self.calibration.correct(6.0), 6.25)

        restored = VoltageCalibration(str(self.path))
        self.assertEqual(restored.points(), [[3.0, 3.1], [5.0, 5.2]])
        restored.clear()
        self.assertEqual(VoltageCalibration(str(self.path)).points(), [])

    def test_delete_point_preserves_sorted_remaining_points_and_persists(self):
        self.calibration.add(5.0, 5.1)
        self.calibration.add(2.0, 2.1)
        self.calibration.add(8.0, 8.1)

        self.calibration.delete(2)

        expected = [[2.0, 2.1], [8.0, 8.1]]
        self.assertEqual(self.calibration.points(), expected)
        self.assertEqual(VoltageCalibration(str(self.path)).points(), expected)

    def test_delete_rejects_invalid_index(self):
        self.calibration.add(2.0, 2.1)
        for index in (0, 2, -1, 1.5, True):
            with self.subTest(index=index):
                with self.assertRaises(ValueError):
                    self.calibration.delete(index)
        self.assertEqual(self.calibration.points(), [[2.0, 2.1]])

    def test_points_are_sorted_and_invalid_points_rejected(self):
        self.calibration.add(5.0, 5.1)
        self.calibration.add(2.0, 2.1)
        self.assertEqual(self.calibration.points(), [[2.0, 2.1], [5.0, 5.1]])

        for measured, reference in ((2.0, 2.2), (math.nan, 1.0), (1.0, 37.0)):
            with self.subTest(measured=measured, reference=reference):
                with self.assertRaises(ValueError):
                    self.calibration.add(measured, reference)

    def test_ten_point_limit(self):
        for point in range(10):
            self.calibration.add(float(point), float(point))
        with self.assertRaises(ValueError):
            self.calibration.add(10.0, 10.0)


class ScpiCalibrationTests(unittest.TestCase):
    def test_measurement_and_calibration_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            calibration = VoltageCalibration(str(pathlib.Path(directory) / "cal.json"))

            class Sensor:
                def measurements(self):
                    return 3.0, 100.0, 300.0

                def set_average(self, samples):
                    self.average = samples

            scpi = SCPI(Sensor(), calibration)
            self.assertEqual(scpi.handle("MEAS:VOLT:RAW?"), "3.0000")
            self.assertEqual(scpi.handle("MEAS:ALL?"), "3.0000,100.000,300.000")
            self.assertEqual(scpi.handle("STREAM:START"), "OK")
            self.assertTrue(scpi.streaming)
            self.assertEqual(scpi.handle("STREAM:STOP"), "OK")
            self.assertFalse(scpi.streaming)
            self.assertEqual(scpi.handle("CAL:ADD 3.0000,3.1000"), "OK")
            self.assertEqual(scpi.handle("MEAS:ALL?"), "3.1000,100.000,310.000")
            self.assertEqual(scpi.handle("CAL:POINTS?"), "3.000000,3.100000")
            self.assertEqual(scpi.handle("CAL:ADD 5.0000,5.1000"), "OK")
            self.assertEqual(scpi.handle("CAL:DELETE 1"), "OK")
            self.assertEqual(scpi.handle("CAL:POINTS?"), "5.000000,5.100000")
            self.assertEqual(scpi.handle("CAL:DELETE 0"), "ERR:INVALID_CAL_INDEX")
            self.assertEqual(scpi.handle("CAL:DELETE invalid"), "ERR:INVALID_CAL_INDEX")
            self.assertEqual(scpi.handle("CAL:CLEAR"), "OK")
            self.assertEqual(scpi.handle("MEAS:ALL?"), "3.0000,100.000,300.000")
            self.assertEqual(scpi.handle("CAL:ADD nan,3"), "ERR:INVALID_CAL")
            self.assertEqual(scpi.handle("not a command"), "ERR:UNKNOWN_CMD")


if __name__ == "__main__":
    unittest.main()
