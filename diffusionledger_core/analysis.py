"""Analysis responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
import math
import statistics
from typing import Any, Iterable, Sequence
from .contracts import (
    ACTION_ID_TO_TEXT,
    ACTION_TEXT_TO_ID,
    ASSOCIATION_ID_TO_TEXT,
    ASSOCIATION_TEXT_TO_ID,
    CEILING_ID_TO_TEXT,
    CEILING_TEXT_TO_ID,
    COMPARISON_SHARE_LIMIT,
    CONFIDENCE_ID_TO_TEXT,
    CONFIDENCE_TEXT_TO_ID,
    DataValidationError,
)


def _planned_rows(
    rows: Sequence[dict[str, Any]],
    periods: set[str],
) -> list[dict[str, Any]]:
    return [row for row in rows if row["period"] in periods]


def _row_keys(rows: Iterable[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(row["period"], row["cohort_id"]) for row in rows}


def _coverage(
    usage_rows: Sequence[dict[str, Any]],
    cycle_rows: Sequence[dict[str, Any]],
    periods: Sequence[str],
    cohort_ids: Sequence[str],
) -> dict[str, Any]:
    expected = {
        (period, cohort_id)
        for period in periods
        for cohort_id in cohort_ids
    }
    usage_keys = _row_keys(usage_rows)
    cycle_keys = _row_keys(cycle_rows)
    paired = usage_keys & cycle_keys
    expected_count = len(expected)
    if expected_count == 0:
        return {
            "expected_observations": 0,
            "usage_observations": 0,
            "cycle_time_observations": 0,
            "paired_observations": 0,
            "paired_ratio": 0.0,
        }
    return {
        "expected_observations": expected_count,
        "usage_observations": len(usage_keys & expected),
        "cycle_time_observations": len(cycle_keys & expected),
        "paired_observations": len(paired & expected),
        "paired_ratio": round(len(paired & expected) / expected_count, 4),
    }


def _usage_metrics(rows: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    cohort_total = sum(row["cohort_size"] for row in rows)
    active_total = sum(row["active_users"] for row in rows)
    event_total = sum(row["usage_events"] for row in rows)
    active_rate = active_total / cohort_total if cohort_total else 0.0
    events_per_active = event_total / active_total if active_total else 0.0
    return {
        "active_user_rate": round(active_rate, 4),
        "active_users": active_total,
        "cohort_exposures": cohort_total,
        "usage_events": event_total,
        "events_per_active_user": round(events_per_active, 4),
    }


def _cycle_metrics(rows: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    medians = [row["median_cycle_time_hours"] for row in rows]
    return {
        "median_cohort_period_cycle_time_hours": round(
            statistics.median(medians),
            4,
        ),
        "completed_items": sum(row["completed_items"] for row in rows),
        "cohort_period_observations": len(rows),
    }


def _period_cycle_medians(
    rows: Sequence[dict[str, Any]],
    periods: Sequence[str],
) -> list[float]:
    values: list[float] = []
    for period in periods:
        period_values = [
            row["median_cycle_time_hours"]
            for row in rows
            if row["period"] == period
        ]
        if period_values:
            values.append(float(statistics.median(period_values)))
    return values


def _own_baseline_relative(
    baseline_rows: Sequence[dict[str, Any]],
    review_rows: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Restate cycle time relative to each cohort's own baseline, in hours.

    The trend statistics fit a line through one value per period. A period
    median of raw cohort values mixes the cohorts' different starting levels
    into that line as noise, which hides real change when cohorts are few.
    Each observation is therefore divided by its own cohort's mean baseline
    cycle time and multiplied by the pooled baseline median, so every cohort
    is centred on the same level and the result stays in hours.

    The period value is still the median across cohorts, so one unusual
    cohort week cannot move it. A cohort with no baseline observation has no
    level of its own and is left out of the trend statistics.
    """
    if not baseline_rows:
        return [], []
    cohort_values: dict[str, list[float]] = {}
    for row in baseline_rows:
        cohort_values.setdefault(row["cohort_id"], []).append(
            row["median_cycle_time_hours"]
        )
    cohort_levels = {
        cohort_id: statistics.fmean(values)
        for cohort_id, values in cohort_values.items()
    }
    pooled_level = float(
        statistics.median(
            row["median_cycle_time_hours"] for row in baseline_rows
        )
    )

    def restate(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "period": row["period"],
                "median_cycle_time_hours": row["median_cycle_time_hours"]
                / cohort_levels[row["cohort_id"]]
                * pooled_level,
            }
            for row in rows
            if cohort_levels.get(row["cohort_id"], 0.0) > 0.0
        ]

    return restate(baseline_rows), restate(review_rows)


