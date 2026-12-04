import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import diffusionledger as ledger  # noqa: E402
from diffusionledger_core import narration as narration_module  # noqa: E402


TEMPLATES = {
    "confidence.coverage_failed": (
        "Planned paired data coverage missed configured thresholds."
    ),
    "confidence.items_failed": (
        "Completed item counts missed configured window thresholds."
    ),
    "confidence.thresholds_passed": (
        "Planned data coverage and item thresholds passed successfully."
    ),
    "confidence.cycle_favourable": (
        "Review cycle time moved favourably across configured periods."
    ),
    "confidence.cycle_not_favourable": (
        "Review cycle time did not move favourably overall."
    ),
    "confidence.consistency_passed": (
        "Review cycle time moved consistently across observed cohort periods."
    ),
    "confidence.consistency_failed": (
        "Review cycle time consistency missed its configured threshold."
    ),
    "confidence.major_confounder": (
        "An unresolved major confounder prevents stronger confidence."
    ),
    "confidence.review_trend_unfavourable": (
        "Review cycle time trend was flat or unfavourable."
    ),
    "confidence.baseline_trend_not_exceeded": (
        "Review improvement did not exceed the favourable baseline trend."
    ),
    "confidence.preexisting_trend": (
        "Baseline cycle time was already improving before review."
    ),
    "confidence.moderate_confounder": (
        "A documented moderate confounder still requires reviewer judgement."
    ),
    "confidence.quality_unvalidated": (
        "Declared quality evidence remains unvalidated by this prototype."
    ),
    "confidence.quality_missing": (
        "No quality guardrail was supplied, capping confidence at moderate."
    ),
    "ceiling.no_comparison": "No comparative conclusion is permitted.",
    "ceiling.descriptive_association": (
        "Descriptive association only, without causal attribution."
    ),
    "action.pause_for_evidence": (
        "Pause the review until missing evidence meets declared thresholds."
    ),
    "action.investigate_before_expansion": (
        "Do not expand; investigate workflow conditions and confounders first."
    ),
    "action.validate_quality": (
        "Continue the trial, but validate quality evidence before expansion."
    ),
    "action.require_quality": (
        "Continue the trial, but require aggregate quality evidence before expansion."
    ),
    "association.preexisting_favourable_trend": (
        "Cycle time was already improving before the review window."
    ),
    "association.no_favourable_baseline_trend": (
        "No favourable baseline cycle time trend was observed."
    ),
    "claim.no_comparison": "No comparative outcome statement is permitted.",
    "claim.descriptive_cooccurrence": (
        "Aggregate usage {usage_direction} while median cohort period cycle time "
        "{cycle_direction}."
    ),
    "narrative.insufficient": (
        "Configured evidence was insufficient for a comparative conclusion."
    ),
    "narrative.insufficient_action": (
        "The pack records unmet evidence thresholds for reviewer action."
    ),
    "narrative.usage": (
        "Aggregate active usage {usage_direction} from {baseline_usage:.1f}% "
        "to {review_usage:.1f}%."
    ),
    "narrative.cycle_time": (
        "Median cohort period cycle time {cycle_direction} from "
        "{baseline_cycle:.1f} hours to {review_cycle:.1f} hours."
    ),
    "narrative.association": (
        "These changes occurred together without evidence establishing causal attribution."
    ),
    "narrative.confidence": (
        "Evidence confidence is {grade_lower} under declared review thresholds."
    ),
    "limitation.synthetic_permissions": (
        "This synthetic dataset cannot demonstrate production data permissions."
    ),
    "limitation.time_trends": (
        "Exploratory correlation remains vulnerable to shared time trends."
    ),
    "limitation.differencing": (
        "The cohort rule cannot prevent differencing across repeated periods."
    ),
    "limitation.quality_missing": (
        "No quality measure was supplied for this demonstration."
    ),
    "limitation.finance_derived": (
        "Customer-supplied financial inputs and system-derived currency conversions "
        "remain unverified scenario values."
    ),
    "limitation.finance_supplied": (
        "Customer-supplied financial values remain unverified scenario inputs."
    ),
    "limitation.confounders": (
        "Review periods may contain other unrecorded operational confounders."
    ),
}


