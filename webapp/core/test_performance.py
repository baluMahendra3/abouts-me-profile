from decimal import Decimal

from django.test import SimpleTestCase

from core.performance import summarize_slow_4g_lcp


class PerformanceTargetTests(SimpleTestCase):
    def test_exact_target_counts_three_seconds_as_passing(self):
        summary = summarize_slow_4g_lcp([0, 1000, 3000, 3001])
        self.assertEqual((summary.measured, summary.within_target), (4, 3))
        self.assertTrue(summary.meets_target)

    def test_below_target_and_empty_measurements(self):
        summary = summarize_slow_4g_lcp([1000, 3000, 3001, 5000])
        self.assertEqual((summary.measured, summary.within_target), (4, 2))
        self.assertFalse(summary.meets_target)
        empty = summarize_slow_4g_lcp([])
        self.assertEqual((empty.measured, empty.within_target), (0, 0))
        self.assertIsNone(empty.meets_target)

    def test_fractional_milliseconds_are_not_rounded_into_the_target(self):
        summary = summarize_slow_4g_lcp([3000.0, 3000.0001, Decimal("3000.0000000001")])
        self.assertEqual((summary.measured, summary.within_target), (3, 1))
        self.assertFalse(summary.meets_target)

    def test_invalid_measurements_fail_instead_of_skewing_the_result(self):
        for value in (-1, True, None, "3000", float("nan"), float("inf"), Decimal("NaN")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                summarize_slow_4g_lcp([1000, value])
