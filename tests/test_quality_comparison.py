"""Quality evidence channel and comparison cohort (added in field registry 2.4.0)."""

import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import diffusionledger as ledger  # noqa: E402
from diffusionledger_core import verifier  # noqa: E402
from diffusionledger_core.analysis import analyse_evidence  # noqa: E402
from diffusionledger_core.contracts import (  # noqa: E402
    CEILING_TEXT_TO_ID,
    COMPARISON_SHARE_LIMIT,
)
from diffusionledger_core.jsonio import canonical_digest  # noqa: E402


EXTENDED = ROOT / "data" / "quality_comparison"
USAGE = EXTENDED / "usage_aggregates.csv"
CYCLE = EXTENDED / "cycle_time_aggregates.csv"
QUALITY = EXTENDED / "quality_aggregates.csv"
PLAN = EXTENDED / "baseline_plan.json"
DEMONSTRATION = ROOT / "data"

BASELINE_PERIODS = [f"2026-W{week:02d}" for week in range(1, 7)]
REVIEW_PERIODS = [f"2026-W{week:02d}" for week in range(7, 13)]
BASELINE_LEVELS = [50.0, 50.4, 49.7, 50.2, 49.8, 50.1]
# A clear step down that then holds level. Grades Moderate without quality.
REVIEW_LEVELS = [43.0, 43.3, 42.8, 43.2, 43.1, 43.3]
ADOPTERS = ("cohort_a", "cohort_b")

HELD = "Quality evidence stayed within the declared tolerance."
WORSENED = "Quality evidence worsened beyond the declared tolerance."
QUALITY_THIN = "Quality evidence missed coverage or item thresholds."
COMPARISON_GOOD = "Adopter cohorts improved more than twice as much as comparison cohorts."
COMPARISON_SHARED = (
    "Adopter cohorts did not improve more than twice as much as comparison cohorts."
)
COMPARISON_THIN = "Comparison cohort evidence missed item thresholds."
EXPANSION = "Proceed to an expansion review with finance attestation."
RESOLVE = "Continue the trial and resolve the open review points before expansion."


def _unit_plan(
    *,
    measured: bool = True,
    comparison: bool = False,
    confounders: list[dict] | None = None,
    tolerance: float = 0.02,
) -> dict:
    plan = {
        "baseline_periods": BASELINE_PERIODS,
        "review_periods": REVIEW_PERIODS,
        "thresholds": {
            "minimum_period_coverage_ratio": 0.9,
            "minimum_completed_items_per_window": 100,
            "minimum_directional_consistency": 0.75,
            "minimum_absolute_correlation": 0.5,
        },
        "known_confounders": confounders or [],
        "quality_guardrail": {"available": measured},
    }
    if measured:
        plan["quality_guardrail"].update(
            {"measure": "rework_rate", "maximum_exception_rate_increase": tolerance}
        )
    if comparison:
        plan["cohort_roles"] = {
            "adopter": list(ADOPTERS),
            "comparison": ["cohort_c"],
        }
    return plan


def _unit_rows(
    *,
    comparison_review: list[float] | None = None,
    comparison_items: int = 30,
) -> tuple[list[dict], list[dict]]:
    usage: list[dict] = []
    cycle: list[dict] = []
    levels = dict(zip(BASELINE_PERIODS, BASELINE_LEVELS))
    levels.update(zip(REVIEW_PERIODS, REVIEW_LEVELS))
    comparison_levels = dict(zip(BASELINE_PERIODS, BASELINE_LEVELS))
    if comparison_review is not None:
        comparison_levels.update(zip(REVIEW_PERIODS, comparison_review))
    for period, level in levels.items():
        in_review = period in REVIEW_PERIODS
        for cohort_id, offset in (("cohort_a", 1.0), ("cohort_b", -1.0)):
            usage.append(
                {
                    "period": period,
                    "cohort_id": cohort_id,
                    "cohort_size": 20,
                    "active_users": 14 if in_review else 5,
                    "usage_events": 50 if in_review else 18,
                }
            )
            cycle.append(
                {
                    "period": period,
                    "cohort_id": cohort_id,
                    "cohort_size": 20,
                    "completed_items": 30,
                    "median_cycle_time_hours": level + offset,
                }
            )
        if comparison_review is not None:
            usage.append(
                {
                    "period": period,
                    "cohort_id": "cohort_c",
                    "cohort_size": 20,
                    "active_users": 2,
                    "usage_events": 5,
                }
            )
            cycle.append(
                {
                    "period": period,
                    "cohort_id": "cohort_c",
                    "cohort_size": 20,
                    "completed_items": comparison_items,
                    "median_cycle_time_hours": comparison_levels[period],
                }
            )
    return usage, cycle


