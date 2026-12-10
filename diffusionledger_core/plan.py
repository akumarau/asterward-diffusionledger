"""Plan responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    COHORT_ID_PATTERN,
    CONFOUNDER_SEVERITIES,
    CONTRACT_VERSION,
    DIRECT_IDENTIFIER_PATTERN,
    DataValidationError,
    MAX_PLAN_INPUT_BYTES,
    MAX_RAW_RETENTION_DAYS,
    OPTIONAL_PLAN_FIELDS,
    PLAN_FIELDS,
    QUALITY_MEASURES,
    PrivacyViolation,
    RATIO_DECIMAL_PLACES,
    REVIEWER_REFERENCE_PATTERN,
)
from .finance import (
    _normalise_financial_context,
)
from .jsonio import (
    _parse_json_snapshot,
    _read_input_snapshot,
)
from .periods import (
    _period_key,
    _validate_date,
    _validate_periods,
)
from .privacy import (
    _prohibited_name,
    _scan_json_keys,
    _scan_json_values,
)


def _validate_object_keys(
    value: Any,
    allowed: set[str],
    location: str,
    required: set[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DataValidationError(f"{location} must be an object.")
    unknown = sorted(set(value) - allowed)
    if unknown:
        prohibited = [key for key in unknown if _prohibited_name(key)]
        if prohibited:
            raise PrivacyViolation(
                f"{location} contains prohibited fields: "
                + ", ".join(prohibited)
                + "."
            )
        raise DataValidationError(
            f"{location} contains unsupported fields: "
            + ", ".join(unknown)
            + "."
        )
    missing = sorted((required or allowed) - set(value))
    if missing:
        raise DataValidationError(
            f"{location} is missing fields: {', '.join(missing)}."
        )
    return value


def _require_nonempty_text(value: Any, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{location} must be non-empty text.")
    return value.strip()


def _validate_plan_schema(plan: dict[str, Any]) -> None:
    _validate_object_keys(
        plan,
        PLAN_FIELDS | OPTIONAL_PLAN_FIELDS,
        "baseline plan",
        required=PLAN_FIELDS,
    )
    _validate_object_keys(
        plan["measure"],
        {"field", "label", "direction", "unit"},
        "measure",
    )
    _validate_object_keys(
        plan["thresholds"],
        {
            "minimum_period_coverage_ratio",
            "minimum_completed_items_per_window",
            "minimum_directional_consistency",
            "minimum_absolute_correlation",
        },
        "thresholds",
    )
    if not isinstance(plan["interventions"], list):
        raise DataValidationError("interventions must be a list.")
    for index, intervention in enumerate(plan["interventions"], start=1):
        _validate_object_keys(
            intervention,
            {"period", "description"},
            f"intervention {index}",
        )
    if not isinstance(plan["known_confounders"], list):
        raise DataValidationError("known confounders must be a list.")
    for index, confounder in enumerate(plan["known_confounders"], start=1):
        _validate_object_keys(
            confounder,
            {"severity", "status", "description"},
            f"confounder {index}",
        )
    _validate_object_keys(
        plan["owners"],
        {"business_owner_role", "finance_reviewer_role"},
        "owners",
    )
    financial = _validate_object_keys(
        plan["financial_context"],
        {"status", "aud", "usd", "exchange_rate"},
        "financial context",
        required={"status"},
    )
    for currency in ("aud", "usd"):
        if financial.get(currency) is not None:
            _validate_object_keys(
                financial[currency],
                {"amount", "basis"},
                f"{currency.upper()} financial context",
            )
    if financial.get("exchange_rate") is not None:
        _validate_object_keys(
            financial["exchange_rate"],
            {"usd_per_aud", "as_of_date", "source"},
            "exchange rate",
        )
    _validate_object_keys(
        plan["quality_guardrail"],
        {"available", "notes", "measure", "maximum_exception_rate_increase"},
        "quality guardrail",
        required={"available", "notes"},
    )
    if "cohort_roles" in plan:
        _validate_object_keys(
            plan["cohort_roles"],
            {"adopter", "comparison"},
            "cohort roles",
        )


def _validate_plan_text_contracts(plan: dict[str, Any]) -> None:
    for field in (
        "schema_version",
        "initiative_id",
        "initiative_name",
        "workflow",
        "data_classification",
        "as_of_date",
        "decision_question",
    ):
        _require_nonempty_text(plan[field], field.replace("_", " "))

    initiative_id = plan["initiative_id"]
    if (
        not REVIEWER_REFERENCE_PATTERN.fullmatch(initiative_id)
        or _prohibited_name(initiative_id)
        or DIRECT_IDENTIFIER_PATTERN.search(initiative_id)
    ):
        raise PrivacyViolation("initiative identifier is unsafe.")

    for field in ("baseline_periods", "review_periods"):
        values = plan[field]
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise DataValidationError(
                f"{field.replace('_', ' ')} must be a list of ISO weeks."
            )

    for field in ("field", "label", "direction", "unit"):
        _require_nonempty_text(plan["measure"][field], f"measure {field}")
    for index, intervention in enumerate(plan["interventions"], start=1):
        _require_nonempty_text(
            intervention["period"],
            f"intervention {index} period",
        )
        _require_nonempty_text(
            intervention["description"],
            f"intervention {index} description",
        )
    for index, confounder in enumerate(plan["known_confounders"], start=1):
        _require_nonempty_text(
            confounder["severity"],
            f"confounder {index} severity",
        )
        _require_nonempty_text(
            confounder["status"],
            f"confounder {index} status",
        )
        _require_nonempty_text(
            confounder["description"],
            f"confounder {index} description",
        )
    for field in ("business_owner_role", "finance_reviewer_role"):
        _require_nonempty_text(plan["owners"][field], field.replace("_", " "))

    financial = plan["financial_context"]
    _require_nonempty_text(financial["status"], "financial context status")
    for currency in ("aud", "usd"):
        if financial.get(currency) is not None:
            _require_nonempty_text(
                financial[currency]["basis"],
                f"{currency.upper()} financial basis",
            )
    if financial.get("exchange_rate") is not None:
        _require_nonempty_text(
            financial["exchange_rate"]["as_of_date"],
            "exchange rate date",
        )
        _require_nonempty_text(
            financial["exchange_rate"]["source"],
            "exchange rate source",
        )
    _require_nonempty_text(
        plan["quality_guardrail"]["notes"],
        "quality guardrail notes",
    )


def _validate_ratio(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DataValidationError(
            f"baseline plan has invalid ratio '{field}'."
        )
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise DataValidationError(
            f"baseline plan ratio '{field}' must be between zero and one."
        )
    if number != round(number, RATIO_DECIMAL_PLACES):
        raise DataValidationError(
            f"baseline plan ratio '{field}' must use no more than "
            f"{RATIO_DECIMAL_PLACES} decimal places."
        )
    return number


def _require_json_integer(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DataValidationError(
            f"baseline plan field '{field}' must be an integer."
        )
    return value


def _normalise_quality_guardrail(guardrail: dict[str, Any]) -> dict[str, Any]:
    """A measured guardrail names its measure and its tolerance together."""
    measure = guardrail.get("measure")
    tolerance = guardrail.get("maximum_exception_rate_increase")
    if (measure is None) != (tolerance is None):
        raise DataValidationError(
            "quality guardrail must declare measure and "
            "maximum_exception_rate_increase together."
        )
    if measure is not None:
        if measure not in QUALITY_MEASURES:
            raise DataValidationError(
                "quality guardrail measure must be rework_rate or defect_rate."
            )
        if not guardrail["available"]:
            raise DataValidationError(
                "a measured quality guardrail must be marked available."
            )
        tolerance = _validate_ratio(tolerance, "maximum_exception_rate_increase")
    return {
        "available": guardrail["available"],
        "notes": guardrail["notes"],
        "measure": measure,
        "maximum_exception_rate_increase": tolerance,
    }


def _normalise_cohort_roles(roles: Any) -> dict[str, list[str]] | None:
    """Adopter and comparison cohorts are declared, never inferred from usage."""
    if roles is None:
        return None
    normalised: dict[str, list[str]] = {}
    for role in ("adopter", "comparison"):
        identifiers = roles[role]
        if (
            not isinstance(identifiers, list)
            or not identifiers
            or not all(isinstance(value, str) for value in identifiers)
        ):
            raise DataValidationError(
                f"cohort roles {role} must be a non-empty list of cohort identifiers."
            )
        cleaned = [value.strip() for value in identifiers]
        for value in cleaned:
            if (
                not COHORT_ID_PATTERN.fullmatch(value)
                or _prohibited_name(value)
                or DIRECT_IDENTIFIER_PATTERN.search(value)
            ):
                raise PrivacyViolation(
                    f"cohort roles {role} has an unsafe cohort identifier."
                )
        if len(set(cleaned)) != len(cleaned):
            raise DataValidationError(
                f"cohort roles {role} repeats a cohort identifier."
            )
        normalised[role] = sorted(cleaned)
    if set(normalised["adopter"]) & set(normalised["comparison"]):
        raise DataValidationError(
            "a cohort cannot be both an adopter and a comparison cohort."
        )
    return normalised


def load_plan(path: Path) -> dict[str, Any]:
    snapshot = _read_input_snapshot(
        path,
        MAX_PLAN_INPUT_BYTES,
        "baseline plan",
    )
    return _parse_plan(snapshot)


def _parse_plan(snapshot: bytes) -> dict[str, Any]:
    plan = _parse_json_snapshot(snapshot, "baseline plan")
    if not isinstance(plan, dict):
        raise DataValidationError("baseline plan must contain one JSON object.")
    _scan_json_keys(plan)
    _scan_json_values(plan)
    if plan.get("schema_version") != CONTRACT_VERSION:
        raise DataValidationError(
            "baseline plan schema version is unsupported; version 1.0 free-text "
            "plans are not migrated implicitly and must be rewritten as version 2.0."
        )
    _validate_plan_schema(plan)
    _validate_plan_text_contracts(plan)
    if plan["data_classification"] not in {
        "synthetic",
        "customer_supplied_aggregate",
    }:
        raise DataValidationError(
            "baseline plan has unsupported data classification."
        )
    _validate_date(str(plan["as_of_date"]), "as_of_date")
    baseline_periods = [str(value).strip() for value in plan["baseline_periods"]]
    review_periods = [str(value).strip() for value in plan["review_periods"]]
    if not baseline_periods or not review_periods:
        raise DataValidationError(
            "baseline and review periods must both contain values."
        )
    _validate_periods(baseline_periods, review_periods)
    for index, intervention in enumerate(plan["interventions"], start=1):
        intervention["period"] = intervention["period"].strip()
        _period_key(intervention["period"], f"intervention {index} period")
    for index, confounder in enumerate(plan["known_confounders"], start=1):
        severity = confounder["severity"].strip().lower()
        status = confounder["status"].strip().lower()
        if severity not in CONFOUNDER_SEVERITIES:
            raise DataValidationError(
                f"confounder {index} has unsupported severity."
            )
        if status not in {"documented", "unresolved", "addressed", "closed"}:
            raise DataValidationError(
                f"confounder {index} has unsupported status code."
            )
        confounder["severity"] = severity
        confounder["status"] = status
    measure = plan["measure"]
    if (
        measure["field"] != "median_cycle_time_hours"
        or measure["direction"] != "lower"
        or measure["unit"] != "hours"
    ):
        raise DataValidationError(
            "prototype supports lower-is-favourable median cycle time hours only."
        )
    if not isinstance(plan["quality_guardrail"]["available"], bool):
        raise DataValidationError(
            "quality guardrail availability must be boolean."
        )
    plan["quality_guardrail"] = _normalise_quality_guardrail(
        plan["quality_guardrail"]
    )
    plan["cohort_roles"] = _normalise_cohort_roles(plan.get("cohort_roles"))
    thresholds = plan["thresholds"]
    for field in (
        "minimum_period_coverage_ratio",
        "minimum_directional_consistency",
        "minimum_absolute_correlation",
    ):
        thresholds[field] = _validate_ratio(thresholds.get(field), field)
    minimum_items = _require_json_integer(
        thresholds["minimum_completed_items_per_window"],
        "minimum_completed_items_per_window",
    )
    if minimum_items <= 0:
        raise DataValidationError("completed item threshold must exceed zero.")
    thresholds["minimum_completed_items_per_window"] = minimum_items
    retention_days = _require_json_integer(
        plan["raw_retention_days"], "raw_retention_days"
    )
    if retention_days < 0 or retention_days > MAX_RAW_RETENTION_DAYS:
        raise PrivacyViolation(
            f"raw retention must remain between zero and {MAX_RAW_RETENTION_DAYS} days."
        )
    plan["raw_retention_days"] = retention_days
    plan["baseline_periods"] = baseline_periods
    plan["review_periods"] = review_periods
    plan["financial_context"] = _normalise_financial_context(
        plan["financial_context"]
    )
    return plan


def build_plan_template(
    *,
    initiative_id: str,
    initiative_name: str,
    workflow: str,
    baseline_periods: Sequence[str],
    review_periods: Sequence[str],
    as_of_date: str,
    decision_question: str = "Should reviewers continue this workflow trial using stronger evidence?",
    data_classification: str = "customer_supplied_aggregate",
    minimum_period_coverage_ratio: float = 1.0,
    minimum_completed_items_per_window: int = 100,
    minimum_directional_consistency: float = 0.75,
    minimum_absolute_correlation: float = 0.5,
    intervention_description: str = "A structured workflow update started before the review window.",
    confounder_description: str = "Operational volume varied across cohorts during the review window.",
    confounder_severity: str = "moderate",
    confounder_status: str = "documented",
    business_owner_role: str = "Operations lead",
    finance_reviewer_role: str = "Finance reviewer",
    aud_amount: float = 100000.0,
    usd_per_aud: float = 0.65,
    financial_status: str = "customer_supplied_planning_scenario",
    financial_basis: str = "Declared annual planning baseline for review context only.",
    exchange_rate_source: str = "Declared planning treasury rate, not a spot market quote.",
    quality_guardrail_available: bool = False,
    quality_guardrail_notes: str = "No aggregate quality measure accompanies this dataset.",
    raw_retention_days: int = 0,
) -> dict[str, Any]:
    """Build and validate a schema 2.0 baseline plan from concise parameters."""
    import json

    base_list = [str(p).strip() for p in baseline_periods if str(p).strip()]
    rev_list = [str(p).strip() for p in review_periods if str(p).strip()]
    first_review = rev_list[0] if rev_list else "2026-W27"
    usd_amount = round(float(aud_amount) * float(usd_per_aud), 2)
    candidate: dict[str, Any] = {
        "schema_version": CONTRACT_VERSION,
        "initiative_id": initiative_id,
        "initiative_name": initiative_name,
        "workflow": workflow,
        "data_classification": data_classification,
        "as_of_date": as_of_date,
        "decision_question": decision_question,
        "baseline_periods": base_list,
        "review_periods": rev_list,
        "measure": {
            "field": "median_cycle_time_hours",
            "label": "Median cycle time",
            "direction": "lower",
            "unit": "hours",
        },
        "thresholds": {
            "minimum_period_coverage_ratio": minimum_period_coverage_ratio,
            "minimum_completed_items_per_window": minimum_completed_items_per_window,
            "minimum_directional_consistency": minimum_directional_consistency,
            "minimum_absolute_correlation": minimum_absolute_correlation,
        },
        "interventions": [
            {
                "period": first_review,
                "description": intervention_description,
            }
        ],
        "known_confounders": [
            {
                "severity": confounder_severity,
                "status": confounder_status,
                "description": confounder_description,
            }
        ],
        "owners": {
            "business_owner_role": business_owner_role,
            "finance_reviewer_role": finance_reviewer_role,
        },
        "financial_context": {
            "status": financial_status,
            "aud": {
                "amount": aud_amount,
                "basis": financial_basis,
            },
            "usd": {
                "amount": usd_amount,
                "basis": financial_basis,
            },
            "exchange_rate": {
                "usd_per_aud": usd_per_aud,
                "as_of_date": as_of_date,
                "source": exchange_rate_source,
            },
        },
        "quality_guardrail": {
            "available": quality_guardrail_available,
            "notes": quality_guardrail_notes,
        },
        "raw_retention_days": raw_retention_days,
    }
    _parse_plan(json.dumps(candidate).encode("utf-8"))
    return candidate
