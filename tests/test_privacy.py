import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger import (  # noqa: E402
    PrivacyViolation,
    build_evidence_pack,
)


class PrivacyFloorTests(unittest.TestCase):
    def test_cohort_below_ten_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            usage_path = temporary_root / "usage_aggregates.csv"

            with (ROOT / "data" / "usage_aggregates.csv").open(
                "r",
                encoding="utf-8",
                newline="",
            ) as source:
                reader = csv.DictReader(source)
                rows = list(reader)
                fieldnames = reader.fieldnames

            rows[0]["cohort_size"] = "9"
            with usage_path.open(
                "w",
                encoding="utf-8",
                newline="",
            ) as target:
                writer = csv.DictWriter(target, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)

            with self.assertRaisesRegex(
                PrivacyViolation,
                "cohort size 9",
            ):
                build_evidence_pack(
                    usage_path,
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    ROOT / "data" / "baseline_plan.json",
                )

    def test_prompt_content_column_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            usage_path = Path(temporary_directory) / "usage_aggregates.csv"
            original_lines = (
                ROOT / "data" / "usage_aggregates.csv"
            ).read_text(encoding="utf-8").splitlines()
            original_lines[0] += ",prompt_content"
            for index in range(1, len(original_lines)):
                original_lines[index] += ",synthetic prompt"
            usage_path.write_text(
                "\n".join(original_lines) + "\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                PrivacyViolation,
                "prompt_content",
            ):
                build_evidence_pack(
                    usage_path,
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    ROOT / "data" / "baseline_plan.json",
                )

    def test_retention_above_ninety_days_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "baseline_plan.json"
            plan = json.loads(
                (ROOT / "data" / "baseline_plan.json").read_text(
                    encoding="utf-8"
                )
            )
            plan["raw_retention_days"] = 91
            plan_path.write_text(
                json.dumps(plan),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                PrivacyViolation,
                "90 days",
            ):
                build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_nested_person_identifier_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "baseline_plan.json"
            plan = json.loads(
                (ROOT / "data" / "baseline_plan.json").read_text(
                    encoding="utf-8"
                )
            )
            plan["owners"]["employeeEmail"] = "person@example.invalid"
            plan_path.write_text(
                json.dumps(plan),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                PrivacyViolation,
                "employeeEmail",
            ):
                build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_email_inside_rendered_text_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "baseline_plan.json"
            plan = json.loads(
                (ROOT / "data" / "baseline_plan.json").read_text(
                    encoding="utf-8"
                )
            )
            plan["known_confounders"][0]["description"] = (
                "Contact jane.doe@example.invalid before reviewing these results."
            )
            plan_path.write_text(
                json.dumps(plan),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                PrivacyViolation,
                "email address",
            ):
                build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_email_shaped_cohort_identifier_refuses_processing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            usage_path = Path(temporary_directory) / "usage_aggregates.csv"
            original = (
                ROOT / "data" / "usage_aggregates.csv"
            ).read_text(encoding="utf-8")
            usage_path.write_text(
                original.replace("case_ops_alpha", "jane@example.invalid"),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                PrivacyViolation,
                "unsafe cohort identifier",
            ):
                build_evidence_pack(
                    usage_path,
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    ROOT / "data" / "baseline_plan.json",
                )


if __name__ == "__main__":
    unittest.main()