def _quality_rows(
    baseline_exceptions: int = 3,
    review_exceptions: int = 3,
    assessed: int = 30,
) -> list[dict]:
    return [
        {
            "period": period,
            "cohort_id": cohort_id,
            "cohort_size": 20,
            "assessed_items": assessed,
            "exception_items": (
                review_exceptions if period in REVIEW_PERIODS else baseline_exceptions
            ),
        }
        for period in BASELINE_PERIODS + REVIEW_PERIODS
        for cohort_id in ADOPTERS
    ]


FLAT_COMPARISON = [50.1, 49.9, 50.3, 49.8, 50.2, 50.0]


class QualityGradingTests(unittest.TestCase):
    def test_without_a_quality_measure_the_grade_stays_moderate(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(usage, cycle, _unit_plan(measured=False))
        self.assertEqual("Moderate", analysis["confidence"]["grade"])
        self.assertIsNone(analysis["quality"])
        self.assertIsNone(analysis["comparison"])

    def test_held_quality_reaches_high(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(usage, cycle, _unit_plan(), _quality_rows())
        confidence = analysis["confidence"]
        self.assertEqual("High", confidence["grade"])
        self.assertIn(HELD, confidence["reasons"])
        self.assertEqual(EXPANSION, confidence["recommended_action"])
        quality = analysis["quality"]
        self.assertEqual(0.1, quality["baseline_exception_rate"])
        self.assertEqual(0.1, quality["review_exception_rate"])
        self.assertEqual(0.0, quality["exception_rate_change_percentage_points"])
        self.assertTrue(quality["within_tolerance"])

    def test_high_keeps_the_descriptive_claim_ceiling(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(usage, cycle, _unit_plan(), _quality_rows())
        ceiling = analysis["confidence"]["claim_ceiling"]
        self.assertEqual(
            "ceiling.descriptive_association", CEILING_TEXT_TO_ID[ceiling]
        )

    def test_worsened_quality_grades_low(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(
            usage, cycle, _unit_plan(), _quality_rows(review_exceptions=6)
        )
        confidence = analysis["confidence"]
        self.assertEqual("Low", confidence["grade"])
        self.assertIn(WORSENED, confidence["reasons"])
        self.assertFalse(analysis["quality"]["within_tolerance"])
        self.assertEqual(
            10.0, analysis["quality"]["exception_rate_change_percentage_points"]
        )

    def test_a_rise_equal_to_the_tolerance_is_within_it(self) -> None:
        usage, cycle = _unit_rows()
        # 36 of 360 baseline, 54 of 360 review: a rise of exactly 0.05.
        rows = _quality_rows()
        for row in rows:
            if row["period"] in REVIEW_PERIODS:
                row["exception_items"] = 4 if row["cohort_id"] == "cohort_a" else 5
        analysis = analyse_evidence(
            usage, cycle, _unit_plan(tolerance=0.05), rows
        )
        self.assertEqual(0.15, analysis["quality"]["review_exception_rate"])
        self.assertTrue(analysis["quality"]["within_tolerance"])
        just_over = analyse_evidence(
            usage, cycle, _unit_plan(tolerance=0.0499), rows
        )
        self.assertFalse(just_over["quality"]["within_tolerance"])
        self.assertEqual("Low", just_over["confidence"]["grade"])

    def test_improved_quality_is_within_tolerance(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(
            usage, cycle, _unit_plan(tolerance=0.0), _quality_rows(review_exceptions=1)
        )
        self.assertTrue(analysis["quality"]["within_tolerance"])
        self.assertEqual("High", analysis["confidence"]["grade"])

    def test_thin_quality_evidence_never_reaches_high(self) -> None:
        usage, cycle = _unit_rows()
        analysis = analyse_evidence(
            usage,
            cycle,
            _unit_plan(),
            _quality_rows(baseline_exceptions=0, review_exceptions=0, assessed=5),
        )
        confidence = analysis["confidence"]
        self.assertEqual("Moderate", confidence["grade"])
        self.assertIn(QUALITY_THIN, confidence["reasons"])
        self.assertFalse(analysis["quality"]["sufficient"])
        self.assertIsNone(analysis["quality"]["within_tolerance"])

    def test_missing_quality_periods_never_reach_high(self) -> None:
        usage, cycle = _unit_rows()
        rows = [
            row for row in _quality_rows() if row["period"] not in REVIEW_PERIODS[:3]
        ]
        analysis = analyse_evidence(usage, cycle, _unit_plan(), rows)
        self.assertFalse(analysis["quality"]["sufficient"])
        self.assertEqual("Moderate", analysis["confidence"]["grade"])

    def test_an_open_moderate_confounder_withholds_high(self) -> None:
        usage, cycle = _unit_rows()
        confounder = [{"severity": "moderate", "status": "documented"}]
        analysis = analyse_evidence(
            usage, cycle, _unit_plan(confounders=confounder), _quality_rows()
        )
        confidence = analysis["confidence"]
        self.assertEqual("Moderate", confidence["grade"])
        self.assertEqual(RESOLVE, confidence["recommended_action"])
        closed = [{"severity": "moderate", "status": "closed"}]
        resolved = analyse_evidence(
            usage, cycle, _unit_plan(confounders=closed), _quality_rows()
        )
        self.assertEqual("High", resolved["confidence"]["grade"])

    def test_held_quality_does_not_rescue_a_low_grade(self) -> None:
        usage, cycle = _unit_rows()
        for row in cycle:
            if row["period"] in REVIEW_PERIODS:
                row["median_cycle_time_hours"] += 7.5
        analysis = analyse_evidence(usage, cycle, _unit_plan(), _quality_rows())
        self.assertEqual("Low", analysis["confidence"]["grade"])
        self.assertIn(HELD, analysis["confidence"]["reasons"])


class QualityInputRulesTests(unittest.TestCase):
    def test_a_declared_measure_requires_the_quality_input(self) -> None:
        usage, cycle = _unit_rows()
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, _unit_plan())

    def test_a_quality_input_without_a_declared_measure_is_refused(self) -> None:
        usage, cycle = _unit_rows()
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, _unit_plan(measured=False), _quality_rows())

    def test_quality_rows_outside_the_plan_are_refused(self) -> None:
        usage, cycle = _unit_rows()
        rows = _quality_rows()
        rows[0]["period"] = "2026-W20"
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, _unit_plan(), rows)

    def test_quality_rows_for_a_comparison_cohort_are_refused(self) -> None:
        usage, cycle = _unit_rows(comparison_review=FLAT_COMPARISON)
        rows = _quality_rows()
        rows[0]["cohort_id"] = "cohort_c"
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, _unit_plan(comparison=True), rows)

    def test_quality_cohort_size_must_agree_with_the_other_inputs(self) -> None:
        usage, cycle = _unit_rows()
        rows = _quality_rows()
        rows[0]["cohort_size"] = 21
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, _unit_plan(), rows)

    def _refused(self, text: str, error: type[Exception]) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quality.csv"
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(error):
                ledger.load_quality_rows(path)

    def test_quality_file_contract(self) -> None:
        header = "period,cohort_id,cohort_size,assessed_items,exception_items\n"
        rows = ledger.load_quality_rows(QUALITY)
        self.assertEqual(16, len(rows))
        self._refused(header + "2026-W23,ops,24,30,31\n", ledger.DataValidationError)
        self._refused(header + "2026-W23,ops,24,0,0\n", ledger.DataValidationError)
        self._refused(header + "2026-W23,ops,24,30,-1\n", ledger.DataValidationError)
        self._refused(
            header + "2026-W23,ops,24,30,3\n2026-W23,ops,24,30,3\n",
            ledger.DataValidationError,
        )
        self._refused(
            "period,cohort_id,cohort_size,assessed_items\n2026-W23,ops,24,30\n",
            ledger.DataValidationError,
        )

    def test_quality_file_keeps_the_privacy_floor(self) -> None:
        header = "period,cohort_id,cohort_size,assessed_items,exception_items\n"
        self._refused(header + "2026-W23,ops,9,30,3\n", ledger.PrivacyViolation)
        self._refused(
            "period,cohort_id,cohort_size,assessed_items,exception_items,employee_id\n"
            "2026-W23,ops,24,30,3,E1\n",
            ledger.PrivacyViolation,
        )