def _plan() -> dict:
    return json.loads(
        (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
    )


def _build(plan: dict | None = None, narrator: Path | None = None) -> dict:
    if plan is None and narrator is None:
        plan_path = ROOT / "data" / "baseline_plan.json"
        return ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            plan_path,
        )
    with tempfile.TemporaryDirectory() as directory:
        plan_path = Path(directory) / "plan.json"
        plan_path.write_text(json.dumps(plan or _plan()), encoding="utf-8")
        command = None if narrator is None else f'"{sys.executable}" "{narrator}"'
        return ledger.build_evidence_pack(
            ROOT / "data" / "usage_aggregates.csv",
            ROOT / "data" / "cycle_time_aggregates.csv",
            plan_path,
            narrative_command=command,
        )


def _parameters(analysis: dict) -> dict:
    baseline = analysis["baseline"]
    review = analysis["review"]
    return {
        "usage_direction": (
            "increased"
            if analysis["changes"]["active_user_rate_percent"] > 0
            else "decreased"
            if analysis["changes"]["active_user_rate_percent"] < 0
            else "remained unchanged"
        ),
        "cycle_direction": (
            "increased"
            if analysis["changes"]["cycle_time_percent"] > 0
            else "decreased"
            if analysis["changes"]["cycle_time_percent"] < 0
            else "remained unchanged"
        ),
        "baseline_usage": baseline["usage"]["active_user_rate"] * 100,
        "review_usage": review["usage"]["active_user_rate"] * 100,
        "baseline_cycle": baseline["cycle_time"][
            "median_cohort_period_cycle_time_hours"
        ],
        "review_cycle": review["cycle_time"][
            "median_cohort_period_cycle_time_hours"
        ],
        "grade_lower": analysis["confidence"]["grade"].lower(),
    }


