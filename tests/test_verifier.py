"""Checks for the standalone evidence pack verifier and its single file build."""

import copy
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_verifier  # noqa: E402
import diffusionledger as ledger  # noqa: E402
from diffusionledger_core import verifier  # noqa: E402
from diffusionledger_core.jsonio import canonical_digest  # noqa: E402


USAGE = ROOT / "data" / "usage_aggregates.csv"
CYCLE = ROOT / "data" / "cycle_time_aggregates.csv"
PLAN = ROOT / "data" / "baseline_plan.json"

# Modules a verifier must never load: process, network and model code.
FORBIDDEN_MODULES = (
    "socket",
    "ssl",
    "subprocess",
    "http.client",
    "urllib.request",
    "diffusionledger_core.model_adapter",
    "diffusionledger_core.cli",
    "diffusionledger_core.evidence",
)

MODULE_PROBE = (
    "import runpy, sys\n"
    "sys.argv = ['diffusionledger-verify', sys.argv[2]]\n"
    "try:\n"
    "    runpy.run_path({pyz!r}, run_name='__main__')\n"
    "except SystemExit as stop:\n"
    "    print('EXIT', stop.code)\n"
    "print('LOADED', sorted(name for name in {names!r} if name in sys.modules))\n"
)


def _build_pack() -> dict:
    return ledger.build_evidence_pack(USAGE, CYCLE, PLAN)


def _write(directory: Path, name: str, pack: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(pack, indent=2, sort_keys=True), encoding="utf-8")
    return path


class StandaloneVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = tempfile.TemporaryDirectory()
        cls.directory = Path(cls._directory.name)
        cls.build = build_verifier.build(cls.directory / "dist")
        cls.pyz = cls.directory / "dist" / cls.build["verifier"]
        cls.pack = _build_pack()
        cls.pack_path = _write(cls.directory, "evidence_pack.json", cls.pack)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def _run(self, *arguments: object) -> subprocess.CompletedProcess[str]:
        # -I isolates the run from the repository and the user environment.
        return subprocess.run(
            [sys.executable, "-I", str(self.pyz), *map(str, arguments)],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.directory,
        )

    def test_single_file_verifier_passes_a_generated_pack(self) -> None:
        result = self._run(self.pack_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in (
            "Pack schema: PASS",
            "Evidence digest: PASS",
            "Attestation digest: PASS",
            "Run identifier: PASS",
            "Field rule registry: PASS",
            "Original input usage_aggregates: not supplied",
            "Reviewer records: 0",
            "Overall integrity: PASS",
        ):
            self.assertIn(line, result.stdout)

    def test_verifier_agrees_with_the_package_verify_command(self) -> None:
        report = verifier.verify_pack_file(self.pack_path)
        checks = ledger.verify_pack_integrity(self.pack)
        self.assertEqual(report["overall_valid"], checks["overall_valid"])
        self.assertEqual(report["checks"]["pack_schema"], checks["schema_valid"])
        self.assertEqual(
            report["checks"]["evidence_digest"], checks["evidence_digest_valid"]
        )
        self.assertEqual(
            report["checks"]["attestation_digest"],
            checks["attestation_digest_valid"],
        )
        self.assertEqual(report["checks"]["run_identifier"], checks["run_id_valid"])

    def test_original_inputs_are_matched_by_exact_bytes(self) -> None:
        result = self._run(
            self.pack_path, "--usage", USAGE, "--cycle-time", CYCLE, "--plan", PLAN
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Original input usage_aggregates: MATCH", result.stdout)
        self.assertIn("Original input cycle_time_aggregates: MATCH", result.stdout)
        self.assertIn("Original input baseline_plan: MATCH", result.stdout)

    def test_a_different_original_input_fails_verification(self) -> None:
        changed = self.directory / "changed_usage.csv"
        changed.write_bytes(USAGE.read_bytes() + b"\n")
        result = self._run(self.pack_path, "--usage", changed)
        self.assertEqual(result.returncode, 5)
        self.assertIn("Original input usage_aggregates: MISMATCH", result.stdout)
        self.assertIn("Pack schema: PASS", result.stdout)
        self.assertIn("Overall integrity: FAIL", result.stdout)

    def test_a_missing_original_input_fails_verification(self) -> None:
        result = self._run(self.pack_path, "--plan", self.directory / "absent.json")
        self.assertEqual(result.returncode, 5)
        self.assertIn("Original input baseline_plan: MISMATCH", result.stdout)

    def test_changed_grade_fails_even_after_rehashing(self) -> None:
        forged = copy.deepcopy(self.pack)
        forged["evidence"]["analysis"]["confidence"]["grade"] = "High"
        forged["pack_digest"] = canonical_digest(forged["evidence"])
        result = self._run(_write(self.directory, "forged.json", forged))
        self.assertEqual(result.returncode, 5)
        self.assertIn("Pack schema: FAIL", result.stdout)
        self.assertIn("Evidence digest: PASS", result.stdout)
        self.assertIn("Overall integrity: FAIL", result.stdout)

    def test_changed_value_without_rehashing_fails_the_digest(self) -> None:
        forged = copy.deepcopy(self.pack)
        forged["evidence"]["structured_plan"]["as_of_date"] = "2026-09-02"
        result = self._run(_write(self.directory, "edited.json", forged))
        self.assertEqual(result.returncode, 5)
        self.assertIn("Evidence digest: FAIL", result.stdout)

    def test_pack_from_another_registry_is_named_in_the_report(self) -> None:
        other = copy.deepcopy(self.pack)
        other["evidence"]["field_rule_registry"]["version"] = "2.2.0"
        other["pack_digest"] = canonical_digest(other["evidence"])
        result = self._run(_write(self.directory, "older.json", other))
        self.assertEqual(result.returncode, 5)
        self.assertIn("Field rule registry: FAIL", result.stdout)
        self.assertIn("Use the verifier released with registry 2.2.0", result.stdout)

    def test_reviewer_records_are_listed_for_an_attested_pack(self) -> None:
        attested = ledger.attest_pack(
            self.pack_path,
            reviewer_role="finance_reviewer",
            reviewer_reference="FIN_REVIEWER_01",
            decision="revise",
            review_date="2026-09-01",
            reason_code="quality_evidence_required",
        )
        result = self._run(_write(self.directory, "attested.json", attested))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Reviewer records: 1", result.stdout)
        self.assertIn(
            "finance_reviewer revise on 2026-09-01 (quality_evidence_required)",
            result.stdout,
        )
        # The reviewer reference is not needed to read the result.
        self.assertNotIn("FIN_REVIEWER_01", result.stdout)

    def test_unreadable_pack_is_refused_with_a_governed_error(self) -> None:
        missing = self._run(self.directory / "no_such_pack.json")
        self.assertEqual(missing.returncode, 5)
        self.assertIn("Integrity verification failed", missing.stderr)
        broken = self.directory / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        invalid = self._run(broken)
        self.assertEqual(invalid.returncode, 5)
        self.assertEqual(invalid.stdout, "")
        not_a_pack = self._run(_write(self.directory, "list.json", {"a": 1}))
        self.assertEqual(not_a_pack.returncode, 5)
        self.assertIn("Overall integrity: FAIL", not_a_pack.stdout)

    def test_json_report_carries_the_same_result(self) -> None:
        result = self._run(self.pack_path, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["overall_valid"])
        self.assertEqual(report["verifier_version"], verifier.VERIFIER_VERSION)
        self.assertEqual(
            report["pack_field_rule_registry"],
            self.pack["evidence"]["field_rule_registry"],
        )
        self.assertEqual(
            report["verifier_field_rule_registry"],
            self.pack["evidence"]["field_rule_registry"],
        )

    def test_verifier_loads_no_process_network_or_model_code(self) -> None:
        probe = MODULE_PROBE.format(pyz=str(self.pyz), names=FORBIDDEN_MODULES)
        result = subprocess.run(
            [sys.executable, "-I", "-c", probe, "unused", str(self.pack_path)],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.directory,
        )
        self.assertIn("Overall integrity: PASS", result.stdout, result.stderr)
        self.assertIn("EXIT 0", result.stdout)
        self.assertIn("LOADED []", result.stdout)

    def test_single_file_holds_only_the_verification_modules(self) -> None:
        expected_modules = (
            "analysis", "causal", "contracts", "derivations", "field_registry",
            "field_rules", "finance", "integrity", "jsonio", "narration",
            "periods", "privacy", "schema_checks", "templates", "validation",
            "verifier",
        )
        self.assertEqual(build_verifier.verifier_modules(), expected_modules)
        with zipfile.ZipFile(self.pyz) as archive:
            names = sorted(archive.namelist())
            manifest = json.loads(archive.read("VERIFIER_MANIFEST.json"))
        self.assertEqual(
            names,
            sorted(
                ["VERIFIER_MANIFEST.json", "__main__.py", "diffusionledger_core/__init__.py"]
                + [f"diffusionledger_core/{name}.py" for name in expected_modules]
            ),
        )
        self.assertEqual(manifest["excluded_modules"], ["model_adapter"])
        self.assertEqual(
            manifest["field_rule_registry"],
            self.pack["evidence"]["field_rule_registry"],
        )

    def test_build_is_reproducible(self) -> None:
        again = build_verifier.build(self.directory / "second")
        self.assertEqual(again["sha256"], self.build["sha256"])
        self.assertEqual(
            (self.directory / "second" / again["verifier"]).read_bytes(),
            self.pyz.read_bytes(),
        )

    def test_versions_agree(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(verifier.VERIFIER_VERSION, project["project"]["version"])
        self.assertEqual(
            project["project"]["scripts"]["diffusionledger-verify"],
            "diffusionledger_core.verifier:main",
        )
        result = self._run("--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn(verifier.VERIFIER_VERSION, result.stdout)


if __name__ == "__main__":
    unittest.main()