class ComparisonCohortTests(unittest.TestCase):
    def _analyse(self, comparison_review: list[float], **kwargs) -> dict:
        usage, cycle = _unit_rows(comparison_review=comparison_review, **kwargs)
        return analyse_evidence(
            usage, cycle, _unit_plan(comparison=True), _quality_rows()
        )

    def test_a_flat_comparison_supports_high(self) -> None:
        analysis = self._analyse(FLAT_COMPARISON)
        comparison = analysis["comparison"]
        self.assertEqual(["cohort_c"], comparison["cohort_ids"])
        self.assertTrue(comparison["sufficient"])
        self.assertTrue(comparison["adopter_improvement_exceeds_twice_comparison"])
        self.assertEqual(
            round(
                analysis["changes"]["cycle_time_percent"]
                - comparison["cycle_time_percent"],
                2,
            ),
            comparison["difference_in_change_percentage_points"],
        )
        self.assertEqual("High", analysis["confidence"]["grade"])
        self.assertIn(COMPARISON_GOOD, analysis["confidence"]["reasons"])

    def test_the_headline_analysis_covers_adopter_cohorts_only(self) -> None:
        with_comparison = self._analyse(FLAT_COMPARISON)
        usage, cycle = _unit_rows()
        adopters_only = analyse_evidence(usage, cycle, _unit_plan(), _quality_rows())
        self.assertEqual(list(ADOPTERS), with_comparison["cohort_ids"])
        for field in ("baseline", "review", "changes", "coverage", "association"):
            self.assertEqual(adopters_only[field], with_comparison[field], field)

    def test_a_comparison_that_shares_the_improvement_withholds_high(self) -> None:
        analysis = self._analyse(REVIEW_LEVELS)
        comparison = analysis["comparison"]
        self.assertFalse(comparison["adopter_improvement_exceeds_twice_comparison"])
        confidence = analysis["confidence"]
        self.assertEqual("Moderate", confidence["grade"])
        self.assertIn(COMPARISON_SHARED, confidence["reasons"])
        self.assertEqual(RESOLVE, confidence["recommended_action"])

    def test_the_comparison_must_move_under_half_as_far(self) -> None:
        adopter_change = self._analyse(FLAT_COMPARISON)["changes"]["cycle_time_percent"]
        self.assertEqual(0.5, COMPARISON_SHARE_LIMIT)
        # Comparison falls by about 60% of the adopter change, then about 40%.
        for share, expected in ((0.6, False), (0.4, True)):
            level = 50.0 * (1 + adopter_change * share / 100)
            analysis = self._analyse([level] * 6)
            self.assertEqual(
                expected,
                analysis["comparison"]["adopter_improvement_exceeds_twice_comparison"],
                share,
            )
            self.assertEqual(
                "High" if expected else "Moderate",
                analysis["confidence"]["grade"],
            )

    def test_thin_comparison_evidence_withholds_high(self) -> None:
        analysis = self._analyse(FLAT_COMPARISON, comparison_items=5)
        comparison = analysis["comparison"]
        self.assertFalse(comparison["sufficient"])
        self.assertIsNone(comparison["adopter_improvement_exceeds_twice_comparison"])
        self.assertIsNone(comparison["difference_in_change_percentage_points"])
        self.assertEqual("Moderate", analysis["confidence"]["grade"])
        self.assertIn(COMPARISON_THIN, analysis["confidence"]["reasons"])

    def test_a_comparison_never_raises_or_lowers_a_grade_on_its_own(self) -> None:
        usage, cycle = _unit_rows(comparison_review=FLAT_COMPARISON)
        plan = _unit_plan(measured=False, comparison=True)
        favourable = analyse_evidence(usage, cycle, plan)
        self.assertEqual("Moderate", favourable["confidence"]["grade"])
        usage, cycle = _unit_rows(comparison_review=REVIEW_LEVELS)
        shared = analyse_evidence(usage, cycle, plan)
        self.assertEqual("Moderate", shared["confidence"]["grade"])
        for row in cycle:
            if row["cohort_id"] in ADOPTERS and row["period"] in REVIEW_PERIODS:
                row["median_cycle_time_hours"] += 7.5
        low = analyse_evidence(usage, cycle, plan)
        self.assertEqual("Low", low["confidence"]["grade"])

    def test_every_cohort_must_have_a_declared_role(self) -> None:
        usage, cycle = _unit_rows(comparison_review=FLAT_COMPARISON)
        plan = _unit_plan(comparison=True)
        plan["cohort_roles"]["comparison"] = ["cohort_d"]
        with self.assertRaises(ledger.DataValidationError):
            analyse_evidence(usage, cycle, plan, _quality_rows())


