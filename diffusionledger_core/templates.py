"""Templates responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Sequence
from .analysis import (
    _change_verb,
    _decoded_analysis,
)
from .contracts import (
    ACTION_ID_TO_TEXT,
    ASSOCIATION_ID_TO_TEXT,
    CEILING_ID_TO_TEXT,
    CONFIDENCE_ID_TO_TEXT,
    CUSTOMER_CONTEXT_SOURCE,
    CUSTOMER_CONTEXT_STATUS,
    DataValidationError,
    SYSTEM_TEMPLATE_SOURCE,
    TEMPLATE_REGISTRY_VERSION,
)


def _required_limitations(
    financial_context: dict[str, Any],
    quality_guardrail: dict[str, Any],
) -> list[str]:
    derived_conversion = any(
        bool(financial_context[currency]["calculated_by_agent"])
        for currency in ("aud", "usd")
    )
    limitations = [
        "This synthetic dataset cannot demonstrate production data permissions.",
        "Exploratory correlation remains vulnerable to shared time trends.",
        "The cohort rule cannot prevent differencing across repeated periods.",
        (
            "Customer-supplied financial inputs and agent-derived currency "
            "conversions remain unverified scenario values."
            if derived_conversion
            else "Customer supplied financial values remain unverified scenario inputs."
        ),
        "Review periods may contain other unrecorded operational confounders.",
    ]
    if not quality_guardrail.get("available"):
        limitations.insert(
            2,
            "No quality measure was supplied for this demonstration.",
        )
    return limitations


def _limitations(plan: dict[str, Any]) -> list[str]:
    return _required_limitations(
        plan["financial_context"],
        plan["quality_guardrail"],
    )


STATIC_TEMPLATES = {
    **CONFIDENCE_ID_TO_TEXT,
    **CEILING_ID_TO_TEXT,
    **ACTION_ID_TO_TEXT,
    **ASSOCIATION_ID_TO_TEXT,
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
    "narrative.quality": (
        "The share of assessed items with a quality exception moved from "
        "{baseline_quality:.1f}% to {review_quality:.1f}%."
    ),
    "narrative.comparison": (
        "Median cycle time changed by {adopter_change:.1f}% in adopter cohorts "
        "and by {comparison_change:.1f}% in comparison cohorts over the same periods."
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
    "limitation.quality_supplied": (
        "The quality measure is a customer supplied aggregate, and its "
        "definition remains unverified by this system."
    ),
    "limitation.comparison_descriptive": (
        "Comparison cohorts were declared by the customer and were not "
        "randomly assigned, so the comparison is descriptive only."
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


NARRATOR_ID_ALIASES = {
    "insufficient": "narrative.insufficient",
    "action": "narrative.insufficient_action",
    "usage": "narrative.usage",
    "cycle_time": "narrative.cycle_time",
    "association": "narrative.association",
    "confidence": "narrative.confidence",
    "quality": "narrative.quality",
    "comparison": "narrative.comparison",
}


def _context_record(identifier: str, value: str) -> dict[str, Any]:
    return {
        "id": identifier,
        "value": value,
        "source": CUSTOMER_CONTEXT_SOURCE,
        "verification_status": CUSTOMER_CONTEXT_STATUS,
        "authoritative": False,
    }


def _customer_context(plan: dict[str, Any]) -> dict[str, Any]:
    records = [
        _context_record("initiative.name", plan["initiative_name"]),
        _context_record("initiative.workflow", plan["workflow"]),
        _context_record("initiative.decision_question", plan["decision_question"]),
        _context_record("measure.label", plan["measure"]["label"]),
        _context_record(
            "owner.business_role", plan["owners"]["business_owner_role"]
        ),
        _context_record(
            "owner.finance_role", plan["owners"]["finance_reviewer_role"]
        ),
        _context_record(
            "quality.notes", plan["quality_guardrail"]["notes"]
        ),
        _context_record(
            "financial.status", plan["financial_context"]["status"]
        ),
    ]
    for index, item in enumerate(plan["interventions"]):
        records.append(
            _context_record(f"intervention.{index}.description", item["description"])
        )
    for index, item in enumerate(plan["known_confounders"]):
        records.append(
            _context_record(f"confounder.{index}.description", item["description"])
        )
    for currency in ("aud", "usd"):
        value = plan["financial_context"][currency]
        if value is not None and not value["calculated_by_agent"]:
            records.append(
                _context_record(f"financial.{currency}.basis", value["basis"])
            )
    exchange = plan["financial_context"]["exchange_rate"]
    if exchange is not None:
        records.append(
            _context_record("financial.exchange_rate.source", exchange["source"])
        )
    return {
        "source": CUSTOMER_CONTEXT_SOURCE,
        "verification_status": CUSTOMER_CONTEXT_STATUS,
        "authoritative": False,
        "influence": "excluded_from_calculations_grades_and_claims",
        "records": records,
    }


def _template_parameters(analysis: dict[str, Any]) -> dict[str, Any]:
    decoded = _decoded_analysis(analysis)
    if decoded is None:
        raise DataValidationError("analysis cannot render governed templates.")
    baseline_usage = decoded["baseline"]["usage"]
    review_usage = decoded["review"]["usage"]
    baseline_cycle = decoded["baseline"]["cycle_time"]
    review_cycle = decoded["review"]["cycle_time"]
    quality = decoded.get("quality")
    comparison = decoded.get("comparison")
    return {
        "usage_direction": _change_verb(
            decoded["changes"]["active_user_rate_percent"]
        ),
        "cycle_direction": _change_verb(decoded["changes"]["cycle_time_percent"]),
        "baseline_usage": (
            baseline_usage["active_user_rate"] * 100 if baseline_usage else 0.0
        ),
        "review_usage": (
            review_usage["active_user_rate"] * 100 if review_usage else 0.0
        ),
        "baseline_cycle": (
            baseline_cycle["median_cohort_period_cycle_time_hours"]
            if baseline_cycle else 0.0
        ),
        "review_cycle": (
            review_cycle["median_cohort_period_cycle_time_hours"]
            if review_cycle else 0.0
        ),
        "grade_lower": decoded["confidence"]["grade"].lower(),
        "baseline_quality": _percent_or_zero(quality, "baseline_exception_rate"),
        "review_quality": _percent_or_zero(quality, "review_exception_rate"),
        "adopter_change": decoded["changes"]["cycle_time_percent"] or 0.0,
        "comparison_change": (
            (comparison or {}).get("cycle_time_percent") or 0.0
        ),
    }


def _percent_or_zero(block: dict[str, Any] | None, field: str) -> float:
    value = (block or {}).get(field)
    return value * 100 if value is not None else 0.0


def _render_template(template_id: str, analysis: dict[str, Any]) -> str:
    template = STATIC_TEMPLATES.get(template_id)
    if template is None:
        raise DataValidationError(f"template id '{template_id}' is unsupported.")
    return template.format(**_template_parameters(analysis))


def _authoritative_record(
    template_id: str, analysis: dict[str, Any]
) -> dict[str, Any]:
    return {
        "template_id": template_id,
        "text": _render_template(template_id, analysis),
        "source": SYSTEM_TEMPLATE_SOURCE,
        "registry_version": TEMPLATE_REGISTRY_VERSION,
    }


def _eligible_narrative_ids(analysis: dict[str, Any]) -> list[str]:
    if analysis["confidence"]["grade"] == "Insufficient":
        return ["narrative.insufficient", "narrative.insufficient_action"]
    eligible = [
        "narrative.usage",
        "narrative.cycle_time",
        "narrative.association",
    ]
    quality = analysis.get("quality")
    if quality is not None and quality["sufficient"]:
        eligible.append("narrative.quality")
    comparison = analysis.get("comparison")
    if comparison is not None and comparison["sufficient"]:
        eligible.append("narrative.comparison")
    eligible.append("narrative.confidence")
    return eligible


def _structured_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "initiative_id": plan["initiative_id"],
        "data_classification": plan["data_classification"],
        "as_of_date": plan["as_of_date"],
        "baseline_periods": plan["baseline_periods"],
        "review_periods": plan["review_periods"],
        "measure": {
            "field": plan["measure"]["field"],
            "direction": plan["measure"]["direction"],
            "unit": plan["measure"]["unit"],
        },
        "thresholds": copy.deepcopy(plan["thresholds"]),
        "interventions": [
            {
                "period": item["period"],
                "context_id": f"intervention.{index}.description",
            }
            for index, item in enumerate(plan["interventions"])
        ],
        "known_confounders": [
            {"severity": item["severity"], "status": item["status"]}
            for item in plan["known_confounders"]
        ],
        "quality_guardrail_available": plan["quality_guardrail"]["available"],
        "quality_guardrail_measure": plan["quality_guardrail"].get("measure"),
        "quality_guardrail_maximum_exception_rate_increase": plan[
            "quality_guardrail"
        ].get("maximum_exception_rate_increase"),
        "cohort_roles": copy.deepcopy(plan.get("cohort_roles")),
        "raw_retention_days": plan["raw_retention_days"],
    }


def _limitation_ids(plan: dict[str, Any]) -> list[str]:
    identifiers = [
        "limitation.synthetic_permissions",
        "limitation.time_trends",
        "limitation.differencing",
    ]
    if not plan["quality_guardrail"]["available"]:
        identifiers.append("limitation.quality_missing")
    if plan["quality_guardrail"].get("measure") is not None:
        identifiers.append("limitation.quality_supplied")
    if plan.get("cohort_roles") is not None:
        identifiers.append("limitation.comparison_descriptive")
    derived = any(
        plan["financial_context"][currency]["calculated_by_agent"]
        for currency in ("aud", "usd")
    )
    identifiers.extend(
        [
            "limitation.finance_derived" if derived else "limitation.finance_supplied",
            "limitation.confounders",
        ]
    )
    return identifiers


def _context_by_id(evidence: dict[str, Any]) -> dict[str, str]:
    return {
        item["id"]: item["value"]
        for item in evidence["customer_context"]["records"]
    }
