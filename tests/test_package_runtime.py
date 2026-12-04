"""Installed-resource, optional-model and synthetic handoff requirements."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from diffusionledger_core.cli import main as cli_main
from diffusionledger_core.demo import run_demo
from diffusionledger_core.evidence import build_evidence_pack_from_snapshots
from diffusionledger_core.handoff import analyse_handoff
from diffusionledger_core.handoff_protocol import HandoffError, build_manifest, publish_bundle, read_bundle
from diffusionledger_core.integrity import verify_pack_integrity
from diffusionledger_core.model_adapter import ModelError, ModelResult
from diffusionledger_core.plan import build_plan_template
from diffusionledger_core.rendering import render_html
from diffusionledger_core.resources import resource_bytes, resource_json


class Selector:
    kind = "test"

    def __init__(self, model, invalid=False, failure=False):
        self.model = model
        self.invalid = invalid
        self.failure = failure
        self.received = None

    def generate(self, payload, instruction):
        self.received = payload
        if self.failure:
            raise ModelError("model_timeout")
        value = {"sentence_ids": payload["eligible_sentence_ids"]}
        if self.invalid:
            value["arbitrary_text"] = "Do not accept."
        return ModelResult(value, {"input_tokens": None, "output_tokens": None})


def snapshots():
    return {
        "usage": resource_bytes("cohort_usage.csv"), "cycle_time": resource_bytes("cycle_time.csv"),
        "plan": resource_bytes("baseline_plan.json"), "cost_context": resource_bytes("cost_summary.json"),
    }


def build(adapter=None):
    data = snapshots()
    return build_evidence_pack_from_snapshots(data["usage"], data["cycle_time"], data["plan"], adapter)


def bundle_at(directory):
    data = snapshots()
    catalog = resource_json("fixture_catalog.json")
    manifest = build_manifest(data, "service-request-drafting.v1", "0.1.0", catalog)
    publish_bundle(directory, data, manifest, catalog)


class PackageRuntimeTests(unittest.TestCase):
    def test_dl_pkg_11_model_swaps_cannot_change_analysis_or_authority(self):
        first, second = Selector("model-A"), Selector("model-B")
        a, b, plain = build(first), build(second), build()
        self.assertEqual(a, b)
        self.assertEqual(plain["evidence"]["analysis"], a["evidence"]["analysis"])
        self.assertTrue(verify_pack_integrity(a)["overall_valid"])
        self.assertEqual({"contract_version", "eligible_sentence_ids", "approved_sentences", "instruction"}, set(first.received))
        self.assertNotIn("customer_context", first.received)
        self.assertNotIn("observation_roots", first.received)

    def test_invalid_or_unavailable_model_is_visible_deterministic_fallback(self):
        for selector, code in ((Selector("model", invalid=True), "narrator_selection_invalid"), (Selector("model", failure=True), "narrator_timeout")):
            with self.subTest(code=code):
                pack = build(selector)
                self.assertEqual("model_rejected_or_unavailable", pack["evidence"]["narrative"]["status"])
                self.assertEqual(code, pack["evidence"]["narrative"]["model_error"])
                self.assertTrue(verify_pack_integrity(pack)["overall_valid"])

    def test_bridge_02_handoff_matches_normal_snapshots_and_cost_is_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle_at(root / "bundle")
            result = analyse_handoff(root / "bundle", root / "output")
            self.assertEqual(build(), result["pack"])
            self.assertFalse(result["cost_context_authoritative"])
            self.assertNotIn("cost_context", result["pack"]["evidence"])
            self.assertTrue((root / "output" / "cost_context.json").is_file())
            self.assertEqual(120000, result["pack"]["evidence"]["financial_values"]["aud"]["amount"])

    def test_bridge_06_import_analysis_does_not_reopen_changed_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle_at(root / "bundle")
            real_read = read_bundle

            def read_then_mutate(*args, **kwargs):
                bundle = real_read(*args, **kwargs)
                (root / "bundle" / "cohort_usage.csv").write_bytes(b"changed after validation")
                return bundle

            with mock.patch("diffusionledger_core.handoff.read_bundle", side_effect=read_then_mutate):
                result = analyse_handoff(root / "bundle", root / "output")
            self.assertEqual(build(), result["pack"])
            self.assertTrue(verify_pack_integrity(result["pack"])["overall_valid"])

    def test_bad_bundle_removes_stale_success_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle_at(root / "bundle")
            output = root / "output"
            output.mkdir()
            for name in ("evidence_pack.json", "evidence_pack.md", "cost_context.json"):
                (output / name).write_text("stale success")
            (root / "bundle" / "cycle_time.csv").unlink()
            with self.assertRaises(HandoffError):
                analyse_handoff(root / "bundle", output)
            self.assertEqual([], list(output.iterdir()))

    def test_demo_executes_refusal_and_human_review(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "demo"
            result = run_demo(output)
            self.assertTrue(result["privacy_refusal"])
            self.assertFalse(result["model_required"])
            reviewed = json.loads((output / "evidence_pack.attested.json").read_text())
            self.assertTrue(verify_pack_integrity(reviewed)["overall_valid"])
            self.assertEqual("revise", reviewed["attestations"][0]["decision"])

    def test_prepare_plan_and_render_html_preserve_schema_and_containment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan_path = root / "prepared_plan.json"
            with redirect_stdout(io.StringIO()):
                rc = cli_main([
                    "prepare-plan",
                    "--initiative-id", "DL_WORK_001",
                    "--initiative-name", "Operational cohort review",
                    "--workflow", "Support queue triage",
                    "--baseline-periods", "2026-W23,2026-W24,2026-W25,2026-W26",
                    "--review-periods", "2026-W27,2026-W28,2026-W29,2026-W30",
                    "--as-of-date", "2026-08-31",
                    "--data-classification", "synthetic",
                    "--min-completed-items", "180",
                    "--aud-amount", "120000",
                    "--usd-per-aud", "0.65",
                    "--output", str(plan_path),
                ])
            self.assertEqual(rc, 0)
            pack = build_evidence_pack_from_snapshots(
                resource_bytes("cohort_usage.csv"),
                resource_bytes("cycle_time.csv"),
                plan_path.read_bytes(),
            )
            self.assertTrue(verify_pack_integrity(pack)["overall_valid"])
            pack_path = root / "evidence_pack.json"
            pack_path.write_text(json.dumps(pack), encoding="utf-8")
            html_path = root / "evidence_pack.html"
            with redirect_stdout(io.StringIO()):
                rc_html = cli_main([
                    "render-html",
                    "--pack", str(pack_path),
                    "--output", str(html_path),
                ])
            self.assertEqual(rc_html, 0)
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("Authoritative System Conclusion", html_text)
            self.assertIn("Customer-Provided Unverified Context", html_text)
            self.assertIn("authoritative=false", html_text)
            self.assertIn("Reviewer records bind the complete pack digest.", html_text)


if __name__ == "__main__":
    unittest.main()