class PlanContractTests(unittest.TestCase):
    def _plan(self) -> dict:
        return json.loads(PLAN.read_text(encoding="utf-8"))

    def _load(self, plan: dict) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            return ledger.load_plan(path)

    def test_plan_schema_version_is_unchanged(self) -> None:
        self.assertEqual("2.0", self._plan()["schema_version"])
        loaded = self._load(self._plan())
        self.assertEqual("rework_rate", loaded["quality_guardrail"]["measure"])
        self.assertEqual(
            {"adopter": ["case_ops_alpha", "case_ops_beta"], "comparison": ["case_ops_gamma"]},
            loaded["cohort_roles"],
        )

    def test_a_plan_without_the_new_fields_still_loads(self) -> None:
        loaded = ledger.load_plan(DEMONSTRATION / "baseline_plan.json")
        self.assertIsNone(loaded["quality_guardrail"]["measure"])
        self.assertIsNone(loaded["quality_guardrail"]["maximum_exception_rate_increase"])
        self.assertIsNone(loaded["cohort_roles"])

    def test_quality_guardrail_rules(self) -> None:
        cases = {
            "measure without tolerance": {"maximum_exception_rate_increase": None},
            "tolerance without measure": {"measure": None},
            "unknown measure": {"measure": "satisfaction"},
            "measured but unavailable": {"available": False},
            "tolerance above one": {"maximum_exception_rate_increase": 1.5},
            "negative tolerance": {"maximum_exception_rate_increase": -0.01},
            "tolerance as text": {"maximum_exception_rate_increase": "0.02"},
            "too many decimals": {"maximum_exception_rate_increase": 0.02001},
        }
        for label, change in cases.items():
            with self.subTest(case=label):
                plan = self._plan()
                for key, value in change.items():
                    if value is None:
                        del plan["quality_guardrail"][key]
                    else:
                        plan["quality_guardrail"][key] = value
                with self.assertRaises(ledger.DataValidationError):
                    self._load(plan)
        plan = self._plan()
        plan["quality_guardrail"]["sampling"] = "all"
        with self.assertRaises(ledger.DataValidationError):
            self._load(plan)

    def test_cohort_role_rules(self) -> None:
        cases = {
            "empty adopters": {"adopter": [], "comparison": ["case_ops_gamma"]},
            "overlap": {
                "adopter": ["case_ops_alpha"],
                "comparison": ["case_ops_alpha"],
            },
            "repeat": {
                "adopter": ["case_ops_alpha", "case_ops_alpha"],
                "comparison": ["case_ops_gamma"],
            },
            "missing comparison": {"adopter": ["case_ops_alpha"]},
            "extra role": {
                "adopter": ["case_ops_alpha"],
                "comparison": ["case_ops_gamma"],
                "control": ["case_ops_beta"],
            },
            "not a list": {"adopter": "case_ops_alpha", "comparison": ["case_ops_gamma"]},
        }
        for label, roles in cases.items():
            with self.subTest(case=label):
                plan = self._plan()
                plan["cohort_roles"] = roles
                with self.assertRaises(ledger.DataValidationError):
                    self._load(plan)
        plan = self._plan()
        plan["cohort_roles"]["comparison"] = ["jane.citizen@example.com"]
        with self.assertRaises(ledger.EvidenceError):
            self._load(plan)


