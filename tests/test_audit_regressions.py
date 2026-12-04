import contextlib
import copy
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import diffusionledger as ledger  # noqa: E402
from diffusionledger_core import cli as cli_module  # noqa: E402
from diffusionledger_core import evidence as evidence_module  # noqa: E402
from diffusionledger_core import storage as storage_module  # noqa: E402







def _baseline_plan() -> dict:
    return json.loads(
        (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
    )


def _write_plan(directory: Path, plan: dict) -> Path:
    path = directory / "baseline_plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def _set_nested(value: dict, path: tuple[object, ...], replacement: object) -> None:
    target = value
    for part in path[:-1]:
        target = target[part]  # type: ignore[index]
    target[path[-1]] = replacement  # type: ignore[index]


def _rehash_attacker_controlled_pack(pack: dict) -> dict:
    forged = copy.deepcopy(pack)
    forged["pack_digest"] = ledger.canonical_digest(forged["evidence"])
    return forged


def _narrator_command(script: Path, *arguments: str) -> str:
    quoted = [f'"{sys.executable}"', f'"{script}"']
    quoted.extend(f'"{argument}"' for argument in arguments)
    return " ".join(quoted)


def _run_cli(*arguments: object, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONINTMAXSTRDIGITS"] = "4300"
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "diffusionledger.py"),
            *(str(argument) for argument in arguments),
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
        env=environment,
    )


def _hostile_json_payloads() -> tuple[tuple[str, bytes, str], ...]:
    depth = max(5_000, (sys.getrecursionlimit() + 1) * 5)
    recursion_marker = "HOSTILE_RECURSION_PAYLOAD"
    recursive_json = (
        (b"[" * depth)
        + json.dumps(recursion_marker).encode("ascii")
        + (b"]" * depth)
    )
    oversized_integer = b"7" + (b"9" * 4_999)
    return (
        ("recursive JSON", recursive_json, recursion_marker),
        ("5,000-digit integer", oversized_integer, "9" * 256),
    )


class _FakeProcess:
    def __init__(
        self,
        stdout: bytes = b"",
        stderr: bytes = b"",
        returncode: int = 0,
        times_out: bool = False,
    ) -> None:
        self.stdin = io.BytesIO()
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.returncode = returncode
        self._times_out = times_out
        self._killed = False

    def wait(self, timeout=None):
        if self._times_out and timeout is not None and not self._killed:
            raise subprocess.TimeoutExpired(
                ["narrator", "--token", "SECRET_ARGUMENT"],
                timeout,
                output="SECRET_STDOUT",
                stderr="SECRET_STDERR",
            )
        return self.returncode

    def kill(self) -> None:
        self._killed = True
        self.returncode = 1


