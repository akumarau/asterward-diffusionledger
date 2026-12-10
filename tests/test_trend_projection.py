"""Unit checks for the baseline trend projection used in grading."""

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger_core.analysis import (  # noqa: E402
    _baseline_trend_projection,
    _indexed_period_medians,
)


def _points(values: list[float], offset: int = 0) -> list[tuple[int, float]]:
    return [(offset + index, value) for index, value in enumerate(values)]


class BaselineTrendProjectionTests(unittest.TestCase):
    def test_continuing_trend_is_not_beyond_the_projection(self) -> None:
        baseline = _points([50.0, 49.2, 47.9, 47.1, 46.0, 45.1])
        review = _points([44.1, 42.9, 42.2, 40.8, 40.1, 39.0], offset=6)
        result = _baseline_trend_projection(baseline, review)
        self.assertFalse(result["review_beyond_baseline_trend"])
        self.assertLess(
            abs(result["review_deviation_from_projection_hours"]),
            result["projection_tolerance_hours"],
        )

    def test_drop_below_the_projected_trend_is_detected(self) -> None:
        baseline = _points([50.0, 49.2, 47.9, 47.1, 46.0, 45.1])
        review = _points([38.0, 37.1, 36.2, 34.9, 34.0, 33.1], offset=6)
        result = _baseline_trend_projection(baseline, review)
        self.assertTrue(result["review_beyond_baseline_trend"])
        self.assertLess(
            result["review_deviation_from_projection_hours"],
            -result["projection_tolerance_hours"],
        )

    def test_small_noise_difference_does_not_count(self) -> None:
        baseline = _points([50.0, 48.6, 48.4, 46.8, 46.3, 44.9])
        review = _points([43.8, 43.1, 41.7, 41.2, 39.6, 39.2], offset=6)
        result = _baseline_trend_projection(baseline, review)
        self.assertFalse(result["review_beyond_baseline_trend"])

    def test_fewer_than_three_baseline_periods_cannot_establish_it(self) -> None:
        result = _baseline_trend_projection(
            _points([50.0, 48.0]), _points([40.0, 38.0], offset=2)
        )
        self.assertEqual(
            result,
            {
                "projected_review_cycle_time_hours": None,
                "review_deviation_from_projection_hours": None,
                "projection_tolerance_hours": None,
                "review_beyond_baseline_trend": False,
            },
        )

    def test_missing_periods_keep_their_planned_position(self) -> None:
        rows = [
            {"period": "2026-W01", "median_cycle_time_hours": 50.0},
            {"period": "2026-W03", "median_cycle_time_hours": 48.0},
        ]
        points = _indexed_period_medians(
            rows, ["2026-W01", "2026-W02", "2026-W03"], offset=4
        )
        self.assertEqual(points, [(4, 50.0), (6, 48.0)])


if __name__ == "__main__":
    unittest.main()