def _extended_pack() -> dict:
    return ledger.build_evidence_pack(USAGE, CYCLE, PLAN, quality_path=QUALITY)


def _rehash(pack: dict) -> dict:
    forged = copy.deepcopy(pack)
    forged["pack_digest"] = canonical_digest(forged["evidence"])
    return forged


class EvidencePackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pack = _extended_pack()
        cls.evidence = cls.pack["evidence"]

    def test_pack_matches_the_committed_golden_output(self) -> None:
        expected = json.loads(
            (ROOT / "golden" / "expected_quality_comparison_pack.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(expected, self.pack)
        self.assertEqual("2.0", self.pack["schema_version"])
        self.assertEqual("2.5.0", self.evidence["field_rule_registry"]["version"])
        self.assertTrue(ledger.verify_pack_integrity(self.pack)["overall_valid"])

    def test_pack_records_the_quality_input_and_grades_high(self) -> None:
        manifest = self.evidence["input_manifest"]
        self.assertEqual("quality_aggregates", manifest["quality_aggregates"]["role"])
        self.assertEqual(16, manifest["quality_aggregates"]["rows"])
        self.assertEqual(16, len(self.evidence["observation_roots"]["quality"]))
        analysis = self.evidence["analysis"]
        self.assertEqual("High", analysis["confidence"]["grade"])
        self.assertEqual(
            "ceiling.descriptive_association",
            analysis["confidence"]["claim_ceiling_id"],
        )
        self.assertEqual(
            "action.expansion_review", analysis["confidence"]["recommended_action_id"]
        )
        self.assertEqual(["case_ops_alpha", "case_ops_beta"], analysis["cohort_ids"])
        self.assertEqual(["case_ops_gamma"], analysis["comparison"]["cohort_ids"])

    def test_manifest_rows_bind_comparison_and_quality_observations(self) -> None:
        manifest = self.evidence["input_manifest"]
        analysis = self.evidence["analysis"]
        coverage = analysis["coverage"]
        self.assertEqual(
            manifest["usage_aggregates"]["rows"],
            coverage["baseline"]["usage_observations"]
            + coverage["review"]["usage_observations"]
            + analysis["comparison"]["usage_observations"],
        )
        self.assertEqual(
            manifest["quality_aggregates"]["rows"],
            analysis["quality"]["baseline_observations"]
            + analysis["quality"]["review_observations"],
        )

    def test_text_stays_descriptive(self) -> None:
        narrative = self.evidence["narrative"]
        self.assertIn("narrative.quality", narrative["sentence_ids"])
        self.assertIn("narrative.comparison", narrative["sentence_ids"])
        self.assertIn("without evidence establishing causal attribution", narrative["text"])
        limitations = {item["template_id"] for item in self.evidence["limitations"]}
        self.assertIn("limitation.quality_supplied", limitations)
        self.assertIn("limitation.comparison_descriptive", limitations)
        self.assertNotIn("limitation.quality_missing", limitations)
        markdown = ledger.render_markdown(self.pack)
        self.assertIn("**Confidence:** High", markdown)
        html = ledger.render_html(self.pack)
        self.assertIn("Quality Exception Rate", html)
        self.assertIn("cohorts not randomly assigned", html)

    def test_system_values_cannot_be_changed_and_rehashed(self) -> None:
        changes = {
            "grade": lambda e: e["analysis"]["confidence"].update(grade="Moderate"),
            "quality rate": lambda e: e["analysis"]["quality"].update(
                review_exception_rate=0.01
            ),
            "quality verdict": lambda e: e["analysis"]["quality"].update(
                within_tolerance=False
            ),
            "comparison change": lambda e: e["analysis"]["comparison"].update(
                cycle_time_percent=-0.5
            ),
            "comparison verdict": lambda e: e["analysis"]["comparison"].update(
                adopter_improvement_exceeds_twice_comparison=False
            ),
            "quality root": lambda e: e["observation_roots"]["quality"][0].update(
                exception_items=0
            ),
            "comparison removed": lambda e: e["analysis"].update(comparison=None),
            "quality removed": lambda e: e["analysis"].update(quality=None),
            "roles removed": lambda e: e["structured_plan"].update(cohort_roles=None),
            "measure removed": lambda e: e["structured_plan"].update(
                quality_guardrail_measure=None
            ),
            "limitation dropped": lambda e: e["limitations"].pop(),
        }
        for label, change in changes.items():
            with self.subTest(change=label):
                forged = copy.deepcopy(self.pack)
                change(forged["evidence"])
                self.assertFalse(
                    ledger.verify_pack_integrity(_rehash(forged))["overall_valid"]
                )

    def test_a_worse_quality_file_lowers_the_grade(self) -> None:
        lines = QUALITY.read_text(encoding="utf-8").splitlines()
        changed = [lines[0]]
        for line in lines[1:]:
            period, cohort, size, assessed, exceptions = line.split(",")
            if period >= "2026-W27":
                exceptions = str(int(exceptions) + 4)
            changed.append(",".join((period, cohort, size, assessed, exceptions)))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quality.csv"
            path.write_text("\n".join(changed) + "\n", encoding="utf-8")
            pack = ledger.build_evidence_pack(USAGE, CYCLE, PLAN, quality_path=path)
        confidence = pack["evidence"]["analysis"]["confidence"]
        self.assertEqual("Low", confidence["grade"])
        self.assertIn("confidence.quality_worsened", confidence["reason_codes"])
        self.assertTrue(ledger.verify_pack_integrity(pack)["overall_valid"])

    def test_insufficient_evidence_suppresses_the_new_comparative_values(self) -> None:
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        plan["thresholds"]["minimum_completed_items_per_window"] = 5000
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            pack = ledger.build_evidence_pack(USAGE, CYCLE, path, quality_path=QUALITY)
        analysis = pack["evidence"]["analysis"]
        self.assertEqual("Insufficient", analysis["confidence"]["grade"])
        self.assertTrue(analysis["comparative_metrics_suppressed"])
        self.assertIsNone(analysis["quality"]["review_exception_rate"])
        self.assertIsNone(analysis["quality"]["within_tolerance"])
        self.assertIsNone(analysis["comparison"]["cycle_time_percent"])
        self.assertIsNone(
            analysis["comparison"]["adopter_improvement_exceeds_twice_comparison"]
        )
        self.assertNotIn("narrative.quality", pack["evidence"]["narrative"]["sentence_ids"])
        self.assertTrue(ledger.verify_pack_integrity(pack)["overall_valid"])

    def test_the_demonstration_pack_carries_null_quality_and_comparison(self) -> None:
        pack = ledger.build_evidence_pack(
            DEMONSTRATION / "usage_aggregates.csv",
            DEMONSTRATION / "cycle_time_aggregates.csv",
            DEMONSTRATION / "baseline_plan.json",
        )
        evidence = pack["evidence"]
        self.assertIsNone(evidence["analysis"]["quality"])
        self.assertIsNone(evidence["analysis"]["comparison"])
        self.assertIsNone(evidence["structured_plan"]["cohort_roles"])
        self.assertNotIn("quality", evidence["observation_roots"])
        self.assertNotIn("quality_aggregates", evidence["input_manifest"])
        self.assertEqual("Moderate", evidence["analysis"]["confidence"]["grade"])


class CommandLineTests(unittest.TestCase):
    def _run(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "diffusionledger.py"), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_analyse_with_quality_then_verify_with_original_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "out"
            analysed = self._run(
                "analyse",
                "--usage", str(USAGE),
                "--cycle-time", str(CYCLE),
                "--plan", str(PLAN),
                "--quality", str(QUALITY),
                "--output", str(output),
                "--html",
            )
            self.assertEqual(0, analysed.returncode, analysed.stderr)
            self.assertIn("Confidence: High", analysed.stdout)
            pack_path = output / "evidence_pack.json"
            originals = {
                "usage": USAGE,
                "cycle_time": CYCLE,
                "plan": PLAN,
                "quality": QUALITY,
            }
            report = verifier.verify_pack_file(pack_path, originals)
            self.assertTrue(report["overall_valid"])
            self.assertEqual("match", report["original_inputs"]["quality_aggregates"])
            self.assertIn(
                "Original input quality_aggregates: MATCH",
                verifier.render_report(report),
            )
            unsupplied = verifier.verify_pack_file(pack_path, {})
            self.assertEqual(
                "not_supplied", unsupplied["original_inputs"]["quality_aggregates"]
            )
            wrong = verifier.verify_pack_file(
                pack_path, {**originals, "quality": CYCLE}
            )
            self.assertFalse(wrong["overall_valid"])
            self.assertEqual("mismatch", wrong["original_inputs"]["quality_aggregates"])
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                exit_code = verifier.main(
                    [str(pack_path), "--quality", str(CYCLE), "--json"]
                )
            self.assertEqual(verifier.EXIT_FAIL, exit_code)
            self.assertFalse(json.loads(printed.getvalue())["overall_valid"])

    def test_verifier_reports_no_quality_input_for_a_pack_without_one(self) -> None:
        pack = ledger.build_evidence_pack(
            DEMONSTRATION / "usage_aggregates.csv",
            DEMONSTRATION / "cycle_time_aggregates.csv",
            DEMONSTRATION / "baseline_plan.json",
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pack.json"
            path.write_text(json.dumps(pack), encoding="utf-8")
            report = verifier.verify_pack_file(path, {})
            self.assertNotIn("quality_aggregates", report["original_inputs"])
            claimed = verifier.verify_pack_file(path, {"quality": QUALITY})
            self.assertFalse(claimed["overall_valid"])
            self.assertEqual(
                "mismatch", claimed["original_inputs"]["quality_aggregates"]
            )

    def test_analyse_refuses_a_missing_or_unexpected_quality_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "out"
            missing = self._run(
                "analyse",
                "--usage", str(USAGE),
                "--cycle-time", str(CYCLE),
                "--plan", str(PLAN),
                "--output", str(output),
            )
            self.assertNotEqual(0, missing.returncode)
            self.assertFalse((output / "evidence_pack.json").exists())
            unexpected = self._run(
                "analyse",
                "--usage", str(DEMONSTRATION / "usage_aggregates.csv"),
                "--cycle-time", str(DEMONSTRATION / "cycle_time_aggregates.csv"),
                "--plan", str(DEMONSTRATION / "baseline_plan.json"),
                "--quality", str(QUALITY),
                "--output", str(output),
            )
            self.assertNotEqual(0, unexpected.returncode)
            self.assertFalse((output / "evidence_pack.json").exists())


if __name__ == "__main__":
    unittest.main()