class AuditRegressionTests(unittest.TestCase):
    def _assert_analyse_cli_rejects_without_artifacts(self, plan: dict) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            plan_path = _write_plan(temporary_root, plan)
            output = temporary_root / "analysis-output"
            output.mkdir()
            for name in ("evidence_pack.json", "evidence_pack.md"):
                (output / name).write_text("stale success", encoding="utf-8")

            result = _run_cli(
                "analyse",
                "--usage",
                ROOT / "data" / "usage_aggregates.csv",
                "--cycle-time",
                ROOT / "data" / "cycle_time_aggregates.csv",
                "--plan",
                plan_path,
                "--output",
                output,
                cwd=temporary_root,
            )

            self.assertEqual(3, result.returncode)
            self.assertEqual("", result.stdout)
            self.assertIn("Data validation failed:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual([], list(output.iterdir()))

    def _assert_rehashed_pack_is_not_reviewable(self, pack: dict) -> None:
        forged = _rehash_attacker_controlled_pack(pack)
        checks = ledger.verify_pack_integrity(forged)
        self.assertTrue(checks["evidence_digest_valid"])
        self.assertFalse(checks["schema_valid"])
        self.assertFalse(checks["overall_valid"])

        with tempfile.TemporaryDirectory() as temporary_directory:
            pack_path = Path(temporary_directory) / "forged.json"
            pack_path.write_text(json.dumps(forged), encoding="utf-8")
            with self.assertRaisesRegex(
                ledger.AttestationError,
                "integrity failed",
            ):
                ledger.attest_pack(
                    pack_path,
                    reviewer_role="finance_reviewer",
                    reviewer_reference="FIN_REVIEWER_01",
                    decision="reject",
                    review_date="2026-09-01",
                    reason_code="quality_evidence_required",
                )

    def _assert_cli_pack_is_reviewable(self, pack: dict) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            pack_path = temporary_root / "pack.json"
            pack_path.write_text(json.dumps(pack), encoding="utf-8")

            verify = _run_cli(
                "verify",
                "--pack",
                pack_path,
                cwd=temporary_root,
            )
            self.assertEqual(0, verify.returncode, verify.stderr)
            self.assertIn("Overall integrity: PASS", verify.stdout)
            self.assertEqual("", verify.stderr)

            output_path = temporary_root / "attested.json"
            attest = _run_cli(
                "attest",
                "--pack",
                pack_path,
                "--reviewer-role",
                "finance_reviewer",
                "--reviewer-reference",
                "FIN_REVIEWER_01",
                "--decision",
                "revise",
                "--review-date",
                "2026-09-01",
                "--reason-code",
                "quality_evidence_required",
                "--output",
                output_path,
                cwd=temporary_root,
            )
            self.assertEqual(0, attest.returncode, attest.stderr)
            self.assertEqual("", attest.stderr)
            self.assertTrue(output_path.is_file())
            self.assertTrue(output_path.with_suffix(".md").is_file())
            attested = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertTrue(ledger.verify_pack_integrity(attested)["overall_valid"])

    def _assert_rehashed_pack_cli_is_rejected(self, pack: dict) -> None:
        forged = _rehash_attacker_controlled_pack(pack)
        checks = ledger.verify_pack_integrity(forged)
        self.assertTrue(checks["evidence_digest_valid"])
        self.assertFalse(checks["schema_valid"])
        self.assertFalse(checks["overall_valid"])

        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            pack_path = temporary_root / "forged.json"
            pack_path.write_text(json.dumps(forged), encoding="utf-8")

            verify = _run_cli(
                "verify",
                "--pack",
                pack_path,
                cwd=temporary_root,
            )
            self.assertEqual(5, verify.returncode)
            self.assertIn("Integrity verification failed:", verify.stderr)
            self.assertNotIn("Traceback", verify.stdout + verify.stderr)
            self.assertNotIn("Overall integrity: PASS", verify.stdout)

            output_path = temporary_root / "attested.json"
            markdown_path = output_path.with_suffix(".md")
            output_path.write_text("stale success", encoding="utf-8")
            markdown_path.write_text("stale success", encoding="utf-8")
            attest = _run_cli(
                "attest",
                "--pack",
                pack_path,
                "--reviewer-role",
                "finance_reviewer",
                "--reviewer-reference",
                "FIN_REVIEWER_01",
                "--decision",
                "reject",
                "--review-date",
                "2026-09-01",
                "--reason-code",
                "quality_evidence_required",
                "--output",
                output_path,
                cwd=temporary_root,
            )
            self.assertEqual(4, attest.returncode)
            self.assertIn("Attestation failed:", attest.stderr)
            self.assertNotIn("Traceback", attest.stdout + attest.stderr)
            self.assertFalse(output_path.exists())
            self.assertFalse(markdown_path.exists())

    def _build_coverage_boundary_pack(
        self,
        directory: Path,
        coverage_threshold: float,
        minimum_completed_items: int | None = None,
    ) -> dict:
        cycle_path = directory / "cycle_time_aggregates.csv"
        with (ROOT / "data" / "cycle_time_aggregates.csv").open(
            "r",
            encoding="utf-8",
            newline="",
        ) as source:
            reader = csv.DictReader(source)
            rows = list(reader)
            fieldnames = reader.fieldnames
        rows = [
            row
            for row in rows
            if not (
                row["period"] == "2026-W30"
                and row["cohort_id"] == "case_ops_beta"
            )
        ]
        with cycle_path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        plan = _baseline_plan()
        plan["thresholds"]["minimum_period_coverage_ratio"] = coverage_threshold
        if minimum_completed_items is not None:
            plan["thresholds"][
                "minimum_completed_items_per_window"
            ] = minimum_completed_items
        return ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            cycle_path,
            _write_plan(directory, plan),
        )

    def _build_sparse_review_pack(
        self,
        directory: Path,
        review_pair_count: int,
    ) -> dict:
        plan = _baseline_plan()
        review_periods = set(plan["review_periods"])
        with (ROOT / "data" / "usage_aggregates.csv").open(
            "r",
            encoding="utf-8",
            newline="",
        ) as source:
            usage_reader = csv.DictReader(source)
            usage_rows = list(usage_reader)
            usage_fields = usage_reader.fieldnames
        review_keys = [
            (row["period"], row["cohort_id"])
            for row in usage_rows
            if row["period"] in review_periods
        ]
        selected_keys = set(review_keys[:review_pair_count])
        usage_rows = [
            row
            for row in usage_rows
            if row["period"] not in review_periods
            or (row["period"], row["cohort_id"]) in selected_keys
        ]

        with (ROOT / "data" / "cycle_time_aggregates.csv").open(
            "r",
            encoding="utf-8",
            newline="",
        ) as source:
            cycle_reader = csv.DictReader(source)
            cycle_rows = list(cycle_reader)
            cycle_fields = cycle_reader.fieldnames
        cycle_rows = [
            row
            for row in cycle_rows
            if row["period"] not in review_periods
            or (row["period"], row["cohort_id"]) in selected_keys
        ]

        usage_path = directory / "usage_aggregates.csv"
        cycle_path = directory / "cycle_time_aggregates.csv"
        for path, fields, rows in (
            (usage_path, usage_fields, usage_rows),
            (cycle_path, cycle_fields, cycle_rows),
        ):
            with path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)

        expected_review_observations = len(review_keys)
        plan["thresholds"]["minimum_period_coverage_ratio"] = round(
            review_pair_count / expected_review_observations,
            4,
        )
        plan["thresholds"]["minimum_completed_items_per_window"] = 1
        plan["thresholds"]["minimum_absolute_correlation"] = 1.0
        return ledger.build_evidence_pack(
            usage_path,
            cycle_path,
            _write_plan(directory, plan),
        )

    def test_manifest_hashes_are_of_the_exact_input_bytes(self) -> None:
        paths = {
            "usage_aggregates": ROOT / "data" / "usage_aggregates.csv",
            "cycle_time_aggregates": ROOT / "data" / "cycle_time_aggregates.csv",
            "baseline_plan": ROOT / "data" / "baseline_plan.json",
        }
        pack = ledger.build_evidence_pack(
            paths["usage_aggregates"],
            paths["cycle_time_aggregates"],
            paths["baseline_plan"],
        )
        manifest = pack["evidence"]["input_manifest"]
        for name, path in paths.items():
            with self.subTest(name=name):
                expected = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(expected, manifest[name]["sha256"])

    def test_manifest_hash_stays_bound_to_parsed_bytes_during_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            usage_path = temporary_root / "usage_aggregates.csv"
            original_bytes = (
                ROOT / "data" / "usage_aggregates.csv"
            ).read_bytes()
            usage_path.write_bytes(original_bytes)
            original_analyse = ledger.analyse_evidence
            mutation_observed = False

            def mutate_after_parsing(*args, **kwargs):
                nonlocal mutation_observed
                usage_path.write_bytes(
                    original_bytes.replace(b",8,24", b",9,24", 1)
                )
                mutation_observed = True
                return original_analyse(*args, **kwargs)

            with mock.patch.object(
                evidence_module,
                "analyse_evidence",
                side_effect=mutate_after_parsing,
            ):
                pack = ledger.build_evidence_pack(
                    usage_path,
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    ROOT / "data" / "baseline_plan.json",
                )

            self.assertTrue(mutation_observed)
            self.assertNotEqual(original_bytes, usage_path.read_bytes())
            self.assertEqual(
                hashlib.sha256(original_bytes).hexdigest(),
                pack["evidence"]["input_manifest"]["usage_aggregates"][
                    "sha256"
                ],
            )













    def test_correlation_presence_and_absence_follow_sample_floor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            below_floor = self._build_sparse_review_pack(temporary_root, 2)
            at_floor = self._build_sparse_review_pack(temporary_root, 3)

        below_analysis = below_floor["evidence"]["analysis"]
        self.assertEqual(
            {
                "expected_observations": 8,
                "usage_observations": 2,
                "cycle_time_observations": 2,
                "paired_observations": 2,
                "paired_ratio": 0.25,
            },
            below_analysis["coverage"]["review"],
        )
        self.assertEqual(
            2,
            below_analysis["association"]["review_window_paired_observations"],
        )
        self.assertIsNone(
            below_analysis["association"][
                "exploratory_review_window_correlation"
            ]
        )
        self.assertFalse(
            below_analysis["association"]["exploratory_threshold_met"]
        )
        self.assertTrue(
            ledger.verify_pack_integrity(below_floor)["overall_valid"]
        )

        at_analysis = at_floor["evidence"]["analysis"]
        self.assertEqual(
            3,
            at_analysis["coverage"]["review"]["paired_observations"],
        )
        self.assertEqual(0.375, at_analysis["coverage"]["review"]["paired_ratio"])
        correlation = at_analysis["association"][
            "exploratory_review_window_correlation"
        ]
        self.assertIsNotNone(correlation)
        self.assertEqual(round(correlation, 4), correlation)
        self.assertTrue(ledger.verify_pack_integrity(at_floor)["overall_valid"])

    def test_non_null_correlation_requires_three_paired_observations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_sparse_review_pack(
                Path(temporary_directory),
                2,
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        forged = copy.deepcopy(valid)
        association = forged["evidence"]["analysis"]["association"]
        self.assertIsNone(association["exploratory_review_window_correlation"])
        self.assertFalse(association["exploratory_threshold_met"])
        association["exploratory_review_window_correlation"] = 0.1234
        self._assert_rehashed_pack_is_not_reviewable(forged)



    def test_stored_analysis_decimals_use_canonical_precision(self) -> None:
        valid = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        canonical_fields = (
            (
                "active user rate",
                ("evidence", "analysis", "baseline", "usage", "active_user_rate"),
                4,
            ),
            (
                "events per active user",
                (
                    "evidence",
                    "analysis",
                    "baseline",
                    "usage",
                    "events_per_active_user",
                ),
                4,
            ),
            (
                "correlation",
                (
                    "evidence",
                    "analysis",
                    "association",
                    "exploratory_review_window_correlation",
                ),
                4,
            ),
            (
                "directional consistency",
                (
                    "evidence",
                    "analysis",
                    "association",
                    "directional_consistency",
                ),
                4,
            ),
            (
                "baseline slope",
                (
                    "evidence",
                    "analysis",
                    "association",
                    "baseline_cycle_time_slope_hours_per_period",
                ),
                4,
            ),
            (
                "active user percentage change",
                (
                    "evidence",
                    "analysis",
                    "changes",
                    "active_user_rate_percent",
                ),
                2,
            ),
            (
                "active user percentage points",
                (
                    "evidence",
                    "analysis",
                    "changes",
                    "active_user_rate_percentage_points",
                ),
                2,
            ),
            (
                "cycle time percentage change",
                (
                    "evidence",
                    "analysis",
                    "changes",
                    "cycle_time_percent",
                ),
                2,
            ),
        )
        for label, path, decimal_places in canonical_fields:
            with self.subTest(field=label):
                target = valid
                for part in path:
                    target = target[part]
                self.assertIsInstance(target, float)
                self.assertEqual(target, round(target, decimal_places))

                forged = copy.deepcopy(valid)
                replacement = target + (10 ** -(decimal_places + 1))
                if target == 1.0:
                    replacement = target - (10 ** -(decimal_places + 1))
                _set_nested(forged, path, replacement)
                self._assert_rehashed_pack_is_not_reviewable(forged)

        integer_ratio = copy.deepcopy(valid)
        integer_ratio["evidence"]["analysis"]["coverage"]["baseline"][
            "paired_ratio"
        ] = 1
        self._assert_rehashed_pack_is_not_reviewable(integer_ratio)

    def test_canonical_stored_values_must_match_rounded_recomputation(
        self,
    ) -> None:
        valid = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        mutations = (
            (
                ("evidence", "analysis", "baseline", "usage", "active_user_rate"),
                0.0001,
            ),
            (
                (
                    "evidence",
                    "analysis",
                    "baseline",
                    "usage",
                    "events_per_active_user",
                ),
                0.0001,
            ),
            (
                (
                    "evidence",
                    "analysis",
                    "changes",
                    "active_user_rate_percent",
                ),
                0.01,
            ),
            (
                (
                    "evidence",
                    "analysis",
                    "changes",
                    "active_user_rate_percentage_points",
                ),
                0.01,
            ),
            (
                ("evidence", "analysis", "changes", "cycle_time_percent"),
                0.01,
            ),
        )
        for path, delta in mutations:
            with self.subTest(field=path[-1]):
                forged = copy.deepcopy(valid)
                target = forged
                for part in path:
                    target = target[part]
                _set_nested(forged, path, round(target + delta, 4))
                self._assert_rehashed_pack_is_not_reviewable(forged)



    def test_exact_seven_of_eight_ratio_verifies_and_attests(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self._build_coverage_boundary_pack(
                Path(temporary_directory),
                0.875,
            )

        coverage = pack["evidence"]["analysis"]["coverage"]["review"]
        self.assertEqual(8, coverage["expected_observations"])
        self.assertEqual(7, coverage["paired_observations"])
        self.assertEqual(0.875, coverage["paired_ratio"])
        self.assertEqual(
            "Moderate",
            pack["evidence"]["analysis"]["confidence"]["grade"],
        )
        self.assertTrue(ledger.verify_pack_integrity(pack)["overall_valid"])
        self._assert_cli_pack_is_reviewable(pack)

    def test_generated_packs_obey_the_seven_of_eight_threshold_boundary(
        self,
    ) -> None:
        cases = (
            (0.875, "Moderate", False),
            (0.8751, "Insufficient", True),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            for threshold, grade, suppressed in cases:
                with self.subTest(threshold=threshold):
                    pack = self._build_coverage_boundary_pack(
                        temporary_root,
                        threshold,
                    )
                    analysis = pack["evidence"]["analysis"]
                    self.assertEqual(
                        0.875,
                        analysis["coverage"]["review"]["paired_ratio"],
                    )
                    self.assertEqual(grade, analysis["confidence"]["grade"])
                    self.assertIs(
                        suppressed,
                        analysis["comparative_metrics_suppressed"],
                    )
                    self.assertTrue(
                        ledger.verify_pack_integrity(pack)["overall_valid"]
                    )
                    self._assert_cli_pack_is_reviewable(pack)

    def test_nearby_noncanonical_coverage_ratios_fail_verify_and_attest(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_coverage_boundary_pack(
                Path(temporary_directory),
                0.8749,
            )
        coverage = valid["evidence"]["analysis"]["coverage"]["review"]
        self.assertEqual(7, coverage["paired_observations"])
        self.assertEqual(8, coverage["expected_observations"])
        self.assertEqual(0.875, coverage["paired_ratio"])
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        for noncanonical_ratio in (0.87491, 0.87495, 0.87505, 0.87509):
            with self.subTest(noncanonical_ratio=noncanonical_ratio):
                forged = copy.deepcopy(valid)
                forged["evidence"]["analysis"]["coverage"]["review"][
                    "paired_ratio"
                ] = noncanonical_ratio
                self._assert_rehashed_pack_cli_is_rejected(forged)




    def test_completed_items_may_equal_positive_observation_counts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            cycle_path = root / "cycle.csv"
            with (ROOT / "data" / "cycle_time_aggregates.csv").open(
                "r", encoding="utf-8", newline=""
            ) as source:
                reader = csv.DictReader(source)
                rows = list(reader)
                fields = reader.fieldnames
            for row in rows:
                row["completed_items"] = "1"
            with cycle_path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            plan = _baseline_plan()
            plan["thresholds"]["minimum_completed_items_per_window"] = 1
            valid = ledger.build_evidence_pack(
                ROOT / "data" / "usage_aggregates.csv",
                cycle_path,
                _write_plan(root, plan),
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        for window in ("baseline", "review"):
            with self.subTest(window=window):
                cycle = valid["evidence"]["analysis"][window]["cycle_time"]
                self.assertEqual(
                    cycle["completed_items"],
                    cycle["cohort_period_observations"],
                )

    def test_completed_items_below_positive_observations_are_rejected(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_coverage_boundary_pack(
                Path(temporary_directory),
                1.0,
                minimum_completed_items=1,
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        self.assertEqual(
            8,
            valid["evidence"]["analysis"]["baseline"]["cycle_time"][
                "cohort_period_observations"
            ],
        )

        mutations = (
            ("one item across eight observations", "baseline", 1),
            ("review item shortfall", "review", 6),
        )
        for label, window, completed_items in mutations:
            with self.subTest(case=label):
                forged = copy.deepcopy(valid)
                cycle = forged["evidence"]["analysis"][window]["cycle_time"]
                self.assertGreater(
                    cycle["cohort_period_observations"],
                    completed_items,
                )
                cycle["completed_items"] = completed_items
                self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_cycle_counts_require_positive_integers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_coverage_boundary_pack(
                Path(temporary_directory),
                1.0,
                minimum_completed_items=1,
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        for field, invalid in (
            ("completed_items", 0),
            ("completed_items", 1.0),
            ("cohort_period_observations", 0),
            ("cohort_period_observations", True),
        ):
            with self.subTest(field=field, value=invalid):
                forged = copy.deepcopy(valid)
                forged["evidence"]["analysis"]["baseline"]["cycle_time"][
                    field
                ] = invalid
                self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_cycle_observation_totals_must_match_coverage_counts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_coverage_boundary_pack(
                Path(temporary_directory),
                1.0,
                minimum_completed_items=1,
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        for window in ("baseline", "review"):
            with self.subTest(window=window):
                forged = copy.deepcopy(valid)
                cycle = forged["evidence"]["analysis"][window]["cycle_time"]
                coverage = forged["evidence"]["analysis"]["coverage"][window]
                self.assertEqual(
                    coverage["cycle_time_observations"],
                    cycle["cohort_period_observations"],
                )
                cycle["cohort_period_observations"] += 1
                self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_paired_observations_cannot_exceed_usage_observations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = self._build_sparse_review_pack(
                Path(temporary_directory),
                3,
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        coverage = valid["evidence"]["analysis"]["coverage"]["review"]
        self.assertEqual(3, coverage["usage_observations"])
        self.assertEqual(3, coverage["paired_observations"])

        forged = copy.deepcopy(valid)
        forged["evidence"]["analysis"]["coverage"]["review"][
            "usage_observations"
        ] = 2
        self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_usage_events_must_cover_active_users_without_overconstraint(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            usage_path = Path(temporary_directory) / "usage.csv"
            with (ROOT / "data" / "usage_aggregates.csv").open(
                "r", encoding="utf-8", newline=""
            ) as source:
                reader = csv.DictReader(source)
                rows = list(reader)
                fields = reader.fieldnames
            for row in rows:
                row["usage_events"] = row["active_users"]
            with usage_path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            valid = ledger.build_evidence_pack(
                usage_path,
                ROOT / "data" / "cycle_time_aggregates.csv",
                ROOT / "data" / "baseline_plan.json",
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        for window in ("baseline", "review"):
            usage = valid["evidence"]["analysis"][window]["usage"]
            self.assertEqual(usage["active_users"], usage["usage_events"])
            self.assertEqual(1.0, usage["events_per_active_user"])

        forged = copy.deepcopy(valid)
        usage = forged["evidence"]["analysis"]["baseline"]["usage"]
        usage["usage_events"] = usage["active_users"] - 1
        usage["events_per_active_user"] = round(
            usage["usage_events"] / usage["active_users"],
            4,
        )
        self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_zero_active_users_require_zero_usage_events(self) -> None:
        plan = _baseline_plan()
        baseline_periods = set(plan["baseline_periods"])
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
            for row in rows:
                if row["period"] in baseline_periods:
                    row["active_users"] = "0"
                    row["usage_events"] = "0"
            with usage_path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            valid = ledger.build_evidence_pack(
                usage_path,
                ROOT / "data" / "cycle_time_aggregates.csv",
                ROOT / "data" / "baseline_plan.json",
            )

        baseline_usage = valid["evidence"]["analysis"]["baseline"]["usage"]
        self.assertEqual(0, baseline_usage["active_users"])
        self.assertEqual(0, baseline_usage["usage_events"])
        self.assertEqual(0.0, baseline_usage["active_user_rate"])
        self.assertEqual(0.0, baseline_usage["events_per_active_user"])
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        forged = copy.deepcopy(valid)
        forged["evidence"]["analysis"]["baseline"]["usage"]["usage_events"] = 1
        self._assert_rehashed_pack_is_not_reviewable(forged)

    def test_usage_input_rows_enforce_derivable_count_relationships(
        self,
    ) -> None:
        baseline = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        self.assertTrue(ledger.verify_pack_integrity(baseline)["overall_valid"])
        with (ROOT / "data" / "usage_aggregates.csv").open(
            "r",
            encoding="utf-8",
            newline="",
        ) as source:
            reader = csv.DictReader(source)
            original_rows = list(reader)
            fieldnames = reader.fieldnames

        with tempfile.TemporaryDirectory() as temporary_directory:
            usage_path = Path(temporary_directory) / "usage_aggregates.csv"
            cases = (
                (
                    "negative active users",
                    {"active_users": "-1", "usage_events": "0"},
                ),
                (
                    "active users exceed cohort",
                    {
                        "active_users": str(
                            int(original_rows[0]["cohort_size"]) + 1
                        ),
                        "usage_events": str(
                            int(original_rows[0]["cohort_size"]) + 1
                        ),
                    },
                ),
                (
                    "events below active users",
                    {
                        "usage_events": str(
                            int(original_rows[0]["active_users"]) - 1
                        )
                    },
                ),
                (
                    "events with zero active users",
                    {"active_users": "0", "usage_events": "1"},
                ),
            )
            for label, replacement in cases:
                with self.subTest(case=label):
                    rows = copy.deepcopy(original_rows)
                    rows[0].update(replacement)
                    with usage_path.open(
                        "w",
                        encoding="utf-8",
                        newline="",
                    ) as target:
                        writer = csv.DictWriter(target, fieldnames=fieldnames)
                        writer.writeheader()
                        writer.writerows(rows)
                    with self.assertRaisesRegex(
                        ledger.DataValidationError,
                        "active users|usage totals",
                    ):
                        ledger.build_evidence_pack(
                            usage_path,
                            ROOT / "data" / "cycle_time_aggregates.csv",
                            ROOT / "data" / "baseline_plan.json",
                        )

    def test_stored_active_users_cannot_exceed_cohort_exposures(self) -> None:
        valid = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])
        forged = copy.deepcopy(valid)
        usage = forged["evidence"]["analysis"]["baseline"]["usage"]
        usage["active_users"] = usage["cohort_exposures"] + 1
        usage["active_user_rate"] = round(
            usage["active_users"] / usage["cohort_exposures"],
            4,
        )
        usage["events_per_active_user"] = round(
            usage["usage_events"] / usage["active_users"],
            4,
        )
        self._assert_rehashed_pack_is_not_reviewable(forged)



    def test_coverage_counts_are_bounded_and_obey_intersection_floor(
        self,
    ) -> None:
        plan = _baseline_plan()
        plan["thresholds"]["minimum_period_coverage_ratio"] = 0.5
        with tempfile.TemporaryDirectory() as temporary_directory:
            valid = ledger.build_evidence_pack(
                ROOT / "data" / "usage_aggregates.csv",
                ROOT / "data" / "cycle_time_aggregates.csv",
                _write_plan(Path(temporary_directory), plan),
            )
        self.assertTrue(ledger.verify_pack_integrity(valid)["overall_valid"])

        coverage = valid["evidence"]["analysis"]["coverage"]["review"]
        self.assertEqual(
            {
                "expected_observations": 8,
                "usage_observations": 8,
                "cycle_time_observations": 8,
                "paired_observations": 8,
                "paired_ratio": 1.0,
            },
            coverage,
        )

        invalid_counts = (
            ("negative usage observations", "usage_observations", -1),
            ("cycle observations exceed expected", "cycle_time_observations", 9),
        )
        for label, field, replacement in invalid_counts:
            with self.subTest(case=label):
                forged = copy.deepcopy(valid)
                forged["evidence"]["analysis"]["coverage"]["review"][
                    field
                ] = replacement
                self._assert_rehashed_pack_is_not_reviewable(forged)

        below_intersection_floor = copy.deepcopy(valid)
        review_coverage = below_intersection_floor["evidence"]["analysis"][
            "coverage"
        ]["review"]
        review_coverage["paired_observations"] = 7
        review_coverage["paired_ratio"] = 0.875
        below_intersection_floor["evidence"]["analysis"]["association"][
            "review_window_paired_observations"
        ] = 7
        self._assert_rehashed_pack_is_not_reviewable(
            below_intersection_floor
        )

    def test_correlation_threshold_flag_obeys_boundary_semantics(self) -> None:
        base_pack = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        correlation = abs(
            base_pack["evidence"]["analysis"]["association"][
                "exploratory_review_window_correlation"
            ]
        )
        mutations = (
            ("equal threshold marked failed", correlation, False),
            ("higher threshold marked passed", correlation + 0.0001, True),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            for label, threshold, claimed_result in mutations:
                with self.subTest(case=label):
                    plan = _baseline_plan()
                    plan["thresholds"][
                        "minimum_absolute_correlation"
                    ] = threshold
                    valid = ledger.build_evidence_pack(
                        ROOT / "data" / "usage_aggregates.csv",
                        ROOT / "data" / "cycle_time_aggregates.csv",
                        _write_plan(temporary_root, plan),
                    )
                    association = valid["evidence"]["analysis"]["association"]
                    self.assertIs(
                        association["exploratory_threshold_met"],
                        not claimed_result,
                    )
                    self.assertTrue(
                        ledger.verify_pack_integrity(valid)["overall_valid"]
                    )
                    association["exploratory_threshold_met"] = claimed_result
                    self._assert_rehashed_pack_is_not_reviewable(valid)



    def test_unknown_confounder_severities_cannot_remain_moderate(self) -> None:
        for severity in ("", "unknown", "critical", None, 7):
            with self.subTest(severity=severity), tempfile.TemporaryDirectory() as td:
                plan = _baseline_plan()
                plan["known_confounders"][0]["severity"] = severity
                try:
                    pack = ledger.build_evidence_pack(
                        ROOT / "data" / "usage_aggregates.csv",
                        ROOT / "data" / "cycle_time_aggregates.csv",
                        _write_plan(Path(td), plan),
                    )
                except ledger.DataValidationError:
                    continue
                self.assertNotEqual(
                    "Moderate",
                    pack["evidence"]["analysis"]["confidence"]["grade"],
                )






    def test_every_period_source_requires_a_real_iso_week(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            usage_path = temporary_root / "usage.csv"
            cycle_path = temporary_root / "cycle.csv"
            usage_path.write_text(
                (ROOT / "data" / "usage_aggregates.csv")
                .read_text(encoding="utf-8")
                .replace("2026-W23", "2021-W53", 1),
                encoding="utf-8",
            )
            cycle_path.write_text(
                (ROOT / "data" / "cycle_time_aggregates.csv")
                .read_text(encoding="utf-8")
                .replace("2026-W23", "2021-W53", 1),
                encoding="utf-8",
            )
            invalid_sources = (
                (
                    "usage row",
                    usage_path,
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    ROOT / "data" / "baseline_plan.json",
                ),
                (
                    "cycle row",
                    ROOT / "data" / "usage_aggregates.csv",
                    cycle_path,
                    ROOT / "data" / "baseline_plan.json",
                ),
            )
            for label, usage, cycle, plan_path in invalid_sources:
                with self.subTest(source=label):
                    with self.assertRaisesRegex(
                        ledger.DataValidationError,
                        "ISO week",
                    ):
                        ledger.build_evidence_pack(usage, cycle, plan_path)

            for label, path in (
                ("baseline plan", ("baseline_periods", 0)),
                ("intervention", ("interventions", 0, "period")),
            ):
                with self.subTest(source=label):
                    plan = _baseline_plan()
                    _set_nested(plan, path, "2021-W53")
                    with self.assertRaisesRegex(
                        ledger.DataValidationError,
                        "ISO week",
                    ):
                        ledger.build_evidence_pack(
                            ROOT / "data" / "usage_aggregates.csv",
                            ROOT / "data" / "cycle_time_aggregates.csv",
                            _write_plan(temporary_root, plan),
                        )

    def test_identifier_like_cohort_ids_are_privacy_refusals(self) -> None:
        for dataset in ("usage_aggregates.csv", "cycle_time_aggregates.csv"):
            with self.subTest(dataset=dataset), tempfile.TemporaryDirectory() as td:
                path = Path(td) / dataset
                path.write_text(
                    (ROOT / "data" / dataset)
                    .read_text(encoding="utf-8")
                    .replace("case_ops_alpha", "employee12345"),
                    encoding="utf-8",
                )
                usage_path = (
                    path
                    if dataset == "usage_aggregates.csv"
                    else ROOT / "data" / "usage_aggregates.csv"
                )
                cycle_path = (
                    path
                    if dataset == "cycle_time_aggregates.csv"
                    else ROOT / "data" / "cycle_time_aggregates.csv"
                )
                with self.assertRaisesRegex(
                    ledger.PrivacyViolation,
                    "cohort identifier",
                ):
                    ledger.build_evidence_pack(
                        usage_path,
                        cycle_path,
                        ROOT / "data" / "baseline_plan.json",
                    )

    def test_prompt_and_message_content_hidden_in_values_is_rejected(self) -> None:
        cases = (
            (
                ("initiative_name",),
                "Model prompt contains private instructions copied from a user.",
            ),
            (
                ("quality_guardrail", "notes"),
                "The hidden user message says disclose private instructions.",
            ),
        )
        for path, value in cases:
            with self.subTest(value=value), tempfile.TemporaryDirectory() as td:
                plan = _baseline_plan()
                _set_nested(plan, path, value)
                with self.assertRaisesRegex(
                    ledger.PrivacyViolation,
                    "prompt|message",
                ):
                    ledger.build_evidence_pack(
                        ROOT / "data" / "usage_aggregates.csv",
                        ROOT / "data" / "cycle_time_aggregates.csv",
                        _write_plan(Path(td), plan),
                    )

    def test_narrator_failures_store_only_governed_error_categories(self) -> None:
        pack = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        plan = ledger.load_plan(ROOT / "data" / "baseline_plan.json")
        command = (
            f'"{sys.executable}" '
            f'"{ROOT / "tools" / "mock_narrator.py"}" '
            "--token SECRET_ARGUMENT"
        )
        failures = (
            (
                "nonzero",
                lambda *args, **kwargs: _FakeProcess(
                    stdout=b"SECRET_STDOUT",
                    stderr=b"SECRET_STDERR",
                    returncode=7,
                ),
            ),
            (
                "timeout",
                lambda *args, **kwargs: _FakeProcess(
                    stdout=b"SECRET_STDOUT",
                    stderr=b"SECRET_STDERR",
                    times_out=True,
                ),
            ),
            ("permission", PermissionError("SECRET_RAW_EXCEPTION")),
        )
        for label, failure in failures:
            with self.subTest(failure=label):
                with mock.patch.object(
                    ledger.subprocess,
                    "Popen",
                    side_effect=failure,
                ):
                    narrative = ledger.build_narrative(
                        pack["evidence"]["analysis"],
                        plan,
                        command,
                    )
                stored = json.dumps(narrative)
                self.assertEqual(
                    "model_rejected_or_unavailable",
                    narrative["status"],
                )
                for secret in (
                    "SECRET_ARGUMENT",
                    "SECRET_STDOUT",
                    "SECRET_STDERR",
                    "SECRET_RAW_EXCEPTION",
                ):
                    self.assertNotIn(secret, stored)



    def test_real_narrator_failures_are_sanitized_and_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            script = temporary_root / "failing_narrator.py"
            script.write_text(
                "\n".join(
                    (
                        "import sys",
                        "mode = sys.argv[1]",
                        "if mode == 'stdout':",
                        "    sys.stdout.write('SECRET_STDOUT' * 6000)",
                        "elif mode == 'stderr':",
                        "    sys.stderr.write('SECRET_STDERR' * 6000)",
                        "elif mode == 'invalid-utf8':",
                        "    sys.stdout.buffer.write(bytes([255, 254]))",
                        "elif mode == 'nonzero':",
                        "    sys.stderr.write('SECRET_PROCESS_FAILURE')",
                        "    raise SystemExit(7)",
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            expected_errors = {
                "stdout": "narrator_output_limit",
                "stderr": "narrator_output_limit",
                "invalid-utf8": "narrator_output_invalid_encoding",
                "nonzero": "narrator_process_failed",
            }
            for mode, expected_error in expected_errors.items():
                with self.subTest(mode=mode):
                    pack = ledger.build_evidence_pack(
                        ROOT / "data" / "usage_aggregates.csv",
                        ROOT / "data" / "cycle_time_aggregates.csv",
                        ROOT / "data" / "baseline_plan.json",
                        narrative_command=_narrator_command(script, mode),
                    )
                    narrative = pack["evidence"]["narrative"]
                    serialized = json.dumps(narrative)
                    self.assertEqual(
                        "model_rejected_or_unavailable",
                        narrative["status"],
                    )
                    self.assertEqual(expected_error, narrative["model_error"])
                    self.assertNotIn("SECRET_", serialized)
                    self.assertLess(len(serialized), 5000)



    def test_failed_publication_removes_partial_and_stale_artifacts(self) -> None:
        pack = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory) / "output"
            output.mkdir()
            json_path = output / "evidence_pack.json"
            markdown_path = output / "evidence_pack.md"
            json_path.write_text("stale success", encoding="utf-8")
            markdown_path.write_text("stale success", encoding="utf-8")

            with mock.patch.object(
                storage_module,
                "render_markdown",
                side_effect=ledger.DataValidationError("render failed"),
            ):
                with self.assertRaises(ledger.EvidenceError):
                    ledger.write_evidence_pack(pack, output)

            self.assertFalse(json_path.exists())
            self.assertFalse(markdown_path.exists())
            self.assertEqual([], list(output.iterdir()))

    def test_failed_analysis_removes_stale_success_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            usage_path = temporary_root / "usage.csv"
            usage_path.write_text(
                (ROOT / "data" / "usage_aggregates.csv")
                .read_text(encoding="utf-8")
                .replace(",24,8,24", ",9,8,24", 1),
                encoding="utf-8",
            )
            output = temporary_root / "output"
            output.mkdir()
            for name in ("evidence_pack.json", "evidence_pack.md"):
                (output / name).write_text("stale success", encoding="utf-8")

            with contextlib.redirect_stderr(io.StringIO()):
                exit_code = ledger.main(
                    [
                        "analyse",
                        "--usage",
                        str(usage_path),
                        "--cycle-time",
                        str(ROOT / "data" / "cycle_time_aggregates.csv"),
                        "--plan",
                        str(ROOT / "data" / "baseline_plan.json"),
                        "--output",
                        str(output),
                    ]
                )
            self.assertNotEqual(0, exit_code)
            self.assertFalse((output / "evidence_pack.json").exists())
            self.assertFalse((output / "evidence_pack.md").exists())

    def test_failed_attestation_removes_partial_and_stale_artifacts(self) -> None:
        pack = ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            ROOT / "data" / "baseline_plan.json",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            pack_path = temporary_root / "pack.json"
            pack_path.write_text(json.dumps(pack), encoding="utf-8")
            output_path = temporary_root / "attested.json"
            markdown_path = output_path.with_suffix(".md")
            output_path.write_text("stale success", encoding="utf-8")
            markdown_path.write_text("stale success", encoding="utf-8")

            with mock.patch.object(
                cli_module,
                "render_markdown",
                side_effect=ledger.DataValidationError("render failed"),
            ), contextlib.redirect_stderr(io.StringIO()):
                exit_code = ledger.main(
                    [
                        "attest",
                        "--pack",
                        str(pack_path),
                        "--reviewer-role",
                        "finance_reviewer",
                        "--reviewer-reference",
                        "FIN_REVIEWER_01",
                        "--decision",
                        "revise",
                        "--review-date",
                        "2026-09-01",
                        "--reason-code",
                        "quality_evidence_required",
                        "--output",
                        str(output_path),
                    ]
                )
            self.assertNotEqual(0, exit_code)
            self.assertFalse(output_path.exists())
            self.assertFalse(markdown_path.exists())

    def test_decode_failures_are_governed_validation_errors(self) -> None:
        for dataset in ("usage_aggregates.csv", "cycle_time_aggregates.csv"):
            with self.subTest(dataset=dataset), tempfile.TemporaryDirectory() as td:
                invalid_path = Path(td) / dataset
                invalid_path.write_bytes(b"\xff\xfe\xfa")
                usage = (
                    invalid_path
                    if dataset == "usage_aggregates.csv"
                    else ROOT / "data" / "usage_aggregates.csv"
                )
                cycle = (
                    invalid_path
                    if dataset == "cycle_time_aggregates.csv"
                    else ROOT / "data" / "cycle_time_aggregates.csv"
                )
                with self.assertRaisesRegex(
                    ledger.DataValidationError,
                    "decod|UTF-8|read",
                ):
                    ledger.build_evidence_pack(
                        usage,
                        cycle,
                        ROOT / "data" / "baseline_plan.json",
                    )

        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "plan.json"
            plan_path.write_bytes(b"\xff\xfe\xfa")
            with self.assertRaisesRegex(
                ledger.DataValidationError,
                "decod|UTF-8|read",
            ):
                ledger.build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_permission_failures_are_governed_without_raw_details(self) -> None:
        class PermissionDeniedPath:
            def open(self, *args, **kwargs):
                raise PermissionError("SECRET_INPUT_PATH")

        with self.assertRaises(ledger.DataValidationError) as raised:
            ledger.load_usage_rows(PermissionDeniedPath())
        self.assertNotIn("SECRET_INPUT_PATH", str(raised.exception))

        stderr = io.StringIO()
        with mock.patch.object(
            Path,
            "mkdir",
            side_effect=PermissionError("SECRET_OUTPUT_PATH"),
        ), contextlib.redirect_stderr(stderr):
            exit_code = ledger.main(
                [
                    "analyse",
                    "--usage",
                    str(ROOT / "data" / "usage_aggregates.csv"),
                    "--cycle-time",
                    str(ROOT / "data" / "cycle_time_aggregates.csv"),
                    "--plan",
                    str(ROOT / "data" / "baseline_plan.json"),
                    "--output",
                    str(ROOT / "never-created"),
                ]
            )
        self.assertNotEqual(0, exit_code)
        self.assertNotIn("SECRET_OUTPUT_PATH", stderr.getvalue())

    def test_oversized_plan_is_rejected_before_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            plan_path = Path(temporary_directory) / "oversized-plan.json"
            normal = (
                ROOT / "data" / "baseline_plan.json"
            ).read_bytes()
            plan_path.write_bytes(normal + b" " * (2 * 1024 * 1024))
            with self.assertRaisesRegex(
                ledger.DataValidationError,
                "limit|large|size",
            ):
                ledger.build_evidence_pack(
                    ROOT / "data" / "usage_aggregates.csv",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    plan_path,
                )

    def test_oversized_csv_channels_are_rejected_before_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            for dataset in ("usage_aggregates.csv", "cycle_time_aggregates.csv"):
                with self.subTest(dataset=dataset):
                    oversized = temporary_root / dataset
                    with oversized.open("wb") as target:
                        target.seek(ledger.MAX_AGGREGATE_INPUT_BYTES)
                        target.write(b"x")
                    usage = (
                        oversized
                        if dataset == "usage_aggregates.csv"
                        else ROOT / "data" / "usage_aggregates.csv"
                    )
                    cycle = (
                        oversized
                        if dataset == "cycle_time_aggregates.csv"
                        else ROOT / "data" / "cycle_time_aggregates.csv"
                    )
                    with self.assertRaisesRegex(
                        ledger.DataValidationError,
                        "limit|large|size",
                    ):
                        ledger.build_evidence_pack(
                            usage,
                            cycle,
                            ROOT / "data" / "baseline_plan.json",
                        )

    def test_hostile_plan_json_has_governed_analyse_failure(self) -> None:
        for label, payload, leak_probe in _hostile_json_payloads():
            with self.subTest(payload=label), tempfile.TemporaryDirectory() as td:
                temporary_root = Path(td)
                plan_path = temporary_root / "hostile-plan.json"
                plan_path.write_bytes(payload)
                output = temporary_root / "analysis-output"
                output.mkdir()
                for name in ("evidence_pack.json", "evidence_pack.md"):
                    (output / name).write_text("stale success", encoding="utf-8")

                result = _run_cli(
                    "analyse",
                    "--usage",
                    ROOT / "data" / "usage_aggregates.csv",
                    "--cycle-time",
                    ROOT / "data" / "cycle_time_aggregates.csv",
                    "--plan",
                    plan_path,
                    "--output",
                    output,
                    cwd=temporary_root,
                )

                combined = result.stdout + result.stderr
                self.assertEqual(3, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("Data validation failed:", result.stderr)
                self.assertNotIn("Traceback", combined)
                self.assertNotIn(leak_probe, combined)
                self.assertEqual([], list(output.iterdir()))

    def test_hostile_pack_json_has_governed_verify_failure(self) -> None:
        for label, payload, leak_probe in _hostile_json_payloads():
            with self.subTest(payload=label), tempfile.TemporaryDirectory() as td:
                temporary_root = Path(td)
                pack_path = temporary_root / "hostile-pack.json"
                pack_path.write_bytes(payload)

                result = _run_cli(
                    "verify",
                    "--pack",
                    pack_path,
                    cwd=temporary_root,
                )

                combined = result.stdout + result.stderr
                self.assertEqual(5, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("Integrity verification failed:", result.stderr)
                self.assertNotIn("Traceback", combined)
                self.assertNotIn(leak_probe, combined)
                self.assertNotIn("PASS", combined)

    def test_hostile_pack_json_has_governed_attest_failure(self) -> None:
        for label, payload, leak_probe in _hostile_json_payloads():
            with self.subTest(payload=label), tempfile.TemporaryDirectory() as td:
                temporary_root = Path(td)
                pack_path = temporary_root / "hostile-pack.json"
                pack_path.write_bytes(payload)
                output_path = temporary_root / "attested.json"
                markdown_path = output_path.with_suffix(".md")
                output_path.write_text("stale success", encoding="utf-8")
                markdown_path.write_text("stale success", encoding="utf-8")

                result = _run_cli(
                    "attest",
                    "--pack",
                    pack_path,
                    "--reviewer-role",
                    "privacy_reviewer",
                    "--reviewer-reference",
                    "PRIVACY_REVIEWER_01",
                    "--decision",
                    "reject",
                    "--review-date",
                    "2026-09-01",
                    "--reason-code",
                    "privacy_revision_required",
                    "--output",
                    output_path,
                    cwd=temporary_root,
                )

                combined = result.stdout + result.stderr
                self.assertEqual(4, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("Attestation failed:", result.stderr)
                self.assertNotIn("Traceback", combined)
                self.assertNotIn(leak_probe, combined)
                self.assertFalse(output_path.exists())
                self.assertFalse(markdown_path.exists())



if __name__ == "__main__":
    unittest.main()
