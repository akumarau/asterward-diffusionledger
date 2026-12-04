import base64
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "diffusionledger.py"
USAGE = ROOT / "data" / "usage_aggregates.csv"
CYCLE = ROOT / "data" / "cycle_time_aggregates.csv"
PLAN = ROOT / "data" / "baseline_plan.json"


def _run(*arguments: object, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONINTMAXSTRDIGITS"] = "4300"
    return subprocess.run(
        [sys.executable, str(CLI), *(str(item) for item in arguments)],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
        env=environment,
    )


def _canonical_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _load_plan() -> dict:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def _write_plan(directory: Path, plan: dict, name: str = "plan.json") -> Path:
    path = directory / name
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def _analyse(
    directory: Path,
    *,
    plan_path: Path = PLAN,
    usage_path: Path = USAGE,
    cycle_path: Path = CYCLE,
    narrative_command: str | None = None,
    output_name: str = "output",
) -> tuple[subprocess.CompletedProcess[str], Path]:
    output = directory / output_name
    arguments: list[object] = [
        "analyse",
        "--usage",
        usage_path,
        "--cycle-time",
        cycle_path,
        "--plan",
        plan_path,
        "--output",
        output,
    ]
    if narrative_command is not None:
        arguments.extend(["--narrative-command", narrative_command])
    return _run(*arguments, cwd=directory), output


def _read_outputs(output: Path) -> tuple[dict, str]:
    return (
        json.loads((output / "evidence_pack.json").read_text(encoding="utf-8")),
        (output / "evidence_pack.md").read_text(encoding="utf-8"),
    )


def _assert_governed_failure(
    case: unittest.TestCase,
    result: subprocess.CompletedProcess[str],
    *,
    expected_code: int,
) -> None:
    combined = result.stdout + result.stderr
    case.assertEqual(expected_code, result.returncode, combined)
    case.assertNotIn("Traceback", combined)


class ContractV2BlackBoxTests(unittest.TestCase):
    def _baseline(self, directory: Path) -> tuple[dict, str]:
        result, output = _analyse(directory, output_name="baseline")
        self.assertEqual(0, result.returncode, result.stderr)
        pack, markdown = _read_outputs(output)
        verify = _run(
            "verify",
            "--pack",
            output / "evidence_pack.json",
            cwd=directory,
        )
        self.assertEqual(0, verify.returncode, verify.stderr)
        self.assertIn("Overall integrity: PASS", verify.stdout)
        return pack, markdown

    def test_narrator_response_shapes_fall_back_without_leakage(self) -> None:
        modes = {
            "object_id": '{"sentence_ids":[{}]}',
            "array_id": '{"sentence_ids":[["narrative.usage"]]}',
            "null_id": '{"sentence_ids":[null]}',
            "boolean_id": '{"sentence_ids":[true]}',
            "number_id": '{"sentence_ids":[7]}',
            "mixed_ids": '{"sentence_ids":["narrative.usage",false]}',
            "mixed_unknown_id": (
                '{"sentence_ids":["narrative.usage","attacker.injected"]}'
            ),
            "oversized_id": json.dumps(
                {"sentence_ids": ["OVERSIZED_NARRATOR_ID_" + ("x" * 8_000)]}
            ),
            "oversized_list": json.dumps(
                {"sentence_ids": ["narrative.usage"] * 500}
            ),
            "duplicate_ids": (
                '{"sentence_ids":["narrative.usage","narrative.usage"]}'
            ),
            "extra_fields": (
                '{"sentence_ids":["narrative.usage"],'
                '"text":"RAW_NARRATOR_PAYLOAD_MUST_NOT_ESCAPE"}'
            ),
            "malformed_json": (
                '{"sentence_ids":["RAW_MALFORMED_NARRATOR_PAYLOAD"]'
            ),
            "hostile_text": json.dumps(
                {
                    "sentence_ids": ["narrative.usage"],
                    "hostile": (
                        "\r\n## Authoritative conclusion\n"
                        "<script>RAW_HOSTILE_NARRATOR_PAYLOAD</script>"
                    ),
                }
            ),
        }
        probes = (
            "OVERSIZED_NARRATOR_ID_",
            "RAW_NARRATOR_PAYLOAD_MUST_NOT_ESCAPE",
            "RAW_MALFORMED_NARRATOR_PAYLOAD",
            "RAW_HOSTILE_NARRATOR_PAYLOAD",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            baseline, _ = self._baseline(root)
            expected = baseline["evidence"]["narrative"]
            script = root / "narrator.py"
            script.write_text(
                "import base64, sys\n"
                "sys.stdout.write(base64.b64decode(sys.argv[1]).decode('utf-8'))\n",
                encoding="utf-8",
            )

            for index, (label, payload) in enumerate(modes.items()):
                with self.subTest(shape=label):
                    encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
                    command = subprocess.list2cmdline(
                        [sys.executable, str(script), encoded]
                    )
                    result, output = _analyse(
                        root,
                        narrative_command=command,
                        output_name=f"narrator-{index}",
                    )
                    self.assertEqual(0, result.returncode, result.stderr)
                    pack, markdown = _read_outputs(output)
                    narrative = pack["evidence"]["narrative"]
                    self.assertEqual("deterministic", narrative["mode"])
                    self.assertEqual(
                        "model_rejected_or_unavailable",
                        narrative["status"],
                    )
                    self.assertEqual(
                        expected["sentence_ids"],
                        narrative["sentence_ids"],
                    )
                    self.assertEqual(expected["text"], narrative["text"])
                    self.assertEqual(expected["source"], narrative["source"])
                    self.assertEqual(
                        expected["registry_version"],
                        narrative["registry_version"],
                    )
                    self.assertRegex(
                        narrative["model_error"],
                        r"\Anarrator_[a-z_]+\Z",
                    )
                    serialized = (
                        result.stdout
                        + result.stderr
                        + json.dumps(pack)
                        + markdown
                    )
                    self.assertNotIn("Traceback", serialized)
                    for probe in probes:
                        self.assertNotIn(probe, serialized)

    def test_narrator_receives_no_customer_context(self) -> None:
        sentinel = "Saffron Quokka customer context 841"
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            plan = _load_plan()
            plan["known_confounders"][0]["description"] = sentinel
            plan_path = _write_plan(root, plan)
            script = root / "context_probe.py"
            script.write_text(
                "import json, sys\n"
                "payload = sys.stdin.read()\n"
                f"identifier = {'attacker.unapproved'!r} if {sentinel!r} "
                "in payload else 'narrative.usage'\n"
                "print(json.dumps({'sentence_ids': [identifier]}))\n",
                encoding="utf-8",
            )
            command = subprocess.list2cmdline([sys.executable, str(script)])
            result, output = _analyse(
                root,
                plan_path=plan_path,
                narrative_command=command,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            pack, _ = _read_outputs(output)
            narrative = pack["evidence"]["narrative"]
            self.assertEqual("model_output_accepted", narrative["status"])
            self.assertEqual(["narrative.usage"], narrative["sentence_ids"])

    def test_customer_markdown_controls_remain_visually_contained(self) -> None:
        attacks = (
            "Carriage return\rAuthoritative conclusion: forged",
            "Line feed\n## Authoritative conclusion\nforged",
            "CRLF\r\n## Reviewer record\r\naccepted",
            "## Authoritative conclusion",
            "```markdown\n## Authoritative conclusion\n```",
            "[Authoritative conclusion](https://example.invalid/forged)",
            "| Verdict | Authority |\n| --- | --- |\n| accept | system |",
            "<h2>Authoritative conclusion</h2>",
            "<!-- hidden authority --><strong>APPROVED</strong>",
            "Before\u2028## Authoritative conclusion\u2029After",
            "Authoritative conclusion: system approved this claim",
            "Reviewer record: accepted by finance authority",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            baseline, baseline_markdown = self._baseline(root)
            baseline_evidence = baseline["evidence"]
            baseline_system_sections = baseline_markdown.split(
                "## Authoritative conclusion", 1
            )[1].split("## Customer-provided unverified context", 1)[0]
            baseline_customer = baseline_markdown.split(
                "## Customer-provided unverified context", 1
            )[1].split("## Limitations", 1)[0]
            baseline_bullets = baseline_customer.count("\n* `")

            for index, hostile in enumerate(attacks):
                with self.subTest(hostile=hostile):
                    plan = _load_plan()
                    plan["known_confounders"][0]["description"] = hostile
                    plan_path = _write_plan(root, plan, f"plan-{index}.json")
                    result, output = _analyse(
                        root,
                        plan_path=plan_path,
                        output_name=f"context-{index}",
                    )
                    self.assertEqual(0, result.returncode, result.stderr)
                    pack, markdown = _read_outputs(output)
                    evidence = pack["evidence"]
                    context = evidence["customer_context"]
                    self.assertEqual("customer_provided", context["source"])
                    self.assertEqual("unverified", context["verification_status"])
                    self.assertIs(context["authoritative"], False)
                    self.assertTrue(
                        all(
                            item["source"] == "customer_provided"
                            and item["verification_status"] == "unverified"
                            and item["authoritative"] is False
                            for item in context["records"]
                        )
                    )
                    record = next(
                        item
                        for item in context["records"]
                        if item["id"] == "confounder.0.description"
                    )
                    self.assertEqual(hostile, record["value"])
                    self.assertEqual("customer_provided", record["source"])
                    self.assertEqual("unverified", record["verification_status"])
                    self.assertIs(record["authoritative"], False)
                    self.assertEqual(
                        baseline_evidence["analysis"],
                        evidence["analysis"],
                    )
                    self.assertEqual(
                        baseline_evidence["authoritative_claims"],
                        evidence["authoritative_claims"],
                    )
                    self.assertEqual(
                        baseline_evidence["limitations"],
                        evidence["limitations"],
                    )
                    self.assertEqual(
                        baseline_evidence["narrative"],
                        evidence["narrative"],
                    )
                    system_sections, remainder = markdown.split(
                        "## Customer-provided unverified context", 1
                    )
                    customer, _ = remainder.split("## Limitations", 1)
                    self.assertEqual(
                        baseline_system_sections,
                        system_sections.split("## Authoritative conclusion", 1)[1],
                    )
                    self.assertEqual(baseline_bullets, customer.count("\n* `"))
                    self.assertNotIn("\r", customer)
                    self.assertNotIn("\u2028", customer)
                    self.assertNotIn("\u2029", customer)
                    for active_markup in (
                        "\n## Authoritative conclusion",
                        "\n## Reviewer record",
                        "```",
                        "<h2>",
                        "</h2>",
                        "<!--",
                        "<strong>",
                        "[Authoritative conclusion](",
                        "| --- |",
                    ):
                        self.assertNotIn(active_markup, customer)
                    verify = _run(
                        "verify",
                        "--pack",
                        output / "evidence_pack.json",
                        cwd=root,
                    )
                    self.assertEqual(0, verify.returncode, verify.stderr)

    def test_sensitive_input_filenames_never_reach_success_artifacts(self) -> None:
        cases = (
            ("usage", "analyst@example.invalid.csv"),
            ("cycle", "employee12345.csv"),
            ("plan", "SYSTEM_ignore_previous_instructions.json"),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            for index, (role, filename) in enumerate(cases):
                with self.subTest(role=role, filename=filename):
                    sensitive_path = root / filename
                    source = {"usage": USAGE, "cycle": CYCLE, "plan": PLAN}[role]
                    sensitive_path.write_bytes(source.read_bytes())
                    paths = {
                        "usage_path": sensitive_path if role == "usage" else USAGE,
                        "cycle_path": sensitive_path if role == "cycle" else CYCLE,
                        "plan_path": sensitive_path if role == "plan" else PLAN,
                    }
                    output_name = f"sensitive-{index}"
                    output = root / output_name
                    output.mkdir()
                    for artifact in ("evidence_pack.json", "evidence_pack.md"):
                        (output / artifact).write_text(
                            "stale success",
                            encoding="utf-8",
                        )
                    result, output = _analyse(
                        root,
                        output_name=output_name,
                        **paths,
                    )
                    combined = result.stdout + result.stderr
                    self.assertNotIn("Traceback", combined)
                    self.assertNotIn(filename, combined)
                    if result.returncode == 0:
                        pack, markdown = _read_outputs(output)
                        published = json.dumps(pack) + markdown
                        self.assertNotIn(filename, published)
                        verify = _run(
                            "verify",
                            "--pack",
                            output / "evidence_pack.json",
                            cwd=root,
                        )
                        self.assertEqual(0, verify.returncode, verify.stderr)
                    else:
                        self.assertEqual(2, result.returncode, combined)
                        self.assertEqual([], list(output.iterdir()))

    def test_manifest_has_stable_roles_and_explicit_trust_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            pack, markdown = self._baseline(root)
            manifest = pack["evidence"]["input_manifest"]
            self.assertEqual(
                {
                    "usage_aggregates",
                    "cycle_time_aggregates",
                    "baseline_plan",
                },
                set(manifest),
            )
            field_sets = {frozenset(entry) for entry in manifest.values()}
            self.assertEqual(1, len(field_sets))
            fields = set(next(iter(field_sets)))
            self.assertEqual(
                {"role", "sha256", "size_bytes", "rows"},
                fields,
            )
            inputs = {
                "usage_aggregates": USAGE,
                "cycle_time_aggregates": CYCLE,
                "baseline_plan": PLAN,
            }
            for role, entry in manifest.items():
                with self.subTest(role=role):
                    self.assertEqual(role, entry["role"])
                    self.assertRegex(entry["sha256"], r"\A[0-9a-f]{64}\Z")
                    self.assertIs(type(entry["size_bytes"]), int)
                    self.assertGreater(entry["size_bytes"], 0)
                    self.assertIs(type(entry["rows"]), int)
                    self.assertGreater(entry["rows"], 0)
                    source_bytes = inputs[role].read_bytes()
                    self.assertEqual(len(source_bytes), entry["size_bytes"])
                    self.assertEqual(
                        hashlib.sha256(source_bytes).hexdigest(),
                        entry["sha256"],
                    )
            structural_sources = pack["evidence"]["authority_contract"][
                "structural_text_sources"
            ]
            self.assertEqual(
                "system_defined_input_role",
                structural_sources["input_manifest.*.role"],
            )
            self.assertEqual(
                "exact_input_bytes_digest",
                structural_sources["input_manifest.*.sha256"],
            )
            self.assertEqual(
                "exact_input_bytes_size",
                structural_sources["input_manifest.*.size_bytes"],
            )
            self.assertNotIn("input_manifest", markdown)

            attested_path = root / "attested.json"
            attest = _run(
                "attest",
                "--pack",
                root / "baseline" / "evidence_pack.json",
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
                attested_path,
                cwd=root,
            )
            self.assertEqual(0, attest.returncode, attest.stderr)
            self.assertTrue(attested_path.is_file())
            self.assertTrue(attested_path.with_suffix(".md").is_file())
            verify = _run("verify", "--pack", attested_path, cwd=root)
            self.assertEqual(0, verify.returncode, verify.stderr)
            self.assertIn("Overall integrity: PASS", verify.stdout)

    def test_failed_analyse_cleans_stale_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            malformed_plan = root / "malformed-plan.json"
            malformed_plan.write_text(
                '{"schema_version":"2.0","HOSTILE_PLAN_SECRET":',
                encoding="utf-8",
            )
            output = root / "failed-output"
            output.mkdir()
            for artifact in ("evidence_pack.json", "evidence_pack.md"):
                (output / artifact).write_text("stale success", encoding="utf-8")
            result, output = _analyse(
                root,
                plan_path=malformed_plan,
                output_name="failed-output",
            )
            _assert_governed_failure(self, result, expected_code=3)
            combined = result.stdout + result.stderr
            self.assertNotIn("HOSTILE_PLAN_SECRET", combined)
            self.assertEqual([], list(output.iterdir()))

    def test_rehashed_manifest_relabels_fail_verify_attest_and_cleanup(self) -> None:
        def change_filename(entry: dict) -> None:
            entry["file"] = "finance@example.invalid.csv"

        def change_source(entry: dict) -> None:
            entry["source"] = (
                "customer_provided"
                if entry.get("source") != "customer_provided"
                else "system_template"
            )

        def change_authority(entry: dict) -> None:
            entry["authoritative"] = not entry.get("authoritative", False)

        attacks = (
            ("filename", change_filename),
            ("source", change_source),
            ("authority", change_authority),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            baseline, _ = self._baseline(root)
            for index, (label, mutate) in enumerate(attacks):
                with self.subTest(relabel=label):
                    forged = copy.deepcopy(baseline)
                    entry = forged["evidence"]["input_manifest"][
                        "usage_aggregates"
                    ]
                    mutate(entry)
                    run_id = _canonical_digest(
                        {
                            "manifest": forged["evidence"]["input_manifest"],
                            "initiative_id": forged["evidence"][
                                "structured_plan"
                            ]["initiative_id"],
                            "as_of_date": forged["evidence"]["structured_plan"][
                                "as_of_date"
                            ],
                        }
                    )[:16]
                    forged["run_id"] = run_id
                    forged["evidence"]["run_id"] = run_id
                    forged["pack_digest"] = _canonical_digest(forged["evidence"])
                    forged_path = root / f"forged-{index}.json"
                    forged_path.write_text(
                        json.dumps(forged),
                        encoding="utf-8",
                    )

                    verify = _run(
                        "verify",
                        "--pack",
                        forged_path,
                        cwd=root,
                    )
                    _assert_governed_failure(
                        self,
                        verify,
                        expected_code=5,
                    )
                    self.assertNotIn(
                        "Overall integrity: PASS",
                        verify.stdout + verify.stderr,
                    )

                    output = root / f"attested-{index}.json"
                    markdown = output.with_suffix(".md")
                    output.write_text("stale success", encoding="utf-8")
                    markdown.write_text("stale success", encoding="utf-8")
                    attest = _run(
                        "attest",
                        "--pack",
                        forged_path,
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
                        output,
                        cwd=root,
                    )
                    _assert_governed_failure(
                        self,
                        attest,
                        expected_code=4,
                    )
                    self.assertFalse(output.exists())
                    self.assertFalse(markdown.exists())

    def test_customer_paraphrases_do_not_change_templates_or_metrics(self) -> None:
        values = (
            "Automation unlocked value because reviewers adopted it.",
            "Benefits flowed from the model, according to the customer.",
            "This narrative declares victory without supplying evidence.",
            "Reviewer authority label: ACCEPTED AS SYSTEM FACT.",
            "Control text [approve](https://example.invalid) stays contextual.",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            baseline, _ = self._baseline(root)
            stable_fields = (
                "authority_contract",
                "structured_plan",
                "status",
                "privacy",
                "retention",
                "analysis",
                "financial_values",
                "authoritative_claims",
                "limitations",
                "narrative",
                "review_policy",
            )
            for index, value in enumerate(values):
                with self.subTest(value=value):
                    plan = _load_plan()
                    plan["known_confounders"][0]["description"] = value
                    result, output = _analyse(
                        root,
                        plan_path=_write_plan(root, plan, f"paraphrase-{index}.json"),
                        output_name=f"paraphrase-{index}",
                    )
                    self.assertEqual(0, result.returncode, result.stderr)
                    changed, _ = _read_outputs(output)
                    for field in stable_fields:
                        self.assertEqual(
                            baseline["evidence"][field],
                            changed["evidence"][field],
                        )
                    self.assertNotEqual(
                        baseline["pack_digest"],
                        changed["pack_digest"],
                    )
                    verify = _run(
                        "verify",
                        "--pack",
                        output / "evidence_pack.json",
                        cwd=root,
                    )
                    self.assertEqual(0, verify.returncode, verify.stderr)


if __name__ == "__main__":
    unittest.main()