def _linear_slope(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    x_values = list(range(len(values)))
    x_mean = statistics.fmean(x_values)
    y_mean = statistics.fmean(values)
    numerator = sum(
        (x_value - x_mean) * (y_value - y_mean)
        for x_value, y_value in zip(x_values, values)
    )
    denominator = sum((x_value - x_mean) ** 2 for x_value in x_values)
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


# One sided 97.5% Student t quantiles for 1 to 30 residual degrees of freedom.
# Small baselines carry wide uncertainty, so the tolerance widens with them.
_T_QUANTILE_975 = (
    12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
    2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
    2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042,
)


def _trend_tolerance_multiplier(degrees_of_freedom: int) -> float:
    index = min(degrees_of_freedom, len(_T_QUANTILE_975)) - 1
    return _T_QUANTILE_975[index]


def _indexed_period_medians(
    rows: Sequence[dict[str, Any]],
    periods: Sequence[str],
    offset: int = 0,
) -> list[tuple[int, float]]:
    """Period medians keyed by planned position, so gaps keep their place."""
    points: list[tuple[int, float]] = []
    for position, period in enumerate(periods):
        period_values = [
            row["median_cycle_time_hours"]
            for row in rows
            if row["period"] == period
        ]
        if period_values:
            points.append(
                (offset + position, float(statistics.median(period_values)))
            )
    return points


def _baseline_trend_projection(
    baseline_points: Sequence[tuple[int, float]],
    review_points: Sequence[tuple[int, float]],
) -> dict[str, Any]:
    """Compare review medians with the baseline trend carried forward.

    The baseline period medians are fitted with ordinary least squares and
    projected onto the observed review positions. The tolerance is the one
    sided 97.5% Student t quantile times the standard error of the mean
    projected value, estimated from baseline scatter. At least three baseline
    periods are required.
    """
    empty = {
        "projected_review_cycle_time_hours": None,
        "review_deviation_from_projection_hours": None,
        "projection_tolerance_hours": None,
        "review_beyond_baseline_trend": False,
    }
    count = len(baseline_points)
    if count < 3 or not review_points:
        return empty
    x_mean = statistics.fmean(point[0] for point in baseline_points)
    y_mean = statistics.fmean(point[1] for point in baseline_points)
    spread = sum((point[0] - x_mean) ** 2 for point in baseline_points)
    if spread == 0:
        return empty
    slope = (
        sum(
            (point[0] - x_mean) * (point[1] - y_mean)
            for point in baseline_points
        )
        / spread
    )
    intercept = y_mean - slope * x_mean
    residual_squares = sum(
        (point[1] - (intercept + slope * point[0])) ** 2
        for point in baseline_points
    )
    residual_deviation = math.sqrt(residual_squares / (count - 2))
    review_x_mean = statistics.fmean(point[0] for point in review_points)
    projected = intercept + slope * review_x_mean
    observed = statistics.fmean(point[1] for point in review_points)
    standard_error = residual_deviation * math.sqrt(
        1.0 / len(review_points)
        + 1.0 / count
        + (review_x_mean - x_mean) ** 2 / spread
    )
    deviation = round(observed - projected, 4)
    tolerance = round(
        _trend_tolerance_multiplier(count - 2) * standard_error, 4
    )
    return {
        "projected_review_cycle_time_hours": round(projected, 4),
        "review_deviation_from_projection_hours": deviation,
        "projection_tolerance_hours": tolerance,
        "review_beyond_baseline_trend": deviation < -tolerance,
    }


def _review_slope_tolerance(values: Sequence[float]) -> float | None:
    """Noise tolerance for the review slope, in hours per period.

    The tolerance is the one sided 97.5% Student t quantile times the
    standard error of the ordinary least squares slope fitted to the review
    period medians. It uses the same sequential positions as
    ``_linear_slope``. At least three review periods are required.
    """
    count = len(values)
    if count < 3:
        return None
    x_values = list(range(count))
    x_mean = statistics.fmean(x_values)
    y_mean = statistics.fmean(values)
    spread = sum((x_value - x_mean) ** 2 for x_value in x_values)
    slope = (
        sum(
            (x_value - x_mean) * (y_value - y_mean)
            for x_value, y_value in zip(x_values, values)
        )
        / spread
    )
    intercept = y_mean - slope * x_mean
    residual_squares = sum(
        (y_value - (intercept + slope * x_value)) ** 2
        for x_value, y_value in zip(x_values, values)
    )
    standard_error = math.sqrt(residual_squares / (count - 2) / spread)
    return round(_trend_tolerance_multiplier(count - 2) * standard_error, 4)


def _review_trend_rising(
    review_slope: float | None,
    slope_tolerance: float | None,
) -> bool:
    """True when the review slope rises by more than its noise tolerance.

    With fewer than three review periods no tolerance exists, so any
    positive slope counts as rising.
    """
    if review_slope is None:
        return False
    return review_slope > (slope_tolerance or 0.0)


def _percentage_change(
    baseline: float | None,
    review: float | None,
) -> float | None:
    if baseline is None or review is None or baseline == 0:
        return None
    return round(((review - baseline) / baseline) * 100.0, 2)


def _pearson_correlation(
    pairs: Sequence[tuple[float, float]],
) -> float | None:
    if len(pairs) < 3:
        return None
    x_values = [pair[0] for pair in pairs]
    y_values = [pair[1] for pair in pairs]
    x_mean = statistics.fmean(x_values)
    y_mean = statistics.fmean(y_values)
    numerator = sum(
        (x_value - x_mean) * (y_value - y_mean)
        for x_value, y_value in pairs
    )
    x_spread = math.sqrt(
        sum((x_value - x_mean) ** 2 for x_value in x_values)
    )
    y_spread = math.sqrt(
        sum((y_value - y_mean) ** 2 for y_value in y_values)
    )
    denominator = x_spread * y_spread
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _paired_observations(
    usage_rows: Sequence[dict[str, Any]],
    cycle_rows: Sequence[dict[str, Any]],
    periods: set[str],
) -> list[tuple[float, float]]:
    usage_by_key = {
        (row["period"], row["cohort_id"]): row
        for row in usage_rows
        if row["period"] in periods
    }
    cycle_by_key = {
        (row["period"], row["cohort_id"]): row
        for row in cycle_rows
        if row["period"] in periods
    }
    pairs: list[tuple[float, float]] = []
    for key in sorted(set(usage_by_key) & set(cycle_by_key)):
        usage = usage_by_key[key]
        cycle = cycle_by_key[key]
        active_rate = usage["active_users"] / usage["cohort_size"]
        pairs.append((active_rate, cycle["median_cycle_time_hours"]))
    return pairs


def _directional_consistency(
    review_rows: Sequence[dict[str, Any]],
    baseline_rows: Sequence[dict[str, Any]],
) -> float | None:
    """Share of review observations below their own cohort's baseline median.

    Each cohort is compared with the median of its own baseline observations,
    so cohorts that start from different levels do not distort the result. A
    review observation whose cohort has no baseline observation cannot be
    shown to be favourable and counts as not favourable.
    """
    if not baseline_rows or not review_rows:
        return None
    baseline_values: dict[str, list[float]] = {}
    for row in baseline_rows:
        baseline_values.setdefault(row["cohort_id"], []).append(
            row["median_cycle_time_hours"]
        )
    cohort_baselines = {
        cohort_id: statistics.median(values)
        for cohort_id, values in baseline_values.items()
    }
    favourable = sum(
        row["cohort_id"] in cohort_baselines
        and row["median_cycle_time_hours"] < cohort_baselines[row["cohort_id"]]
        for row in review_rows
    )
    return round(favourable / len(review_rows), 4)


def _quality_block(
    quality_rows: Sequence[dict[str, Any]] | None,
    plan: dict[str, Any],
    cohort_ids: Sequence[str],
) -> dict[str, Any] | None:
    """Summarise the aggregate quality input for the analysed cohorts.

    The exception rate is pooled: exception items over assessed items in each
    window. Quality held when the rate rose by no more than the declared
    tolerance. It is a guardrail on the outcome, never a benefit.
    """
    guardrail = plan["quality_guardrail"]
    measure = guardrail.get("measure")
    if not quality_rows:
        if measure is not None:
            raise DataValidationError(
                "the plan declares a measured quality guardrail but no "
                "quality aggregates were supplied."
            )
        return None
    if measure is None:
        raise DataValidationError(
            "quality aggregates were supplied but the plan declares no "
            "quality measure."
        )
    planned_periods = set(plan["baseline_periods"] + plan["review_periods"])
    for row in quality_rows:
        if row["period"] not in planned_periods:
            raise DataValidationError(
                "quality aggregates contain a period outside the plan."
            )
        if row["cohort_id"] not in cohort_ids:
            raise DataValidationError(
                "quality aggregates are accepted only for the cohorts under "
                "review, not for comparison or undeclared cohorts."
            )
    thresholds = plan["thresholds"]
    block: dict[str, Any] = {}
    rates: dict[str, float | None] = {}
    sufficient = True
    for window in ("baseline", "review"):
        periods = plan[f"{window}_periods"]
        rows = [row for row in quality_rows if row["period"] in periods]
        assessed = sum(row["assessed_items"] for row in rows)
        exceptions = sum(row["exception_items"] for row in rows)
        expected = len(periods) * len(cohort_ids)
        if (
            expected == 0
            or len(rows) / expected
            < thresholds["minimum_period_coverage_ratio"]
            or assessed < thresholds["minimum_completed_items_per_window"]
        ):
            sufficient = False
        rates[window] = round(exceptions / assessed, 4) if assessed else None
        block[f"{window}_observations"] = len(rows)
        block[f"{window}_assessed_items"] = assessed
        block[f"{window}_exception_items"] = exceptions
        block[f"{window}_exception_rate"] = rates[window]
    comparable = rates["baseline"] is not None and rates["review"] is not None
    block["exception_rate_change_percentage_points"] = (
        round((rates["review"] - rates["baseline"]) * 100.0, 2)
        if comparable
        else None
    )
    block["sufficient"] = sufficient and comparable
    block["within_tolerance"] = (
        round(rates["review"] - rates["baseline"], 4)
        <= guardrail["maximum_exception_rate_increase"]
        if block["sufficient"]
        else None
    )
    return block


def _exceeds_twice_comparison(adopter_change: float, comparison_change: float) -> bool:
    """True when adopters improved and the comparison moved under half as far."""
    return (
        adopter_change < 0
        and comparison_change > adopter_change * COMPARISON_SHARE_LIMIT
    )


def _comparison_block(
    usage_rows: Sequence[dict[str, Any]],
    cycle_rows: Sequence[dict[str, Any]],
    plan: dict[str, Any],
    comparison_ids: Sequence[str],
    adopter_cycle_change: float | None,
) -> dict[str, Any]:
    """Describe the comparison cohorts beside the adopter result.

    This is a side by side description over the same periods. It is not a
    control group estimate and supports no causal statement.
    """
    baseline_periods = set(plan["baseline_periods"])
    review_periods = set(plan["review_periods"])
    baseline = _cycle_metrics(_planned_rows(cycle_rows, baseline_periods))
    review = _cycle_metrics(_planned_rows(cycle_rows, review_periods))
    review_usage = _usage_metrics(_planned_rows(usage_rows, review_periods))
    minimum_items = plan["thresholds"]["minimum_completed_items_per_window"]
    change = _percentage_change(
        baseline["median_cohort_period_cycle_time_hours"] if baseline else None,
        review["median_cohort_period_cycle_time_hours"] if review else None,
    )
    sufficient = (
        baseline is not None
        and review is not None
        and change is not None
        and baseline["completed_items"] >= minimum_items
        and review["completed_items"] >= minimum_items
    )
    difference = (
        round(adopter_cycle_change - change, 2)
        if sufficient and adopter_cycle_change is not None
        else None
    )
    return {
        "cohort_ids": list(comparison_ids),
        "usage_observations": len(
            _planned_rows(usage_rows, baseline_periods | review_periods)
        ),
        "cycle_time_observations": len(
            _planned_rows(cycle_rows, baseline_periods | review_periods)
        ),
        "baseline_completed_items": baseline["completed_items"] if baseline else 0,
        "review_completed_items": review["completed_items"] if review else 0,
        "baseline_median_cycle_time_hours": (
            baseline["median_cohort_period_cycle_time_hours"] if baseline else None
        ),
        "review_median_cycle_time_hours": (
            review["median_cohort_period_cycle_time_hours"] if review else None
        ),
        "cycle_time_percent": change,
        "review_active_user_rate": (
            review_usage["active_user_rate"] if review_usage else None
        ),
        "difference_in_change_percentage_points": difference,
        "sufficient": sufficient,
        "adopter_improvement_exceeds_twice_comparison": (
            _exceeds_twice_comparison(adopter_cycle_change, change)
            if difference is not None
            else None
        ),
    }


def _insufficient_confidence(
    coverage_passed: bool,
    items_passed: bool,
) -> dict[str, Any]:
    reasons: list[str] = []
    if not coverage_passed:
        reasons.append(
            "Planned paired data coverage missed configured thresholds."
        )
    if not items_passed:
        reasons.append(
            "Completed item counts missed configured window thresholds."
        )
    return {
        "grade": "Insufficient",
        "reasons": reasons,
        "claim_ceiling": "No comparative conclusion is permitted.",
        "recommended_action": (
            "Pause the review until missing evidence meets declared thresholds."
        ),
    }


def _confidence_grade(
    analysis: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    thresholds = plan["thresholds"]
    baseline = analysis["baseline"]
    review = analysis["review"]
    coverage = analysis["coverage"]
    association = analysis["association"]
    reasons: list[str] = []

    coverage_passed = (
        coverage["baseline"]["paired_ratio"]
        >= thresholds["minimum_period_coverage_ratio"]
        and coverage["review"]["paired_ratio"]
        >= thresholds["minimum_period_coverage_ratio"]
    )
    items_passed = (
        baseline["cycle_time"] is not None
        and review["cycle_time"] is not None
        and baseline["cycle_time"]["completed_items"]
        >= thresholds["minimum_completed_items_per_window"]
        and review["cycle_time"]["completed_items"]
        >= thresholds["minimum_completed_items_per_window"]
    )

    if not coverage_passed or not items_passed:
        return _insufficient_confidence(coverage_passed, items_passed)

    reasons.append(
        "Planned data coverage and item thresholds passed successfully."
    )
    cycle_change = analysis["changes"]["cycle_time_percent"]
    favourable_change = cycle_change is not None and cycle_change < 0
    if favourable_change:
        reasons.append(
            "Review cycle time moved favourably across configured periods."
        )
    else:
        reasons.append(
            "Review cycle time did not move favourably overall."
        )

    consistency = association["directional_consistency"]
    stable = (
        consistency is not None
        and consistency >= thresholds["minimum_directional_consistency"]
    )
    if stable:
        reasons.append(
            "Review cycle time moved consistently across observed cohort periods."
        )
    else:
        reasons.append(
            "Review cycle time consistency missed its configured threshold."
        )

    unresolved_major = any(
        str(item.get("severity", "")).lower() == "major"
        and str(item.get("status", "")).lower() not in {"addressed", "closed"}
        for item in plan["known_confounders"]
        if isinstance(item, dict)
    )
    unresolved_moderate = any(
        str(item.get("severity", "")).lower() == "moderate"
        and str(item.get("status", "")).lower() not in {"addressed", "closed"}
        for item in plan["known_confounders"]
        if isinstance(item, dict)
    )
    pre_existing_trend = bool(
        association["pre_existing_favourable_cycle_time_trend"]
    )
    review_slope = association["review_cycle_time_slope_hours_per_period"]
    # A flat review slope is not a fault when review results sit below the
    # projected baseline trend and are not climbing back by more than noise.
    sustained_level_shift = (
        association["review_beyond_baseline_trend"] is True
        and association["review_cycle_time_trend_rising"] is not True
    )
    review_trend_unfavourable = review_slope is None or (
        review_slope >= 0 and not sustained_level_shift
    )
    trend_failed_to_accelerate = (
        pre_existing_trend
        and association["review_beyond_baseline_trend"] is not True
    )
    quality_available = bool(plan["quality_guardrail"].get("available"))

    if (
        not favourable_change
        or unresolved_major
        or review_trend_unfavourable
        or trend_failed_to_accelerate
    ):
        grade = "Low"
        if unresolved_major:
            reasons.append(
                "An unresolved major confounder prevents stronger confidence."
            )
        if review_trend_unfavourable:
            reasons.append(
                "Review cycle time trend was flat or unfavourable."
            )
        if trend_failed_to_accelerate:
            reasons.append(
                "Review improvement did not exceed the favourable baseline trend."
            )
    elif not stable:
        grade = "Low"
    else:
        grade = "Moderate"

    if pre_existing_trend:
        reasons.append(
            "Baseline cycle time was already improving before review."
        )
    if unresolved_moderate:
        reasons.append(
            "A documented moderate confounder still requires reviewer judgement."
        )
    quality = analysis.get("quality")
    quality_held = False
    if quality is not None:
        if not quality["sufficient"]:
            reasons.append(
                "Quality evidence missed coverage or item thresholds."
            )
        elif quality["within_tolerance"]:
            quality_held = True
            reasons.append(
                "Quality evidence stayed within the declared tolerance."
            )
        else:
            # A faster cycle bought with more rework is not a favourable result.
            grade = "Low"
            reasons.append(
                "Quality evidence worsened beyond the declared tolerance."
            )
    elif quality_available:
        reasons.append(
            "Declared quality evidence remains unvalidated by this prototype."
        )
    else:
        reasons.append(
            "No quality guardrail was supplied, capping confidence at moderate."
        )

    comparison = analysis.get("comparison")
    comparison_supports = True
    if comparison is not None:
        comparison_supports = comparison["adopter_improvement_exceeds_twice_comparison"] is True
        if comparison["adopter_improvement_exceeds_twice_comparison"] is None:
            reasons.append(
                "Comparison cohort evidence missed item thresholds."
            )
        elif comparison_supports:
            reasons.append(
                "Adopter cohorts improved more than twice as much as comparison cohorts."
            )
        else:
            reasons.append(
                "Adopter cohorts did not improve more than twice as much as comparison cohorts."
            )

    # High needs measured quality that held and no open review point. A
    # declared comparison can withhold High. It never raises a grade and
    # never lowers one.
    if (
        grade == "Moderate"
        and quality_held
        and not unresolved_moderate
        and comparison_supports
    ):
        grade = "High"

    if grade == "Low":
        recommended_action = (
            "Do not expand; investigate workflow conditions and confounders first."
        )
    elif grade == "High":
        recommended_action = (
            "Proceed to an expansion review with finance attestation."
        )
    elif quality_held:
        recommended_action = (
            "Continue the trial and resolve the open review points before expansion."
        )
    elif quality_available:
        recommended_action = (
            "Continue the trial, but validate quality evidence before expansion."
        )
    else:
        recommended_action = (
            "Continue the trial, but require aggregate quality evidence before expansion."
        )

    return {
        "grade": grade,
        "reasons": reasons,
        "claim_ceiling": "Descriptive association only, without causal attribution.",
        "recommended_action": recommended_action,
    }


def analyse_evidence(
    usage_rows: Sequence[dict[str, Any]],
    cycle_rows: Sequence[dict[str, Any]],
    plan: dict[str, Any],
    quality_rows: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    planned_periods = set(plan["baseline_periods"] + plan["review_periods"])
    roles = plan.get("cohort_roles")
    comparison_ids: list[str] = []
    comparison_usage: list[dict[str, Any]] = []
    comparison_cycle: list[dict[str, Any]] = []
    if roles is not None:
        # The headline analysis covers the declared adopter cohorts only.
        # Comparison cohorts are described beside it, never pooled into it.
        adopters = set(roles["adopter"])
        comparison_ids = sorted(roles["comparison"])
        undeclared = sorted(
            {
                row["cohort_id"]
                for row in _planned_rows(usage_rows, planned_periods)
                + _planned_rows(cycle_rows, planned_periods)
            }
            - adopters
            - set(comparison_ids)
        )
        if undeclared:
            raise DataValidationError(
                f"cohort {undeclared[0]} is not declared as an adopter or "
                "comparison cohort."
            )
        comparison_usage = [
            row for row in usage_rows if row["cohort_id"] in comparison_ids
        ]
        comparison_cycle = [
            row for row in cycle_rows if row["cohort_id"] in comparison_ids
        ]
        usage_rows = [row for row in usage_rows if row["cohort_id"] in adopters]
        cycle_rows = [row for row in cycle_rows if row["cohort_id"] in adopters]
    planned_usage = _planned_rows(usage_rows, planned_periods)
    planned_cycle = _planned_rows(cycle_rows, planned_periods)
    cohort_ids = sorted(
        {
            row["cohort_id"]
            for row in planned_usage + planned_cycle
        }
    )
    if not cohort_ids:
        raise DataValidationError(
            "no cohorts match the configured baseline and review periods."
        )
    sizes = {
        (row["period"], row["cohort_id"]): row["cohort_size"]
        for row in planned_usage + planned_cycle
    }
    for row in quality_rows or ():
        key = (row["period"], row["cohort_id"])
        if key in sizes and sizes[key] != row["cohort_size"]:
            raise DataValidationError(
                f"cohort size mismatch exists for {key[0]}/{key[1]}."
            )

    for key in _row_keys(planned_usage) & _row_keys(planned_cycle):
        usage = next(
            row for row in planned_usage
            if (row["period"], row["cohort_id"]) == key
        )
        cycle = next(
            row for row in planned_cycle
            if (row["period"], row["cohort_id"]) == key
        )
        if usage["cohort_size"] != cycle["cohort_size"]:
            raise DataValidationError(
                f"cohort size mismatch exists for {key[0]}/{key[1]}."
            )

    baseline_periods = set(plan["baseline_periods"])
    review_periods = set(plan["review_periods"])
    baseline_usage = _planned_rows(usage_rows, baseline_periods)
    review_usage = _planned_rows(usage_rows, review_periods)
    baseline_cycle = _planned_rows(cycle_rows, baseline_periods)
    review_cycle = _planned_rows(cycle_rows, review_periods)

    baseline_usage_metrics = _usage_metrics(baseline_usage)
    review_usage_metrics = _usage_metrics(review_usage)
    baseline_cycle_metrics = _cycle_metrics(baseline_cycle)
    review_cycle_metrics = _cycle_metrics(review_cycle)

    usage_change = _percentage_change(
        baseline_usage_metrics["active_user_rate"]
        if baseline_usage_metrics
        else None,
        review_usage_metrics["active_user_rate"]
        if review_usage_metrics
        else None,
    )
    cycle_change = _percentage_change(
        baseline_cycle_metrics["median_cohort_period_cycle_time_hours"]
        if baseline_cycle_metrics
        else None,
        review_cycle_metrics["median_cohort_period_cycle_time_hours"]
        if review_cycle_metrics
        else None,
    )

    pairs = _paired_observations(
        usage_rows,
        cycle_rows,
        review_periods,
    )
    correlation = _pearson_correlation(pairs)
    consistency = _directional_consistency(review_cycle, baseline_cycle)
    trend_baseline, trend_review = _own_baseline_relative(
        baseline_cycle,
        review_cycle,
    )
    baseline_cycle_values = _period_cycle_medians(
        trend_baseline,
        plan["baseline_periods"],
    )
    review_cycle_values = _period_cycle_medians(
        trend_review,
        plan["review_periods"],
    )
    baseline_slope = _linear_slope(baseline_cycle_values)
    review_slope = _linear_slope(review_cycle_values)
    review_slope_tolerance = _review_slope_tolerance(review_cycle_values)
    slope_change = (
        round(review_slope - baseline_slope, 4)
        if baseline_slope is not None and review_slope is not None
        else None
    )

    projection = _baseline_trend_projection(
        _indexed_period_medians(trend_baseline, plan["baseline_periods"]),
        _indexed_period_medians(
            trend_review,
            plan["review_periods"],
            len(plan["baseline_periods"]),
        ),
    )

    analysis = {
        "cohort_ids": cohort_ids,
        "baseline": {
            "usage": baseline_usage_metrics,
            "cycle_time": baseline_cycle_metrics,
        },
        "review": {
            "usage": review_usage_metrics,
            "cycle_time": review_cycle_metrics,
        },
        "changes": {
            "active_user_rate_percent": usage_change,
            "active_user_rate_percentage_points": (
                round(
                    (
                        review_usage_metrics["active_user_rate"]
                        - baseline_usage_metrics["active_user_rate"]
                    )
                    * 100.0,
                    2,
                )
                if baseline_usage_metrics and review_usage_metrics
                else None
            ),
            "cycle_time_percent": cycle_change,
        },
        "coverage": {
            "baseline": _coverage(
                baseline_usage,
                baseline_cycle,
                plan["baseline_periods"],
                cohort_ids,
            ),
            "review": _coverage(
                review_usage,
                review_cycle,
                plan["review_periods"],
                cohort_ids,
            ),
        },
        "association": {
            "review_window_paired_observations": len(pairs),
            "exploratory_review_window_correlation": correlation,
            "correlation_used_for_confidence": False,
            "exploratory_threshold_met": (
                abs(correlation) >= plan["thresholds"]["minimum_absolute_correlation"]
                if correlation is not None
                else False
            ),
            "directional_consistency": consistency,
            "baseline_cycle_time_slope_hours_per_period": baseline_slope,
            "review_cycle_time_slope_hours_per_period": review_slope,
            "slope_change_hours_per_period": slope_change,
            "review_cycle_time_slope_tolerance_hours_per_period": (
                review_slope_tolerance
            ),
            "review_cycle_time_trend_rising": _review_trend_rising(
                review_slope,
                review_slope_tolerance,
            ),
            **projection,
            "pre_existing_favourable_cycle_time_trend": (
                baseline_slope is not None and baseline_slope < 0
            ),
            "interpretation": (
                "Cycle time was already improving before the review window."
                if baseline_slope is not None and baseline_slope < 0
                else "No favourable baseline cycle time trend was observed."
            ),
        },
    }
    analysis["quality"] = _quality_block(quality_rows, plan, cohort_ids)
    analysis["comparison"] = (
        _comparison_block(
            comparison_usage,
            comparison_cycle,
            plan,
            comparison_ids,
            cycle_change,
        )
        if roles is not None
        else None
    )
    analysis["confidence"] = _confidence_grade(analysis, plan)
    return analysis


def _format_percent(value: float | None) -> str:
    if value is None:
        return "unavailable"
    return f"{value:.1f}%"


def _change_verb(change: float | None) -> str:
    if change is None:
        return "could not be compared"
    if change > 0:
        return "increased"
    if change < 0:
        return "decreased"
    return "remained unchanged"


def _permitted_statement(analysis: dict[str, Any]) -> str:
    if analysis["confidence"]["grade"] == "Insufficient":
        return "No comparative outcome statement is permitted."
    usage_verb = _change_verb(
        analysis["changes"]["active_user_rate_percent"]
    )
    cycle_verb = _change_verb(
        analysis["changes"]["cycle_time_percent"]
    )
    return (
        f"Aggregate usage {usage_verb} while median cohort period "
        f"cycle time {cycle_verb}."
    )


def _reportable_analysis(analysis: dict[str, Any]) -> dict[str, Any]:
    reportable = copy.deepcopy(analysis)
    reportable["comparative_metrics_suppressed"] = False
    if analysis["confidence"]["grade"] != "Insufficient":
        return reportable

    reportable["baseline"]["usage"] = None
    reportable["review"]["usage"] = None
    for window in ("baseline", "review"):
        cycle_time = reportable[window]["cycle_time"]
        if cycle_time is not None:
            cycle_time["median_cohort_period_cycle_time_hours"] = None
    reportable["changes"] = {
        key: None for key in reportable["changes"]
    }
    reportable["association"] = {
        key: (
            False
            if key == "correlation_used_for_confidence"
            else None
        )
        for key in reportable["association"]
    }
    if reportable.get("quality") is not None:
        for field in (
            "baseline_exception_rate",
            "review_exception_rate",
            "exception_rate_change_percentage_points",
            "within_tolerance",
        ):
            reportable["quality"][field] = None
    if reportable.get("comparison") is not None:
        for field in (
            "baseline_median_cycle_time_hours",
            "review_median_cycle_time_hours",
            "cycle_time_percent",
            "review_active_user_rate",
            "difference_in_change_percentage_points",
            "adopter_improvement_exceeds_twice_comparison",
        ):
            reportable["comparison"][field] = None
    reportable["comparative_metrics_suppressed"] = True
    return reportable


def _coded_analysis(analysis: dict[str, Any]) -> dict[str, Any]:
    coded = copy.deepcopy(analysis)
    association = coded["association"]
    interpretation = association.pop("interpretation")
    if interpretation is not None:
        association["interpretation_code"] = ASSOCIATION_TEXT_TO_ID[interpretation]
    else:
        association["interpretation_code"] = None
    confidence = coded["confidence"]
    confidence["reason_codes"] = [
        CONFIDENCE_TEXT_TO_ID[value] for value in confidence.pop("reasons")
    ]
    confidence["claim_ceiling_id"] = CEILING_TEXT_TO_ID[
        confidence.pop("claim_ceiling")
    ]
    confidence["recommended_action_id"] = ACTION_TEXT_TO_ID[
        confidence.pop("recommended_action")
    ]
    return coded


def _decoded_analysis(analysis: dict[str, Any]) -> dict[str, Any] | None:
    try:
        decoded = copy.deepcopy(analysis)
        association = decoded["association"]
        code = association.pop("interpretation_code")
        association["interpretation"] = (
            ASSOCIATION_ID_TO_TEXT[code] if code is not None else None
        )
        confidence = decoded["confidence"]
        confidence["reasons"] = [
            CONFIDENCE_ID_TO_TEXT[value]
            for value in confidence.pop("reason_codes")
        ]
        confidence["claim_ceiling"] = CEILING_ID_TO_TEXT[
            confidence.pop("claim_ceiling_id")
        ]
        confidence["recommended_action"] = ACTION_ID_TO_TEXT[
            confidence.pop("recommended_action_id")
        ]
        return decoded
    except (KeyError, TypeError):
        return None
