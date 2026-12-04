"""Validation responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable, Sequence
from .contracts import (
    DIRECT_IDENTIFIER_PATTERN,
    DataValidationError,
    EMAIL_PATTERN,
    ISO_DATE_PATTERN,
)
from .periods import (
    _period_key,
)
from .privacy import (
    _contains_unicode_surrogate,
    _prohibited_name,
)


def _exact_object(value: Any, fields: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == fields


def _nonempty_text(value: Any, maximum: int = 1200) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and not _contains_unicode_surrogate(value)
    )


def _json_integer(value: Any, minimum: int | None = None) -> bool:
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return minimum is None or value >= minimum


def _finite_number(
    value: Any,
    minimum: float | None = None,
    maximum: float | None = None,
) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    number = float(value)
    if not math.isfinite(number):
        return False
    if minimum is not None and number < minimum:
        return False
    if maximum is not None and number > maximum:
        return False
    return True


def _canonical_decimal(
    value: Any,
    decimal_places: int,
    minimum: float | None = None,
    maximum: float | None = None,
) -> bool:
    return (
        isinstance(value, float)
        and _finite_number(value, minimum, maximum)
        and value == round(value, decimal_places)
    )


def _optional_canonical_decimal(
    value: Any,
    decimal_places: int,
    minimum: float | None = None,
    maximum: float | None = None,
) -> bool:
    return value is None or _canonical_decimal(
        value,
        decimal_places,
        minimum,
        maximum,
    )


def _valid_iso_date_text(value: Any) -> bool:
    if not isinstance(value, str) or not ISO_DATE_PATTERN.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _valid_iso_period_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        _period_key(value)
    except DataValidationError:
        return False
    return True


def _safe_identifier(value: Any, pattern: re.Pattern[str]) -> bool:
    return (
        isinstance(value, str)
        and pattern.fullmatch(value) is not None
        and not _prohibited_name(value)
        and DIRECT_IDENTIFIER_PATTERN.search(value) is None
        and EMAIL_PATTERN.search(value) is None
    )
