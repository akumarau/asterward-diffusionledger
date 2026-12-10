"""Unit checks for the review trend rule and cohort level consistency."""

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger_core.analysis import (  # noqa: E402
    _directional_consistency,
    _linear_slope,
    _review_slope_tolerance,
    _review_trend_rising,
    analyse_evidence,
)


BASELINE_PERIODS = [f"2026-W{week:02d}" for week in range(1, 7)]
REVIEW_PERIODS = [f"2026-W{week:02d}" for week in range(7, 13)]
FLAT_REASON = "Review cycle time trend was flat or unfavourable."

# Small fixed offsets so period medians scatter without any trend.
BASELINE_LEVELS = [50.0, 50.4, 49.7, 50.2, 49.8, 50.1]


def _plan() -> dict:
    return {
        "baseline_periods": BASELINE_PERIODS,
        "review_periods": REVIEW_PERIODS,
        "thresholds": {
            "minimum_period_coverage_ratio": 0.9,
            "minimum_completed_items_per_window": 100,
            "minimum_directional_consistency": 0.75,
            "minimum_absolute_correlation": 0.5,
        },
        "known_confounders": [],
        "quality_guardrail": {"available": False},
    }


def _rows(review_levels: list[float]) -> tuple[list[dict], list[dict]]:
    usage: list[dict] = []
    cycle: list[dict] = []
    levels = dict(zip(BASELINE_PERIODS, BASELINE_LEVELS))
    levels.update(zip(REVIEW_PERIODS, review_levels))
    for period, level in levels.items():
        in_review = period in REVIEW_PERIODS
        for cohort_id, offset in (("cohort_a", 1.0), ("cohort_b", -1.0)):
            usage.append(
                {
                    "period": period,
                    "cohort_id": cohort_id,
                    "cohort_size": 20,
                    "active_users": 14 if in_review else 5,
                    "usage_events": 50 if in_review else 18,
                }
            )
            cycle.append(
                {
                    "period": period,
                    "cohort_id": cohort_id,
                    "cohort_size": 20,
                    "completed_items": 30,
                    "median_cycle_time_hours": level + offset,
                }
            )
    return usage, cycle


def _analyse(review_levels: list[float]) -> dict:
    usage, cycle = _rows(review_levels)
    return analyse_evidence(usage, cycle, _plan())


class ReviewTrendRuleTests(unittest.TestCase):
    def test_step_down_then_flat_is_not_graded_low(self) -> None:
        analysis = _analyse([43.0, 43.3, 42.8, 43.2, 43.1, 43.3])
        association = analysis["association"]
        self.assertGreaterEqual(
            association["review_cycle_time_slope_hours_per_period"], 0
        )
        self.assertTrue(association["review_beyond_baseline_trend"])
        self.assertFalse(association["review_cycle_time_trend_rising"])
        self.assertEqual(analysis["confidence"]["grade"], "Moderate")
        self.assertNotIn(FLAT_REASON, analysis["confidence"]["reasons"])

    def test_step_down_that_climbs_back_is_graded_low(self) -> None:
        analysis = _analyse([43.0, 44.1, 45.3, 46.2, 47.4, 48.5])
        association = analysis["association"]
        self.assertTrue(association["review_beyond_baseline_trend"])
        self.assertTrue(association["review_cycle_time_trend_rising"])
        self.assertEqual(analysis["confidence"]["grade"], "Low")
        self.assertIn(FLAT_REASON, analysis["confidence"]["reasons"])

    def test_flat_review_without_a_step_is_still_graded_low(self) -> None:
        analysis = _analyse([49.8, 50.1, 49.7, 50.0, 49.9, 50.1])
        association = analysis["association"]
        self.assertGreaterEqual(
            association["review_cycle_time_slope_hours_per_period"], 0
        )
        self.assertFalse(association["review_beyond_baseline_trend"])
        self.assertEqual(analysis["confidence"]["grade"], "Low")
        self.assertIn(FLAT_REASON, analysis["confidence"]["reasons"])

    def test_falling_review_slope_is_unchanged(self) -> None:
        analysis = _analyse([46.0, 45.1, 44.0, 43.2, 42.1, 41.0])
        self.assertLess(
            analysis["association"]["review_cycle_time_slope_hours_per_period"],
            0,
        )
        self.assertEqual(analysis["confidence"]["grade"], "Moderate")
        self.assertNotIn(FLAT_REASON, analysis["confidence"]["reasons"])


