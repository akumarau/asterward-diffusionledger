"""Periods responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Iterable, Sequence
from .contracts import (
    DataValidationError,
    ISO_DATE_PATTERN,
    PERIOD_PATTERN,
)


def _validate_date(value: str, field: str) -> str:
    if not isinstance(value, str) or not ISO_DATE_PATTERN.fullmatch(value):
        raise DataValidationError(
            f"baseline plan has invalid date '{field}'."
        )
    try:
        date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise DataValidationError(
            f"baseline plan has invalid date '{field}'."
        ) from exc
    return value


def _period_key(
    value: str,
    location: str = "baseline plan period",
) -> tuple[int, int]:
    match = PERIOD_PATTERN.fullmatch(value)
    if not match:
        raise DataValidationError(
            f"{location} '{value}' must use ISO week format."
        )
    year = int(match.group("year"))
    week = int(match.group("week"))
    try:
        date.fromisocalendar(year, week, 1)
    except ValueError as exc:
        raise DataValidationError(
            f"{location} '{value}' is not a valid ISO week."
        ) from exc
    return year, week


def _validate_periods(
    baseline_periods: Sequence[str],
    review_periods: Sequence[str],
) -> None:
    combined = list(baseline_periods) + list(review_periods)
    if len(set(combined)) != len(combined):
        raise DataValidationError(
            "baseline and review periods must be unique."
        )
    baseline_keys = [_period_key(value) for value in baseline_periods]
    review_keys = [_period_key(value) for value in review_periods]
    if baseline_keys != sorted(baseline_keys):
        raise DataValidationError(
            "baseline periods must be strictly chronological."
        )
    if review_keys != sorted(review_keys):
        raise DataValidationError(
            "review periods must be strictly chronological."
        )
    if baseline_keys[-1] >= review_keys[0]:
        raise DataValidationError(
            "review periods must follow every baseline period."
        )