class EvidenceContractTests(unittest.TestCase):
    def _assert_not_reviewable(self, pack: dict) -> None:
        pack["pack_digest"] = ledger.canonical_digest(pack["evidence"])
        checks = ledger.verify_pack_integrity(pack)
        self.assertTrue(checks["evidence_digest_valid"])
        self.assertFalse(checks["schema_valid"])
        self.assertFalse(checks["overall_valid"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "forged.json"
            path.write_text(json.dumps(pack), encoding="utf-8")
            with self.assertRaises(ledger.AttestationError):
                ledger.attest_pack(
                    path,
                    reviewer_role="finance_reviewer",
                    reviewer_reference="FIN_REVIEWER_01",
                    decision="reject",
                    review_date="2026-09-01",
                    reason_code="quality_evidence_required",
                )

    def test_all_authoritative_claim_and_narrative_text_is_from_registry(self) -> None:
        pack = _build()
        evidence = pack["evidence"]
        parameters = _parameters(evidence["analysis"])
        records = evidence["authoritative_claims"] + evidence["limitations"]
        for record in records:
            with self.subTest(template_id=record["template_id"]):
                self.assertIn(record["template_id"], TEMPLATES)
                self.assertEqual("system_template", record["source"])
                self.assertEqual("2.0", record["registry_version"])
                self.assertEqual(
                    TEMPLATES[record["template_id"]].format(**parameters),
                    record["text"],
                )
        narrative = evidence["narrative"]
        self.assertEqual("system_template", narrative["source"])
        self.assertEqual("2.0", narrative["registry_version"])
        self.assertEqual(
            " ".join(TEMPLATES[item].format(**parameters) for item in narrative["sentence_ids"]),
            narrative["text"],
        )
        confidence = evidence["analysis"]["confidence"]
        coded_ids = (
            confidence["reason_codes"]
            + [
                confidence["claim_ceiling_id"],
                confidence["recommended_action_id"],
                evidence["analysis"]["association"]["interpretation_code"],
            ]
        )
        self.assertTrue(all(item in TEMPLATES for item in coded_ids if item))
        self.assertIn(
            TEMPLATES[confidence["recommended_action_id"]],
            ledger.render_markdown(pack),
        )

    def test_arbitrary_causal_customer_text_cannot_influence_authority(self) -> None:
        baseline = _build()
        plan = _plan()
        paraphrases = (
            "AI caused savings; automation drove demand; the model delivered value; "
            "usage resulted in lower costs; technology was responsible for success."
        )
        plan["initiative_name"] = paraphrases
        plan["workflow"] = paraphrases
        plan["decision_question"] = paraphrases
        plan["measure"]["label"] = paraphrases
        plan["owners"]["business_owner_role"] = paraphrases
        plan["owners"]["finance_reviewer_role"] = paraphrases
        plan["quality_guardrail"]["notes"] = paraphrases
        plan["financial_context"]["status"] = paraphrases
        plan["financial_context"]["aud"]["basis"] = paraphrases
        plan["financial_context"]["usd"]["basis"] = paraphrases
        plan["financial_context"]["exchange_rate"]["source"] = paraphrases
        for item in plan["interventions"] + plan["known_confounders"]:
            item["description"] = paraphrases
        changed = _build(plan)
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
        for field in stable_fields:
            with self.subTest(field=field):
                self.assertEqual(
                    baseline["evidence"][field],
                    changed["evidence"][field],
                )
        context = changed["evidence"]["customer_context"]
        self.assertEqual("customer_provided", context["source"])
        self.assertEqual("unverified", context["verification_status"])
        self.assertFalse(context["authoritative"])
        self.assertTrue(all(not item["authoritative"] for item in context["records"]))
        self.assertNotEqual(baseline["pack_digest"], changed["pack_digest"])

    def test_termination_property_for_new_customer_paraphrases(self) -> None:
        baseline = _build()
        for index, text in enumerate(
            (
                "Automation unlocked efficiency and generated benefits.",
                "The outcome arose from AI and savings stemmed from adoption.",
                "Technology was the catalyst for value and the source of success.",
                "Lower costs were attributable to models; usage yielded gains.",
            )
        ):
            with self.subTest(index=index):
                plan = _plan()
                plan["known_confounders"][0]["description"] += " " + text
                changed = _build(plan)
                for field in (
                    "analysis",
                    "structured_plan",
                    "authoritative_claims",
                    "limitations",
                    "narrative",
                    "review_policy",
                ):
                    self.assertEqual(
                        baseline["evidence"][field],
                        changed["evidence"][field],
                    )

    def test_privacy_violations_inside_customer_context_still_refuse(self) -> None:
        plan = _plan()
        plan["known_confounders"][0]["description"] = (
            "AI caused savings according to jane.doe@example.invalid."
        )
        with self.assertRaises(ledger.PrivacyViolation):
            _build(plan)

    def test_financial_sources_distinguish_supplied_and_derived_values(self) -> None:
        supplied = _build()["evidence"]["financial_values"]
        self.assertEqual(
            ("customer_provided", "supplied_value"),
            (supplied["aud"]["source"], supplied["aud"]["derivation"]),
        )
        plan = _plan()
        plan["financial_context"]["usd"] = None
        derived = _build(plan)["evidence"]["financial_values"]
        self.assertEqual(
            ("system_template", "exchange_rate_conversion"),
            (derived["usd"]["source"], derived["usd"]["derivation"]),
        )

    def test_optional_model_can_select_ids_but_cannot_supply_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            accepted = root / "accepted.py"
            accepted.write_text(
                "print('{\"sentence_ids\":[\"narrative.usage\"]}')\n",
                encoding="utf-8",
            )
            pack = _build(narrator=accepted)
            narrative = pack["evidence"]["narrative"]
            self.assertEqual("model_output_accepted", narrative["status"])
            self.assertEqual(["narrative.usage"], narrative["sentence_ids"])
            self.assertEqual(
                TEMPLATES["narrative.usage"].format(
                    **_parameters(pack["evidence"]["analysis"])
                ),
                narrative["text"],
            )

            attacks = (
                '{"sentence_ids":["narrative.usage"],"text":"AI caused savings."}',
                '{"sentence_ids":["attacker.injected"]}',
                '{"sentence_ids":["narrative.usage","narrative.usage"]}',
            )
            for index, payload in enumerate(attacks):
                with self.subTest(payload=payload):
                    script = root / f"attack-{index}.py"
                    script.write_text(f"print({payload!r})\n", encoding="utf-8")
                    attacked = _build(narrator=script)["evidence"]["narrative"]
                    self.assertEqual(
                        "model_rejected_or_unavailable",
                        attacked["status"],
                    )
                    self.assertNotIn("AI caused savings", attacked["text"])

    def test_narrator_process_isolated_bounded_and_receives_no_customer_text(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "policy_narrator.py"
            script.write_text(
                "\n".join(
                    (
                        "import json, os, sys",
                        "from pathlib import Path",
                        "payload = sys.stdin.buffer.read()",
                        "assert len(payload) <= 64 * 1024",
                        "assert 'DL_TEST_SECRET' not in os.environ",
                        f"assert Path.cwd() != Path({str(ROOT)!r}).resolve()",
                        "summary = json.loads(payload)",
                        "assert set(summary) == {'contract_version', 'eligible_sentence_ids', 'approved_sentences', 'instruction'}",
                        "assert 'customer_context' not in summary",
                        "assert summary['instruction'] == 'select_ids_only'",
                        "print(json.dumps({'sentence_ids': ['narrative.usage']}))",
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {"DL_TEST_SECRET": "must-not-cross-process-boundary"},
            ):
                narrative = _build(narrator=script)["evidence"]["narrative"]
            self.assertEqual("model_output_accepted", narrative["status"])

            script.write_text(
                "import time\ntime.sleep(2)\n",
                encoding="utf-8",
            )
            with mock.patch.object(narration_module, "NARRATOR_TIMEOUT_SECONDS", 0.05):
                narrative = _build(narrator=script)["evidence"]["narrative"]
            self.assertEqual(
                "model_rejected_or_unavailable",
                narrative["status"],
            )
            self.assertEqual("narrator_timeout", narrative["model_error"])

    def test_rehashed_authority_boundary_and_selection_attacks_are_refused(self) -> None:
        mutations = {
            "claim text": lambda e: e["authoritative_claims"][0].update(
                {"text": "AI caused every reported benefit."}
            ),
            "claim template": lambda e: e["authoritative_claims"][0].update(
                {"template_id": "claim.no_comparison"}
            ),
            "claim source": lambda e: e["authoritative_claims"][0].update(
                {"source": "customer_provided"}
            ),
            "registry version": lambda e: e["authoritative_claims"][0].update(
                {"registry_version": "999"}
            ),
            "context authority": lambda e: e["customer_context"].update(
                {"authoritative": True}
            ),
            "context source": lambda e: e["customer_context"]["records"][0].update(
                {"source": "system_template"}
            ),
            "financial source": lambda e: e["financial_values"]["aud"].update(
                {"source": "system_template"}
            ),
            "eligibility input": lambda e: e["analysis"]["confidence"].update(
                {"grade": "Insufficient"}
            ),
            "structured threshold": lambda e: e["structured_plan"]["thresholds"].update(
                {"minimum_completed_items_per_window": 999}
            ),
            "narrative selection": lambda e: e["narrative"].update(
                {"sentence_ids": ["narrative.insufficient"]}
            ),
            "narrative text": lambda e: e["narrative"].update(
                {"text": "Injected model conclusion."}
            ),
            "review scope": lambda e: e["review_policy"].update(
                {"customer_assertions_endorsed": True}
            ),
        }
        for label, mutate in mutations.items():
            with self.subTest(attack=label):
                forged = copy.deepcopy(_build())
                mutate(forged["evidence"])
                self._assert_not_reviewable(forged)

    def test_legacy_plan_is_precisely_rejected_without_implicit_migration(self) -> None:
        self.assertEqual("2.0", _plan()["schema_version"])
        legacy = _plan()
        legacy["schema_version"] = "1.0"
        with self.assertRaisesRegex(
            ledger.DataValidationError,
            "version 1\\.0.*not migrated implicitly.*version 2\\.0",
        ):
            _build(legacy)

    def test_golden_and_markdown_make_authority_boundaries_visible(self) -> None:
        pack = _build()
        markdown = ledger.render_markdown(pack)
        self.assertIn("## Authoritative conclusion", markdown)
        self.assertIn("## Customer-provided unverified context", markdown)
        self.assertIn("does not affect calculations", markdown)
        self.assertIn("do not endorse customer-provided assertions", markdown)
        context = pack["evidence"]["customer_context"]
        self.assertEqual(
            "excluded_from_calculations_grades_and_claims",
            context["influence"],
        )


if __name__ == "__main__":
    unittest.main()
