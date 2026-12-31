import unittest
from stats import mean_value


class MeanTests(unittest.TestCase):
    def test_positive(self):
        self.assertAlmostEqual(mean_value([1.0, 5.0, 6.0]), 4.0)

    def test_negative(self):
        self.assertAlmostEqual(mean_value([-2.0, 0.0, 2.0]), 0.0)

    def test_empty(self):
        with self.assertRaises(ValueError):
            mean_value([])
