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


if __name__ == "__main__":
    unittest.main()
