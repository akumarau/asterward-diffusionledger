"""Reproducibility checks for the seeded synthetic enterprise scenarios."""

import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import synthetic_enterprise  # noqa: E402


SCENARIO_ROOT = ROOT / "data" / "scenarios"


def _committed(name: str) -> dict:
    return json.loads((SCENARIO_ROOT / name).read_text(encoding="utf-8"))


class SyntheticScenarioTests(unittest.TestCase):
    def test_committed_inputs_regenerate_from_the_seed(self) -> None:
        files = synthetic_enterprise.scenario_files()
        for name, content in files.items():
            for filename, text in content.items():
                committed = (SCENARIO_ROOT / name / filename).read_bytes()
                self.assertEqual(
                    text.encode("utf-8"),
                    committed.replace(b"\r\n", b"\n"),
                    f"{name}/{filename}",
                )
        self.assertEqual(
            synthetic_enterprise.manifest(files), _committed("manifest.json")
        )

    def test_every_scenario_is_labelled_synthetic(self) -> None:
        self.assertEqual(_committed("manifest.json")["data_classification"], "synthetic")
        for name in synthetic_enterprise.SCENARIOS:
            plan = _committed(f"{name}/plan.json")
            self.assertEqual(plan["data_classification"], "synthetic")

    def test_committed_results_match_a_fresh_pipeline_run(self) -> None:
        committed = _committed("results.json")["scenarios"]
        with tempfile.TemporaryDirectory() as temporary:
            for name in synthetic_enterprise.SCENARIOS:
                fresh = synthetic_enterprise.analyse_scenario(
                    name, Path(temporary) / name
                )
                self.assertEqual(committed[name], fresh, name)

    def test_each_outcome_path_is_exercised(self) -> None:
        results = _committed("results.json")["scenarios"]
        self.assertEqual(results["value_shown"]["grade"], "Moderate")
        self.assertEqual(results["no_effect"]["grade"], "Low")
        prior_trend = results["pre_existing_trend"]
        self.assertEqual(prior_trend["grade"], "Low")
        self.assertIn(
            "confidence.baseline_trend_not_exceeded",
            prior_trend["reason_codes"],
        )
        step = results["step_then_flat"]
        self.assertEqual(step["grade"], "Moderate")
        self.assertNotIn(
            "confidence.review_trend_unfavourable", step["reason_codes"]
        )
        fading = results["fading_step"]
        self.assertEqual(fading["grade"], "Low")
        self.assertIn(
            "confidence.review_trend_unfavourable", fading["reason_codes"]
        )
        mixed = results["mixed_cohort_levels"]
        self.assertEqual(mixed["grade"], "Moderate")
        self.assertIn("confidence.consistency_passed", mixed["reason_codes"])
        self.assertEqual(results["sparse_evidence"]["grade"], "Insufficient")
        self.assertTrue(results["sparse_evidence"]["comparative_metrics_suppressed"])
        refused = results["undersized_cohort"]
        self.assertEqual(refused["outcome"], "refused")
        self.assertNotEqual(refused["exit_code"], 0)
        self.assertFalse(refused["evidence_pack_written"])
        for name, result in results.items():
            if result["outcome"] == "evidence_pack":
                self.assertEqual(result["verify_exit_code"], 0, name)

    def test_robustness_counts_are_complete(self) -> None:
        report = _committed("robustness.json")
        for name in synthetic_enterprise.SCENARIOS:
            self.assertEqual(
                sum(report["scenarios"][name].values()),
                report["runs_per_scenario"],
                name,
            )
        self.assertEqual(
            report["scenarios"]["undersized_cohort"],
            {"Refused": report["runs_per_scenario"]},
        )
        self.assertEqual(
            report["scenarios"]["sparse_evidence"],
            {"Insufficient": report["runs_per_scenario"]},
        )
        self.assertEqual(
            report["scenarios"]["no_effect"],
            {"Low": report["runs_per_scenario"]},
        )

    def test_prior_trend_and_real_effect_rates_stay_within_bounds(self) -> None:
        report = _committed("robustness.json")
        runs = report["runs_per_scenario"]
        false_moderate = report["scenarios"]["pre_existing_trend"].get("Moderate", 0)
        detected = report["scenarios"]["value_shown"].get("Moderate", 0)
        self.assertLess(false_moderate / runs, 0.05)
        self.assertGreater(detected / runs, 0.90)

    def test_committed_step_scenario_has_a_flat_review_slope(self) -> None:
        """The step scenario must keep showing the case the rule was fixed for.

        Under field registry 2.2.0 any review slope at or above zero graded
        Low, so these committed inputs graded Low despite a clear step down.
        """
        from diffusionledger_core.api import (
            analyse_evidence,
            load_cycle_time_rows,
            load_plan,
            load_usage_rows,
        )

        folder = SCENARIO_ROOT / "step_then_flat"
        analysis = analyse_evidence(
            load_usage_rows(folder / "usage.csv"),
            load_cycle_time_rows(folder / "cycle_time.csv"),
            load_plan(folder / "plan.json"),
        )
        association = analysis["association"]
        self.assertGreaterEqual(
            association["review_cycle_time_slope_hours_per_period"], 0
        )
        self.assertTrue(association["review_beyond_baseline_trend"])
        self.assertFalse(association["review_cycle_time_trend_rising"])
        self.assertLess(analysis["changes"]["cycle_time_percent"], -10)
        self.assertEqual(analysis["confidence"]["grade"], "Moderate")

    def test_committed_mixed_level_scenario_needs_cohort_baselines(self) -> None:
        """A pooled baseline median fails these inputs; cohort baselines pass."""
        import statistics

        from diffusionledger_core.api import load_cycle_time_rows, load_plan

        folder = SCENARIO_ROOT / "mixed_cohort_levels"
        plan = load_plan(folder / "plan.json")
        rows = load_cycle_time_rows(folder / "cycle_time.csv")
        baseline = [r for r in rows if r["period"] in plan["baseline_periods"]]
        review = [r for r in rows if r["period"] in plan["review_periods"]]
        pooled_median = statistics.median(
            row["median_cycle_time_hours"] for row in baseline
        )
        pooled = sum(
            row["median_cycle_time_hours"] < pooled_median for row in review
        ) / len(review)
        threshold = plan["thresholds"]["minimum_directional_consistency"]
        self.assertLess(pooled, threshold)
        committed = _committed("results.json")["scenarios"]["mixed_cohort_levels"]
        self.assertGreaterEqual(committed["directional_consistency"], threshold)

    def test_step_fading_and_mixed_level_rates_stay_within_bounds(self) -> None:
        report = _committed("robustness.json")
        runs = report["runs_per_scenario"]
        scenarios = report["scenarios"]
        self.assertGreater(scenarios["step_then_flat"].get("Moderate", 0) / runs, 0.90)
        self.assertEqual(scenarios["fading_step"], {"Low": runs})
        self.assertGreater(
            scenarios["mixed_cohort_levels"].get("Moderate", 0) / runs, 0.85
        )

    def test_few_cohort_rates_stay_within_bounds(self) -> None:
        report = _committed("robustness.json")
        runs = report["runs_per_scenario"]
        scenarios = report["scenarios"]
        self.assertGreater(
            scenarios["few_adopter_cohorts"].get("Moderate", 0) / runs, 0.90
        )
        self.assertLess(
            scenarios["few_cohorts_prior_trend"].get("Moderate", 0) / runs, 0.05
        )
        self.assertLess(
            scenarios["few_cohorts_no_effect"].get("Moderate", 0) / runs, 0.025
        )
        self.assertEqual({"Low", "Moderate"}, set(scenarios["few_cohorts_no_effect"]))

    def test_few_cohort_scenarios_hold_three_adopter_cohorts(self) -> None:
        from diffusionledger_core.api import load_cycle_time_rows

        for name in (
            "few_adopter_cohorts", "few_cohorts_prior_trend", "few_cohorts_no_effect"
        ):
            rows = load_cycle_time_rows(SCENARIO_ROOT / name / "cycle_time.csv")
            with self.subTest(scenario=name):
                self.assertEqual(3, len({row["cohort_id"] for row in rows}))

    def test_own_baseline_trend_basis_recovers_few_cohort_runs(self) -> None:
        """Raw period medians read chance baseline noise as a prior trend.

        Under field registry 2.4.0 the trend statistics used the raw median
        across cohorts for each period. With three cohorts that failed a
        real effect far more often than the own baseline basis does. This
        replays the first 100 sweep runs on both bases.
        """
        from diffusionledger_core.analysis import (
            _baseline_trend_projection,
            _indexed_period_medians,
            _own_baseline_relative,
        )

        def fails(baseline: list[dict], review: list[dict]) -> bool:
            start = _indexed_period_medians(baseline, synthetic_enterprise.BASELINE_PERIODS)
            later = _indexed_period_medians(
                review,
                synthetic_enterprise.REVIEW_PERIODS,
                len(synthetic_enterprise.BASELINE_PERIODS),
            )
            falling = _slope(start) < 0
            beyond = _baseline_trend_projection(start, later)["review_beyond_baseline_trend"]
            return falling and not beyond

        def _slope(points: list[tuple[int, float]]) -> float:
            mean_x = sum(x for x, _ in points) / len(points)
            mean_y = sum(y for _, y in points) / len(points)
            return sum((x - mean_x) * (y - mean_y) for x, y in points)

        name = "few_adopter_cohorts"
        spec = synthetic_enterprise.SCENARIOS[name]
        raw_failures = relative_failures = 0
        for index in range(100):
            _, cycle, _, _ = synthetic_enterprise._build(
                name, spec, synthetic_enterprise.sweep_seed(name, index)
            )
            rows = [
                {
                    "period": parts[0],
                    "cohort_id": parts[1],
                    "median_cycle_time_hours": float(parts[4]),
                }
                for parts in (line.split(",") for line in cycle.splitlines()[1:])
            ]
            baseline = [r for r in rows if r["period"] in synthetic_enterprise.BASELINE_PERIODS]
            review = [r for r in rows if r["period"] in synthetic_enterprise.REVIEW_PERIODS]
            raw_failures += fails(baseline, review)
            relative_failures += fails(*_own_baseline_relative(baseline, review))
        self.assertEqual((27, 6), (raw_failures, relative_failures))

    def test_quality_and_comparison_outcome_paths_are_exercised(self) -> None:
        results = _committed("results.json")["scenarios"]
        self.assertEqual(results["value_shown"]["grade"], "Moderate")
        held = results["quality_held_with_comparison"]
        self.assertEqual(held["grade"], "High")
        self.assertIn("confidence.quality_held", held["reason_codes"])
        self.assertIn("confidence.comparison_favourable", held["reason_codes"])
        self.assertEqual(held["recommended_action_id"], "action.expansion_review")
        worsened = results["quality_worsened"]
        self.assertEqual(worsened["grade"], "Low")
        self.assertIn("confidence.quality_worsened", worsened["reason_codes"])
        self.assertFalse(worsened["quality"]["within_tolerance"])
        shared = results["comparison_shares_improvement"]
        self.assertEqual(shared["grade"], "Moderate")
        self.assertIn("confidence.quality_held", shared["reason_codes"])
        self.assertIn("confidence.comparison_not_favourable", shared["reason_codes"])
        self.assertFalse(
            shared["comparison"]["adopter_improvement_exceeds_twice_comparison"]
        )

    def test_quality_scenarios_reuse_the_value_shown_adopter_rows(self) -> None:
        """Only the quality input and comparison cohorts differ between them."""
        comparison = {
            cohort_id for cohort_id, _, _ in synthetic_enterprise.COMPARISON_COHORTS
        }
        files = synthetic_enterprise.scenario_files()
        for name in (
            "quality_held_with_comparison",
            "quality_worsened",
            "comparison_shares_improvement",
        ):
            for filename in ("usage.csv", "cycle_time.csv"):
                adopter_rows = [
                    line
                    for line in files[name][filename].splitlines()
                    if line.split(",")[1] not in comparison
                ]
                self.assertEqual(
                    files["value_shown"][filename].splitlines(),
                    adopter_rows,
                    f"{name}/{filename}",
                )
            self.assertIn("quality.csv", files[name])
            self.assertEqual(results_change("value_shown"), results_change(name))

    def test_quality_and_comparison_rates_stay_within_bounds(self) -> None:
        report = _committed("robustness.json")
        runs = report["runs_per_scenario"]
        scenarios = report["scenarios"]
        held = scenarios["quality_held_with_comparison"]
        self.assertGreater(held.get("High", 0) / runs, 0.90)
        # Sharing adopter rows means a held quality run is High exactly when
        # the same rows grade Moderate without a quality input, bar the runs
        # where sampled quality noise breaks the tolerance.
        self.assertLessEqual(held.get("High", 0), scenarios["value_shown"]["Moderate"])
        self.assertEqual(scenarios["quality_worsened"], {"Low": runs})
        shared = scenarios["comparison_shares_improvement"]
        self.assertNotIn("High", shared)
        self.assertGreater(shared.get("Moderate", 0) / runs, 0.90)


def results_change(name: str) -> float:
    return _committed("results.json")["scenarios"][name]["changes"]["cycle_time_percent"]


if __name__ == "__main__":
    unittest.main()