class ReviewSlopeToleranceTests(unittest.TestCase):
    def test_fewer_than_three_periods_have_no_tolerance(self) -> None:
        self.assertIsNone(_review_slope_tolerance([44.0, 45.0]))
        self.assertIsNone(_review_slope_tolerance([]))

    def test_exact_line_has_zero_tolerance(self) -> None:
        self.assertEqual(_review_slope_tolerance([40.0, 41.0, 42.0, 43.0]), 0.0)

    def test_noise_slope_stays_inside_the_tolerance(self) -> None:
        values = [43.0, 43.3, 42.8, 43.2, 43.1, 43.3]
        slope = _linear_slope(values)
        tolerance = _review_slope_tolerance(values)
        self.assertGreater(slope, 0)
        self.assertGreater(tolerance, slope)
        self.assertFalse(_review_trend_rising(slope, tolerance))

    def test_rising_needs_a_slope_above_the_tolerance(self) -> None:
        self.assertTrue(_review_trend_rising(1.1, 0.3))
        self.assertFalse(_review_trend_rising(0.3, 0.3))
        self.assertFalse(_review_trend_rising(-0.5, 0.3))
        self.assertFalse(_review_trend_rising(None, None))

    def test_without_a_tolerance_any_positive_slope_is_rising(self) -> None:
        self.assertTrue(_review_trend_rising(0.2, None))
        self.assertFalse(_review_trend_rising(0.0, None))


class CohortBaselineConsistencyTests(unittest.TestCase):
    @staticmethod
    def _row(cohort_id: str, hours: float) -> dict:
        return {"cohort_id": cohort_id, "median_cycle_time_hours": hours}

    def test_each_cohort_is_compared_with_its_own_baseline(self) -> None:
        baseline = [
            self._row("low_level", 30.0),
            self._row("low_level", 31.0),
            self._row("high_level", 70.0),
            self._row("high_level", 71.0),
        ]
        review = [
            self._row("low_level", 27.0),
            self._row("low_level", 26.5),
            self._row("high_level", 63.0),
            self._row("high_level", 62.0),
        ]
        # A pooled baseline median of 50.5 would count only the low cohort.
        self.assertEqual(_directional_consistency(review, baseline), 1.0)

    def test_a_worse_cohort_is_not_hidden_by_a_lower_level(self) -> None:
        baseline = [self._row("low_level", 30.0), self._row("high_level", 70.0)]
        review = [self._row("low_level", 33.0), self._row("high_level", 63.0)]
        # The low cohort got slower but still sits below a pooled median.
        self.assertEqual(_directional_consistency(review, baseline), 0.5)

    def test_equal_to_the_cohort_baseline_is_not_favourable(self) -> None:
        baseline = [self._row("cohort_a", 40.0)]
        review = [self._row("cohort_a", 40.0), self._row("cohort_a", 39.9)]
        self.assertEqual(_directional_consistency(review, baseline), 0.5)

    def test_cohort_without_a_baseline_counts_as_not_favourable(self) -> None:
        baseline = [self._row("cohort_a", 40.0)]
        review = [self._row("cohort_a", 36.0), self._row("new_cohort", 10.0)]
        self.assertEqual(_directional_consistency(review, baseline), 0.5)

    def test_missing_window_gives_no_result(self) -> None:
        self.assertIsNone(_directional_consistency([], [self._row("a", 1.0)]))
        self.assertIsNone(_directional_consistency([self._row("a", 1.0)], []))


if __name__ == "__main__":
    unittest.main()
