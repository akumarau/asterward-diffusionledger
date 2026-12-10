"""Schema checks responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Sequence
from .analysis import (
    _confidence_grade,
    _exceeds_twice_comparison,
    _insufficient_confidence,
    _percentage_change,
)
from .causal import (
    _find_causal_assertion,
)
from .contracts import (
    COHORT_ID_PATTERN,
    CONFOUNDER_SEVERITIES,
    CUSTOMER_CONTEXT_SOURCE,
    CUSTOMER_CONTEXT_STATUS,
    DIRECT_IDENTIFIER_PATTERN,
    DataValidationError,
    EMAIL_PATTERN,
    MARKDOWN_CONTROL_PATTERN,
    MAX_AGGREGATE_INPUT_BYTES,
    MAX_PLAN_INPUT_BYTES,
    MAX_RAW_RETENTION_DAYS,
    MIN_COHORT_SIZE,
    NARRATOR_ERROR_CODES,
    PERCENT_DECIMAL_PLACES,
    PRIVACY_DIFFERENCING_RISK,
    PRIVACY_ENFORCEMENT_SCOPE,
    PRIVACY_INDIVIDUAL_SCORING,
    PRIVACY_PERSON_LEVEL_JOINS,
    PRIVACY_PROMPT_CONTENT,
    PROMPT_CONTENT_PATTERN,
    PROMPT_INJECTION_PATTERN,
    PrivacyViolation,
    QUALITY_MEASURES,
    RATIO_DECIMAL_PLACES,
    RETENTION_ENFORCEMENT_SCOPE,
    REVIEWER_REFERENCE_PATTERN,
    REVIEW_REASON_CODES,
    SHA256_PATTERN,
    SYSTEM_TEMPLATE_SOURCE,
    TEMPLATE_REGISTRY_VERSION,
)
from .narration import (
    _approved_narrative_sentences,
    _deterministic_narrative,
)
from .periods import (
    _validate_periods,
)
from .privacy import (
    _contains_payment_card,
    _reject_sensitive_text,
)
from .templates import (
    STATIC_TEMPLATES,
    _render_template,
)
from .validation import (
    _canonical_decimal,
    _exact_object,
    _finite_number,
    _json_integer,
    _nonempty_text,
    _optional_canonical_decimal,
    _safe_identifier,
    _valid_iso_date_text,
    _valid_iso_period_text,
)


def _valid_manifest_entry(
    value: Any,
    role: str,
    maximum_bytes: int,
    plan: bool = False,
) -> bool:
    if not _exact_object(value, {"role", "sha256", "size_bytes", "rows"}):
        return False
    return (
        value["role"] == role
        and isinstance(value["sha256"], str)
        and SHA256_PATTERN.fullmatch(value["sha256"]) is not None
        and _json_integer(value["size_bytes"], 1)
        and value["size_bytes"] <= maximum_bytes
        and _json_integer(value["rows"], 1)
        and (not plan or value["rows"] == 1)
    )


def _valid_input_manifest(value: Any) -> bool:
    fields = {
        "usage_aggregates",
        "cycle_time_aggregates",
        "baseline_plan",
    }
    if isinstance(value, dict) and "quality_aggregates" in value:
        if not _valid_manifest_entry(
            value["quality_aggregates"],
            "quality_aggregates",
            MAX_AGGREGATE_INPUT_BYTES,
        ):
            return False
        fields = fields | {"quality_aggregates"}
    return (
        _exact_object(value, fields)
        and _valid_manifest_entry(
            value["usage_aggregates"],
            "usage_aggregates",
            MAX_AGGREGATE_INPUT_BYTES,
        )
        and _valid_manifest_entry(
            value["cycle_time_aggregates"],
            "cycle_time_aggregates",
            MAX_AGGREGATE_INPUT_BYTES,
        )
        and _valid_manifest_entry(
            value["baseline_plan"],
            "baseline_plan",
            MAX_PLAN_INPUT_BYTES,
            plan=True,
        )
    )


def _valid_privacy_record(value: Any) -> bool:
    fields = {
        "status",
        "minimum_cohort_size",
        "smallest_observed_cohort",
        "prompt_content",
        "individual_scoring",
        "cross_vendor_person_joins",
        "differencing_risk",
        "enforcement_scope",
    }
    scope_fields = {
        "cohort_minimum",
        "prompt_fields",
        "person_level_joins",
    }
    if not _exact_object(value, fields):
        return False
    scope = value["enforcement_scope"]
    return (
        value["status"] == "passed"
        and value["minimum_cohort_size"] == MIN_COHORT_SIZE
        and _json_integer(value["smallest_observed_cohort"], MIN_COHORT_SIZE)
        and value["smallest_observed_cohort"]
        >= value["minimum_cohort_size"]
        and value["prompt_content"] == PRIVACY_PROMPT_CONTENT
        and value["individual_scoring"] == PRIVACY_INDIVIDUAL_SCORING
        and value["cross_vendor_person_joins"] == PRIVACY_PERSON_LEVEL_JOINS
        and value["differencing_risk"] == PRIVACY_DIFFERENCING_RISK
        and _exact_object(scope, scope_fields)
        and scope == PRIVACY_ENFORCEMENT_SCOPE
    )


def _valid_retention_record(value: Any) -> bool:
    fields = {
        "raw_retention_days",
        "maximum_raw_retention_days",
        "raw_copies_created",
        "source_files_modified",
        "derived_aggregates_retained",
        "enforcement_scope",
    }
    return (
        _exact_object(value, fields)
        and _json_integer(value["raw_retention_days"], 0)
        and value["raw_retention_days"] <= MAX_RAW_RETENTION_DAYS
        and value["maximum_raw_retention_days"] == MAX_RAW_RETENTION_DAYS
        and value["raw_copies_created"] is False
        and value["source_files_modified"] is False
        and value["derived_aggregates_retained"] is True
        and value["enforcement_scope"] == RETENTION_ENFORCEMENT_SCOPE
    )


def _valid_measurement_plan(value: Any) -> bool:
    fields = {
        "baseline_periods",
        "review_periods",
        "measure",
        "thresholds",
        "interventions",
        "known_confounders",
        "quality_guardrail",
        "cohort_roles",
    }
    if not _exact_object(value, fields):
        return False
    if not _valid_cohort_roles(value["cohort_roles"]):
        return False
    baseline = value["baseline_periods"]
    review = value["review_periods"]
    if (
        not isinstance(baseline, list)
        or not isinstance(review, list)
        or not baseline
        or not review
        or not all(_valid_iso_period_text(period) for period in baseline + review)
    ):
        return False
    try:
        _validate_periods(baseline, review)
    except DataValidationError:
        return False

    measure = value["measure"]
    if (
        not _exact_object(measure, {"field", "label", "direction", "unit"})
        or measure["field"] != "median_cycle_time_hours"
        or not _nonempty_text(measure["label"], 500)
        or measure["direction"] != "lower"
        or measure["unit"] != "hours"
    ):
        return False

    thresholds = value["thresholds"]
    threshold_fields = {
        "minimum_period_coverage_ratio",
        "minimum_completed_items_per_window",
        "minimum_directional_consistency",
        "minimum_absolute_correlation",
    }
    if (
        not _exact_object(thresholds, threshold_fields)
        or not _canonical_decimal(
            thresholds["minimum_period_coverage_ratio"],
            RATIO_DECIMAL_PLACES,
            0.0,
            1.0,
        )
        or not _json_integer(
            thresholds["minimum_completed_items_per_window"], 1
        )
        or not _canonical_decimal(
            thresholds["minimum_directional_consistency"],
            RATIO_DECIMAL_PLACES,
            0.0,
            1.0,
        )
        or not _canonical_decimal(
            thresholds["minimum_absolute_correlation"],
            RATIO_DECIMAL_PLACES,
            0.0,
            1.0,
        )
    ):
        return False

    interventions = value["interventions"]
    if not isinstance(interventions, list):
        return False
    for intervention in interventions:
        if (
            not _exact_object(intervention, {"period", "description"})
            or not _valid_iso_period_text(intervention["period"])
            or not _nonempty_text(intervention["description"], 500)
        ):
            return False

    confounders = value["known_confounders"]
    if not isinstance(confounders, list):
        return False
    for confounder in confounders:
        if (
            not _exact_object(
                confounder,
                {"severity", "status", "description"},
            )
            or confounder["severity"] not in CONFOUNDER_SEVERITIES
            or not _nonempty_text(confounder["status"], 500)
            or not _nonempty_text(confounder["description"], 500)
        ):
            return False

    quality = value["quality_guardrail"]
    if (
        not _exact_object(
            quality,
            {"available", "notes", "measure", "maximum_exception_rate_increase"},
        )
        or not isinstance(quality["available"], bool)
        or not _nonempty_text(quality["notes"], 500)
    ):
        return False
    measure = quality["measure"]
    tolerance = quality["maximum_exception_rate_increase"]
    if measure is None:
        return tolerance is None
    return (
        measure in QUALITY_MEASURES
        and quality["available"] is True
        and _canonical_decimal(tolerance, RATIO_DECIMAL_PLACES, 0.0, 1.0)
    )


def _valid_cohort_roles(value: Any) -> bool:
    if value is None:
        return True
    if not _exact_object(value, {"adopter", "comparison"}):
        return False
    for role in ("adopter", "comparison"):
        identifiers = value[role]
        if (
            not isinstance(identifiers, list)
            or not identifiers
            or identifiers != sorted(set(identifiers))
            or not all(
                _safe_identifier(identifier, COHORT_ID_PATTERN)
                for identifier in identifiers
            )
        ):
            return False
    return not set(value["adopter"]) & set(value["comparison"])


def _valid_quality_block(value: Any, suppressed: bool) -> bool:
    counts = (
        "baseline_observations",
        "review_observations",
        "baseline_assessed_items",
        "review_assessed_items",
        "baseline_exception_items",
        "review_exception_items",
    )
    fields = {
        *counts,
        "baseline_exception_rate",
        "review_exception_rate",
        "exception_rate_change_percentage_points",
        "sufficient",
        "within_tolerance",
    }
    if (
        not _exact_object(value, fields)
        or not all(_json_integer(value[field], 0) for field in counts)
        or not isinstance(value["sufficient"], bool)
        or value["within_tolerance"] not in (None, True, False)
        or value["baseline_exception_items"] > value["baseline_assessed_items"]
        or value["review_exception_items"] > value["review_assessed_items"]
        or not all(
            _optional_canonical_decimal(
                value[field], RATIO_DECIMAL_PLACES, 0.0, 1.0
            )
            for field in ("baseline_exception_rate", "review_exception_rate")
        )
        or not _optional_canonical_decimal(
            value["exception_rate_change_percentage_points"],
            PERCENT_DECIMAL_PLACES,
        )
    ):
        return False
    if suppressed:
        return all(
            value[field] is None
            for field in (
                "baseline_exception_rate",
                "review_exception_rate",
                "exception_rate_change_percentage_points",
                "within_tolerance",
            )
        )
    for window in ("baseline", "review"):
        assessed = value[f"{window}_assessed_items"]
        expected = (
            round(value[f"{window}_exception_items"] / assessed, 4)
            if assessed
            else None
        )
        if value[f"{window}_exception_rate"] != expected:
            return False
    baseline_rate = value["baseline_exception_rate"]
    review_rate = value["review_exception_rate"]
    comparable = baseline_rate is not None and review_rate is not None
    expected_change = (
        round((review_rate - baseline_rate) * 100.0, 2) if comparable else None
    )
    return (
        value["exception_rate_change_percentage_points"] == expected_change
        and (value["within_tolerance"] is not None) == value["sufficient"]
        and (comparable or not value["sufficient"])
    )


def _valid_comparison_block(
    value: Any,
    suppressed: bool,
    adopter_cycle_change: Any,
) -> bool:
    counts = (
        "usage_observations",
        "cycle_time_observations",
        "baseline_completed_items",
        "review_completed_items",
    )
    hours = ("baseline_median_cycle_time_hours", "review_median_cycle_time_hours")
    fields = {
        "cohort_ids",
        *counts,
        *hours,
        "cycle_time_percent",
        "review_active_user_rate",
        "difference_in_change_percentage_points",
        "sufficient",
        "adopter_improvement_exceeds_twice_comparison",
    }
    if not _exact_object(value, fields):
        return False
    cohort_ids = value["cohort_ids"]
    if (
        not isinstance(cohort_ids, list)
        or not cohort_ids
        or cohort_ids != sorted(set(cohort_ids))
        or not all(
            _safe_identifier(identifier, COHORT_ID_PATTERN)
            for identifier in cohort_ids
        )
        or not all(_json_integer(value[field], 0) for field in counts)
        or not isinstance(value["sufficient"], bool)
        or value["adopter_improvement_exceeds_twice_comparison"] not in (None, True, False)
        or not all(
            _optional_canonical_decimal(value[field], RATIO_DECIMAL_PLACES, 0.0)
            for field in hours
        )
        or not _optional_canonical_decimal(
            value["review_active_user_rate"], RATIO_DECIMAL_PLACES, 0.0, 1.0
        )
        or not all(
            _optional_canonical_decimal(value[field], PERCENT_DECIMAL_PLACES)
            for field in (
                "cycle_time_percent",
                "difference_in_change_percentage_points",
            )
        )
    ):
        return False
    if suppressed:
        return all(
            value[field] is None
            for field in (
                *hours,
                "cycle_time_percent",
                "review_active_user_rate",
                "difference_in_change_percentage_points",
                "adopter_improvement_exceeds_twice_comparison",
            )
        )
    change = _percentage_change(
        value["baseline_median_cycle_time_hours"],
        value["review_median_cycle_time_hours"],
    )
    difference = value["difference_in_change_percentage_points"]
    expected_difference = (
        round(adopter_cycle_change - change, 2)
        if value["sufficient"]
        and change is not None
        and adopter_cycle_change is not None
        else None
    )
    return (
        value["cycle_time_percent"] == change
        and difference == expected_difference
        and value["adopter_improvement_exceeds_twice_comparison"]
        == (
            _exceeds_twice_comparison(adopter_cycle_change, change)
            if difference is not None
            else None
        )
    )


def _valid_usage_metrics(value: Any) -> bool:
    fields = {
        "active_user_rate",
        "active_users",
        "cohort_exposures",
        "usage_events",
        "events_per_active_user",
    }
    if (
        not _exact_object(value, fields)
        or not _canonical_decimal(
            value["active_user_rate"],
            RATIO_DECIMAL_PLACES,
            0.0,
            1.0,
        )
        or not _json_integer(value["active_users"], 0)
        or not _json_integer(value["cohort_exposures"], 1)
        or value["active_users"] > value["cohort_exposures"]
        or not _json_integer(value["usage_events"], 0)
        or value["usage_events"] < value["active_users"]
        or (
            value["active_users"] == 0
            and value["usage_events"] != 0
        )
        or not _canonical_decimal(
            value["events_per_active_user"],
            RATIO_DECIMAL_PLACES,
            0.0,
        )
    ):
        return False
    expected_rate = round(
        value["active_users"] / value["cohort_exposures"],
        4,
    )
    expected_events = round(
        value["usage_events"] / value["active_users"],
        4,
    ) if value["active_users"] else 0.0
    return (
        value["active_user_rate"] == expected_rate
        and value["events_per_active_user"] == expected_events
    )


def _valid_cycle_metrics(
    value: Any,
    comparative_metrics_suppressed: bool = False,
) -> bool:
    median = (
        value.get("median_cohort_period_cycle_time_hours")
        if isinstance(value, dict)
        else None
    )
    return (
        _exact_object(
            value,
            {
                "median_cohort_period_cycle_time_hours",
                "completed_items",
                "cohort_period_observations",
            },
        )
        and (
            median is None
            if comparative_metrics_suppressed
            else _canonical_decimal(
                median,
                RATIO_DECIMAL_PLACES,
                0.0,
            )
            and median > 0
        )
        and _json_integer(value["completed_items"], 1)
        and _json_integer(value["cohort_period_observations"], 1)
        and value["completed_items"] >= value["cohort_period_observations"]
    )


def _valid_window_metrics(
    value: Any,
    comparative_metrics_suppressed: bool,
) -> bool:
    if not _exact_object(value, {"usage", "cycle_time"}):
        return False
    usage = value["usage"]
    cycle = value["cycle_time"]
    if comparative_metrics_suppressed:
        return (
            usage is None
            and (
                cycle is None
                or _valid_cycle_metrics(
                    cycle,
                    comparative_metrics_suppressed=True,
                )
            )
        )
    return (
        (usage is None or _valid_usage_metrics(usage))
        and (cycle is None or _valid_cycle_metrics(cycle))
        and ((usage is None) == (cycle is None))
    )


def _valid_coverage(value: Any) -> bool:
    fields = {
        "expected_observations",
        "usage_observations",
        "cycle_time_observations",
        "paired_observations",
        "paired_ratio",
    }
    if (
        not _exact_object(value, fields)
        or not all(
            _json_integer(value[field], 0)
            for field in fields
            if field != "paired_ratio"
        )
        or not _canonical_decimal(
            value["paired_ratio"],
            RATIO_DECIMAL_PLACES,
            0.0,
            1.0,
        )
    ):
        return False
    expected = value["expected_observations"]
    if any(
        value[field] > expected
        for field in (
            "usage_observations",
            "cycle_time_observations",
            "paired_observations",
        )
    ):
        return False
    if value["paired_observations"] > min(
        value["usage_observations"],
        value["cycle_time_observations"],
    ):
        return False
    if value["paired_observations"] < max(
        0,
        value["usage_observations"]
        + value["cycle_time_observations"]
        - expected,
    ):
        return False
    expected_ratio = (
        round(value["paired_observations"] / expected, 4)
        if expected
        else 0.0
    )
    return value["paired_ratio"] == expected_ratio


def _valid_confidence(value: Any) -> bool:
    if not _exact_object(
        value,
        {"grade", "reasons", "claim_ceiling", "recommended_action"},
    ):
        return False
    reasons = value["reasons"]
    return (
        value["grade"] in {"High", "Moderate", "Low", "Insufficient"}
        and isinstance(reasons, list)
        and bool(reasons)
        and all(_nonempty_text(reason) for reason in reasons)
        and _nonempty_text(value["claim_ceiling"])
        and _nonempty_text(value["recommended_action"])
    )


def _valid_analysis(value: Any, measurement: dict[str, Any]) -> bool:
    fields = {
        "cohort_ids",
        "baseline",
        "review",
        "changes",
        "coverage",
        "association",
        "quality",
        "comparison",
        "confidence",
        "comparative_metrics_suppressed",
    }
    if not _exact_object(value, fields):
        return False
    cohort_ids = value["cohort_ids"]
    suppressed = value["comparative_metrics_suppressed"]
    quality = value["quality"]
    comparison = value["comparison"]
    roles = measurement["cohort_roles"]
    if (
        not isinstance(suppressed, bool)
        or not isinstance(value["changes"], dict)
        or (quality is None)
        != (measurement["quality_guardrail"]["measure"] is None)
        or (quality is not None and not _valid_quality_block(quality, suppressed))
        or (comparison is None) != (roles is None)
        or (
            comparison is not None
            and (
                not _valid_comparison_block(
                    comparison,
                    suppressed,
                    value["changes"].get("cycle_time_percent"),
                )
                or comparison["cohort_ids"] != roles["comparison"]
                or not isinstance(cohort_ids, list)
                or not set(cohort_ids) <= set(roles["adopter"])
            )
        )
    ):
        return False
    if (
        not isinstance(cohort_ids, list)
        or not cohort_ids
        or cohort_ids != sorted(set(cohort_ids))
        or not all(
            _safe_identifier(identifier, COHORT_ID_PATTERN)
            for identifier in cohort_ids
        )
        or not isinstance(suppressed, bool)
        or not _valid_window_metrics(value["baseline"], suppressed)
        or not _valid_window_metrics(value["review"], suppressed)
    ):
        return False

    changes = value["changes"]
    if (
        not _exact_object(
            changes,
            {
                "active_user_rate_percent",
                "active_user_rate_percentage_points",
                "cycle_time_percent",
            },
        )
        or not all(
            _optional_canonical_decimal(
                changes[field],
                PERCENT_DECIMAL_PLACES,
            )
            for field in changes
        )
    ):
        return False

    coverage = value["coverage"]
    if (
        not _exact_object(coverage, {"baseline", "review"})
        or not _valid_coverage(coverage["baseline"])
        or not _valid_coverage(coverage["review"])
    ):
        return False

    association = value["association"]
    association_fields = {
        "review_window_paired_observations",
        "exploratory_review_window_correlation",
        "correlation_used_for_confidence",
        "exploratory_threshold_met",
        "directional_consistency",
        "baseline_cycle_time_slope_hours_per_period",
        "review_cycle_time_slope_hours_per_period",
        "slope_change_hours_per_period",
        "review_cycle_time_slope_tolerance_hours_per_period",
        "review_cycle_time_trend_rising",
        "projected_review_cycle_time_hours",
        "review_deviation_from_projection_hours",
        "projection_tolerance_hours",
        "review_beyond_baseline_trend",
        "pre_existing_favourable_cycle_time_trend",
        "interpretation",
    }
    confidence = value["confidence"]
    if (
        not _exact_object(association, association_fields)
        or not _valid_confidence(confidence)
        or association["correlation_used_for_confidence"] is not False
    ):
        return False

    if suppressed:
        if any(
            association[field] is not None
            for field in association_fields - {"correlation_used_for_confidence"}
        ):
            return False
        if any(changes[field] is not None for field in changes):
            return False
        if (
            value["baseline"]["usage"] is not None
            or value["review"]["usage"] is not None
        ):
            return False
    else:
        if (
            value["baseline"]["usage"] is None
            or value["baseline"]["cycle_time"] is None
            or value["review"]["usage"] is None
            or value["review"]["cycle_time"] is None
        ):
            return False
        if (
            not _json_integer(
                association["review_window_paired_observations"],
                0,
            )
            or not _optional_canonical_decimal(
                association["exploratory_review_window_correlation"],
                RATIO_DECIMAL_PLACES,
                -1.0,
                1.0,
            )
            or not isinstance(association["exploratory_threshold_met"], bool)
            or not _optional_canonical_decimal(
                association["directional_consistency"],
                RATIO_DECIMAL_PLACES,
                0.0,
                1.0,
            )
            or not all(
                _optional_canonical_decimal(
                    association[field],
                    RATIO_DECIMAL_PLACES,
                )
                for field in (
                    "baseline_cycle_time_slope_hours_per_period",
                    "review_cycle_time_slope_hours_per_period",
                    "slope_change_hours_per_period",
                    "projected_review_cycle_time_hours",
                    "review_deviation_from_projection_hours",
                )
            )
            or not _optional_canonical_decimal(
                association["projection_tolerance_hours"],
                RATIO_DECIMAL_PLACES,
                0.0,
            )
            or not isinstance(
                association["review_beyond_baseline_trend"],
                bool,
            )
            or not _optional_canonical_decimal(
                association[
                    "review_cycle_time_slope_tolerance_hours_per_period"
                ],
                RATIO_DECIMAL_PLACES,
                0.0,
            )
            or not isinstance(
                association["review_cycle_time_trend_rising"],
                bool,
            )
            or not isinstance(
                association["pre_existing_favourable_cycle_time_trend"],
                bool,
            )
            or not _nonempty_text(association["interpretation"])
        ):
            return False
        correlation = association["exploratory_review_window_correlation"]
        paired_observations = association["review_window_paired_observations"]
        if correlation is not None and (
            paired_observations < 3
            or correlation != round(correlation, 4)
        ):
            return False
        threshold_met = (
            abs(correlation)
            >= measurement["thresholds"]["minimum_absolute_correlation"]
            if correlation is not None
            else False
        )
        if association["exploratory_threshold_met"] != threshold_met:
            return False
        baseline_slope = association[
            "baseline_cycle_time_slope_hours_per_period"
        ]
        review_slope = association[
            "review_cycle_time_slope_hours_per_period"
        ]
        slope_change = association["slope_change_hours_per_period"]
        expected_slope_change = (
            round(review_slope - baseline_slope, 4)
            if baseline_slope is not None and review_slope is not None
            else None
        )
        if slope_change != expected_slope_change:
            return False
        slope_tolerance = association[
            "review_cycle_time_slope_tolerance_hours_per_period"
        ]
        if review_slope is None and slope_tolerance is not None:
            return False
        if association["review_cycle_time_trend_rising"] != (
            review_slope is not None
            and review_slope > (slope_tolerance or 0.0)
        ):
            return False
        projection_fields = (
            association["projected_review_cycle_time_hours"],
            association["review_deviation_from_projection_hours"],
            association["projection_tolerance_hours"],
        )
        if any(field is None for field in projection_fields) != all(
            field is None for field in projection_fields
        ):
            return False
        deviation = association["review_deviation_from_projection_hours"]
        tolerance = association["projection_tolerance_hours"]
        if association["review_beyond_baseline_trend"] != (
            deviation is not None
            and tolerance is not None
            and deviation < -tolerance
        ):
            return False
        if association["pre_existing_favourable_cycle_time_trend"] != (
            baseline_slope is not None and baseline_slope < 0
        ):
            return False
        expected_interpretation = (
            "Cycle time was already improving before the review window."
            if baseline_slope is not None and baseline_slope < 0
            else "No favourable baseline cycle time trend was observed."
        )
        if association["interpretation"] != expected_interpretation:
            return False

        baseline_usage = value["baseline"]["usage"]
        review_usage = value["review"]["usage"]
        baseline_cycle = value["baseline"]["cycle_time"]
        review_cycle = value["review"]["cycle_time"]
        expected_changes = {
            "active_user_rate_percent": _percentage_change(
                baseline_usage["active_user_rate"],
                review_usage["active_user_rate"],
            ),
            "active_user_rate_percentage_points": round(
                (
                    review_usage["active_user_rate"]
                    - baseline_usage["active_user_rate"]
                )
                * 100.0,
                2,
            ),
            "cycle_time_percent": _percentage_change(
                baseline_cycle["median_cohort_period_cycle_time_hours"],
                review_cycle["median_cohort_period_cycle_time_hours"],
            ),
        }
        if changes != expected_changes:
            return False

    expected_baseline_observations = (
        len(measurement["baseline_periods"]) * len(cohort_ids)
    )
    expected_review_observations = (
        len(measurement["review_periods"]) * len(cohort_ids)
    )
    if (
        coverage["baseline"]["expected_observations"]
        != expected_baseline_observations
        or coverage["review"]["expected_observations"]
        != expected_review_observations
    ):
        return False
    for window in ("baseline", "review"):
        usage = value[window]["usage"]
        usage_observations = coverage[window]["usage_observations"]
        if usage is not None and (
            usage_observations == 0
            or usage["cohort_exposures"]
            < usage_observations * MIN_COHORT_SIZE
        ):
            return False
        cycle_time = value[window]["cycle_time"]
        cycle_observations = coverage[window]["cycle_time_observations"]
        if cycle_time is None:
            if cycle_observations != 0:
                return False
        elif (
            cycle_time["cohort_period_observations"]
            != cycle_observations
        ):
            return False
    if (
        not suppressed
        and association["review_window_paired_observations"]
        != coverage["review"]["paired_observations"]
    ):
        return False

    threshold = measurement["thresholds"]
    coverage_passed = (
        coverage["baseline"]["paired_ratio"]
        >= threshold["minimum_period_coverage_ratio"]
        and coverage["review"]["paired_ratio"]
        >= threshold["minimum_period_coverage_ratio"]
    )
    baseline_cycle = value["baseline"]["cycle_time"]
    review_cycle = value["review"]["cycle_time"]
    items_passed = (
        baseline_cycle is not None
        and review_cycle is not None
        and baseline_cycle["completed_items"]
        >= threshold["minimum_completed_items_per_window"]
        and review_cycle["completed_items"]
        >= threshold["minimum_completed_items_per_window"]
    )
    thresholds_passed = coverage_passed and items_passed
    if (
        (confidence["grade"] == "Insufficient") != (not thresholds_passed)
        or suppressed != (confidence["grade"] == "Insufficient")
    ):
        return False
    if not suppressed:
        expected_confidence = _confidence_grade(
            value,
            {
                "thresholds": measurement["thresholds"],
                "known_confounders": measurement["known_confounders"],
                "quality_guardrail": measurement["quality_guardrail"],
            },
        )
        return confidence == expected_confidence

    return confidence == _insufficient_confidence(
        coverage_passed,
        items_passed,
    )


def _valid_narrative(value: Any, analysis: dict[str, Any]) -> bool:
    if not _exact_object(value, {"mode", "status", "text", "model_error"}):
        return False
    if (
        not _nonempty_text(value["text"])
        or MARKDOWN_CONTROL_PATTERN.search(value["text"])
        or _find_causal_assertion(value["text"])
    ):
        return False
    state = (value["mode"], value["status"])
    if state == ("deterministic", "model_not_requested"):
        return (
            value["model_error"] is None
            and value["text"] == _deterministic_narrative(analysis)
        )
    if state == ("deterministic", "model_rejected_or_unavailable"):
        return (
            value["model_error"] in NARRATOR_ERROR_CODES
            and value["text"] == _deterministic_narrative(analysis)
        )
    if state == ("optional_model", "model_output_accepted"):
        if value["model_error"] is not None:
            return False
        remaining = value["text"]
        approved = _approved_narrative_sentences(analysis)
        used: set[str] = set()
        for _ in range(5):
            selected = next(
                (
                    identifier
                    for identifier, sentence in approved.items()
                    if identifier not in used
                    and (
                        remaining == sentence
                        or remaining.startswith(sentence + " ")
                    )
                ),
                None,
            )
            if selected is None:
                return False
            used.add(selected)
            sentence = approved[selected]
            if remaining == sentence:
                return True
            remaining = remaining[len(sentence) + 1 :]
        return False
    return False


def _governed_evidence_text_valid(evidence: dict[str, Any]) -> bool:
    initiative = evidence["initiative"]
    measurement = evidence["measurement_plan"]
    financial = evidence["financial_context"]
    analysis = evidence["analysis"]
    values: list[str] = [
        initiative["id"],
        initiative["name"],
        initiative["workflow"],
        initiative["decision_question"],
        measurement["measure"]["label"],
        measurement["quality_guardrail"]["notes"],
        financial["status"],
        financial["aud"]["basis"],
        financial["usd"]["basis"],
        evidence["claims"]["permitted_statement"],
        evidence["claims"]["claim_ceiling"],
        evidence["narrative"]["text"],
        evidence["review"]["business_owner_role"],
        evidence["review"]["finance_reviewer_role"],
        *evidence["limitations"],
        *analysis["confidence"]["reasons"],
        analysis["confidence"]["claim_ceiling"],
        analysis["confidence"]["recommended_action"],
    ]
    if financial["exchange_rate"] is not None:
        values.append(financial["exchange_rate"]["source"])
    if analysis["association"]["interpretation"] is not None:
        values.append(analysis["association"]["interpretation"])
    values.extend(
        intervention["description"]
        for intervention in measurement["interventions"]
    )
    values.extend(
        confounder["status"]
        for confounder in measurement["known_confounders"]
    )
    sensitive_values = values + [
        confounder["description"]
        for confounder in measurement["known_confounders"]
    ]
    if any(
        EMAIL_PATTERN.search(re.sub(r"[_-]+", " ", text))
        or DIRECT_IDENTIFIER_PATTERN.search(re.sub(r"[_-]+", " ", text))
        or PROMPT_CONTENT_PATTERN.search(re.sub(r"[_-]+", " ", text))
        or PROMPT_INJECTION_PATTERN.search(re.sub(r"[_-]+", " ", text))
        or _contains_payment_card(text)
        for text in sensitive_values
    ):
        return False
    return not any(
        _find_causal_assertion(text)
        for text in values
    )


def _valid_attestation_record(record: Any, pack_digest: Any) -> bool:
    fields = {
        "reviewer_role",
        "reviewer_reference",
        "decision",
        "review_date",
        "reason_code",
        "evidence_digest",
    }
    return (
        _exact_object(record, fields)
        and record["reviewer_role"]
        in {"business_owner", "finance_reviewer", "privacy_reviewer"}
        and _safe_identifier(
            record["reviewer_reference"],
            REVIEWER_REFERENCE_PATTERN,
        )
        and record["decision"] in {"accept", "reject", "revise"}
        and _valid_iso_date_text(record["review_date"])
        and record["reason_code"] in REVIEW_REASON_CODES
        and record["evidence_digest"] == pack_digest
    )


def _valid_quality_roots(rows: Any) -> bool:
    if not isinstance(rows, list) or not rows:
        return False
    if any(not isinstance(row, dict) for row in rows):
        return False
    if len({(row.get("period"), row.get("cohort_id")) for row in rows}) != len(rows):
        return False
    return not any(
        not _exact_object(
            row,
            {"period", "cohort_id", "cohort_size", "assessed_items", "exception_items"},
        )
        or not _valid_iso_period_text(row["period"])
        or not _safe_identifier(row["cohort_id"], REVIEWER_REFERENCE_PATTERN)
        or not _json_integer(row["cohort_size"], MIN_COHORT_SIZE)
        or not _json_integer(row["assessed_items"], 1)
        or not _json_integer(row["exception_items"], 0)
        or row["exception_items"] > row["assessed_items"]
        for row in rows
    )


def _valid_observation_roots(value: Any) -> bool:
    if isinstance(value, dict) and "quality" in value:
        if not _valid_quality_roots(value["quality"]):
            return False
        value = {key: child for key, child in value.items() if key != "quality"}
    if not _exact_object(value, {"usage", "cycle_time"}):
        return False
    usage = value["usage"]
    cycle = value["cycle_time"]
    if not isinstance(usage, list) or not usage or not isinstance(cycle, list) or not cycle:
        return False
    if any(not isinstance(row, dict) for row in usage + cycle):
        return False
    if len({(row.get("period"), row.get("cohort_id")) for row in usage}) != len(
        usage
    ) or len({(row.get("period"), row.get("cohort_id")) for row in cycle}) != len(
        cycle
    ):
        return False
    if any(
        not _exact_object(
            row, {"period", "cohort_id", "cohort_size", "active_users", "usage_events"}
        )
        or not _valid_iso_period_text(row["period"])
        or not _safe_identifier(row["cohort_id"], REVIEWER_REFERENCE_PATTERN)
        or not _json_integer(row["cohort_size"], MIN_COHORT_SIZE)
        or not _json_integer(row["active_users"], 0)
        or not _json_integer(row["usage_events"], 0)
        or row["active_users"] > row["cohort_size"]
        or (row["active_users"] == 0) != (row["usage_events"] == 0)
        or (row["active_users"] > 0 and row["usage_events"] < row["active_users"])
        for row in usage
    ):
        return False
    return not any(
        not _exact_object(
            row,
            {
                "period",
                "cohort_id",
                "cohort_size",
                "median_cycle_time_hours",
                "completed_items",
            },
        )
        or not _valid_iso_period_text(row["period"])
        or not _safe_identifier(row["cohort_id"], REVIEWER_REFERENCE_PATTERN)
        or not _json_integer(row["cohort_size"], MIN_COHORT_SIZE)
        or not _finite_number(row["median_cycle_time_hours"], 0.0)
        or row["median_cycle_time_hours"] <= 0
        or not _json_integer(row["completed_items"], 1)
        for row in cycle
    )


def _valid_context(value: Any, structured: dict[str, Any]) -> bool:
    if not _exact_object(
        value,
        {
            "source",
            "verification_status",
            "authoritative",
            "influence",
            "records",
        },
    ):
        return False
    if (
        value["source"] != CUSTOMER_CONTEXT_SOURCE
        or value["verification_status"] != CUSTOMER_CONTEXT_STATUS
        or value["authoritative"] is not False
        or value["influence"] != "excluded_from_calculations_grades_and_claims"
        or not isinstance(value["records"], list)
    ):
        return False
    required = {
        "initiative.name",
        "initiative.workflow",
        "initiative.decision_question",
        "measure.label",
        "owner.business_role",
        "owner.finance_role",
        "quality.notes",
        "financial.status",
        *(
            f"intervention.{index}.description"
            for index in range(len(structured["interventions"]))
        ),
        *(
            f"confounder.{index}.description"
            for index in range(len(structured["known_confounders"]))
        ),
    }
    identifiers: list[str] = []
    for record in value["records"]:
        if (
            not _exact_object(
                record,
                {
                    "id",
                    "value",
                    "source",
                    "verification_status",
                    "authoritative",
                },
            )
            or not _nonempty_text(record["id"], 100)
            or not _nonempty_text(record["value"], 500)
            or record["source"] != CUSTOMER_CONTEXT_SOURCE
            or record["verification_status"] != CUSTOMER_CONTEXT_STATUS
            or record["authoritative"] is not False
        ):
            return False
        try:
            _reject_sensitive_text(record["value"], f"context.{record['id']}")
        except PrivacyViolation:
            return False
        identifiers.append(record["id"])
    identifier_set = set(identifiers)
    if len(identifier_set) != len(identifiers) or not required <= identifier_set:
        return False
    optional = {
        "financial.aud.basis",
        "financial.usd.basis",
        "financial.exchange_rate.source",
    }
    return identifier_set <= required | optional


def _decoded_measurement(
    structured: dict[str, Any], context: dict[str, str]
) -> dict[str, Any]:
    return {
        "baseline_periods": structured["baseline_periods"],
        "review_periods": structured["review_periods"],
        "measure": {
            **structured["measure"],
            "label": context["measure.label"],
        },
        "thresholds": structured["thresholds"],
        "interventions": [
            {
                "period": item["period"],
                "description": context[f"intervention.{index}.description"],
            }
            for index, item in enumerate(structured["interventions"])
        ],
        "known_confounders": [
            {
                **item,
                "description": context[f"confounder.{index}.description"],
            }
            for index, item in enumerate(structured["known_confounders"])
        ],
        "quality_guardrail": {
            "available": structured["quality_guardrail_available"],
            "notes": context["quality.notes"],
            "measure": structured["quality_guardrail_measure"],
            "maximum_exception_rate_increase": structured[
                "quality_guardrail_maximum_exception_rate_increase"
            ],
        },
        "cohort_roles": structured["cohort_roles"],
    }


def _valid_authoritative_record(
    value: Any, analysis: dict[str, Any], eligible: set[str] | None = None
) -> bool:
    if not _exact_object(
        value, {"template_id", "text", "source", "registry_version"}
    ):
        return False
    identifier = value["template_id"]
    if (
        identifier not in STATIC_TEMPLATES
        or (eligible is not None and identifier not in eligible)
        or value["source"] != SYSTEM_TEMPLATE_SOURCE
        or value["registry_version"] != TEMPLATE_REGISTRY_VERSION
    ):
        return False
    try:
        return value["text"] == _render_template(identifier, analysis)
    except (DataValidationError, KeyError, TypeError, ValueError):
        return False
