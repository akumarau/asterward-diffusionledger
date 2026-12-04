import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger import (  # noqa: E402
    DataValidationError,
    attest_pack,
    build_evidence_pack,
    render_markdown,
    verify_pack_integrity,
)


class GoldenEvidencePackTests(unittest.TestCase):
    def _build_pack_with_cycle_values(
        self,
        period_values: dict[str, float],
    ) -> dict:
        with tempfile.TemporaryDirectory() as temporary_directory:
            cycle_path = Path(temporary_directory) / "cycle_time_aggregates.csv"
            with (ROOT / "data" / "cycle_time_aggregates.csv").open(
                "r", encoding="utf-8", newline=""
            ) as source:
                reader = csv.DictReader(source)
                rows = list(reader)
                fieldnames = reader.fieldnames
            for row in rows:
                offset = 1.0 if row["cohort_id"] == "case_ops_alpha" else -1.0
                row["median_cycle_time_hours"] = str(
                    period_values[row["period"]] + offset
                )
            with cycle_path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            return build_evidence_pack(
                ROOT / "data" / "usage_aggregates.csv",
                cycle_path,
                ROOT / "data" / "baseline_plan.json",
            )

    def test_generated_pack_matches_expected_output(self) -> None:
        actual = build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        expected = json.loads(
            (ROOT / "golden" / "expected_evidence_pack.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(expected, actual)
        self.assertEqual("2.0", actual["schema_version"])
        self.assertTrue(verify_pack_integrity(actual)["overall_valid"])

    def test_attestation_binds_the_current_evidence_digest(self) -> None:
        pack = build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack_path = Path(temporary_directory) / "evidence_pack.json"
            pack_path.write_text(json.dumps(pack), encoding="utf-8")
            attested = attest_pack(
                pack_path,
                reviewer_role="finance_reviewer",
                reviewer_reference="FIN_REVIEWER_01",
                decision="revise",
                review_date="2026-09-01",
                reason_code="quality_evidence_required",
            )
        self.assertEqual(
            pack["pack_digest"],
            attested["attestations"][0]["evidence_digest"],
        )
        self.assertTrue(verify_pack_integrity(attested)["overall_valid"])
        attested["attestations"][0]["decision"] = "accept"
        self.assertFalse(verify_pack_integrity(attested)["overall_valid"])

    def test_directional_claim_follows_structured_metrics(self) -> None:
        pack = self._build_pack_with_cycle_values(
            {
                "2026-W23": 30,
                "2026-W24": 31,
                "2026-W25": 32,
                "2026-W26": 33,
                "2026-W27": 40,
                "2026-W28": 41,
                "2026-W29": 42,
                "2026-W30": 43,
            }
        )
        claim = pack["evidence"]["authoritative_claims"][0]
        self.assertEqual("claim.descriptive_cooccurrence", claim["template_id"])
        self.assertEqual(
            "Aggregate usage increased while median cohort period cycle time increased.",
            claim["text"],
        )

    def test_insufficient_evidence_suppresses_comparative_metrics(self) -> None:
        plan = json.loads(
            (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
        )
        plan["thresholds"]["minimum_completed_items_per_window"] = 400
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "baseline_plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            pack = build_evidence_pack(
                ROOT / "data" / "usage_aggregates.csv",
                ROOT / "data" / "cycle_time_aggregates.csv",
                plan_path,
            )
        analysis = pack["evidence"]["analysis"]
        self.assertTrue(analysis["comparative_metrics_suppressed"])
        self.assertIsNone(analysis["baseline"]["usage"])
        self.assertEqual(
            "claim.no_comparison",
            pack["evidence"]["authoritative_claims"][0]["template_id"],
        )
        markdown = render_markdown(pack)
        self.assertNotIn("38.1%", markdown)
        self.assertIn(
            "Configured evidence was insufficient for a comparative conclusion.",
            markdown,
        )

    def test_currency_values_must_match_supplied_exchange_rate(self) -> None:
        plan = json.loads(
            (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
        )
        plan["financial_context"]["usd"]["amount"] = 780000
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "baseline_plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(DataValidationError, "conflict"):
                build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_worsening_or_preexisting_trends_lower_confidence(self) -> None:
        cases = (
            {
                "2026-W23": 50,
                "2026-W24": 49,
                "2026-W25": 48,
                "2026-W26": 47,
                "2026-W27": 46,
                "2026-W28": 45,
                "2026-W29": 44,
                "2026-W30": 43,
            },
            {
                "2026-W23": 60,
                "2026-W24": 59,
                "2026-W25": 58,
                "2026-W26": 57,
                "2026-W27": 40,
                "2026-W28": 45,
                "2026-W29": 50,
                "2026-W30": 55,
            },
        )
        for values in cases:
            with self.subTest(values=values):
                confidence = self._build_pack_with_cycle_values(values)["evidence"][
                    "analysis"
                ]["confidence"]
                self.assertEqual("Low", confidence["grade"])

    def test_basic_validation_errors_remain_governed(self) -> None:
        plan = json.loads(
            (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
        )
        cases = (
            ("raw_retention_days", 90.9, "integer"),
            ("baseline_periods", list(reversed(plan["baseline_periods"])), "chronological"),
        )
        for field, value, message in cases:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                changed = dict(plan)
                changed[field] = value
                path = Path(directory) / "plan.json"
                path.write_text(json.dumps(changed), encoding="utf-8")
                with self.assertRaisesRegex(DataValidationError, message):
                    build_evidence_pack(
                        ROOT / "data" / "usage_aggregates.csv",
                        ROOT / "data" / "cycle_time_aggregates.csv",
                        path,
                    )


if __name__ == "__main__":
    unittest.main()
