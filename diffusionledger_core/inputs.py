"""Inputs responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import csv
import io
import math
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    COHORT_ID_PATTERN,
    CYCLE_TIME_COLUMNS,
    DIRECT_IDENTIFIER_PATTERN,
    DataValidationError,
    MAX_AGGREGATE_INPUT_BYTES,
    MIN_COHORT_SIZE,
    PROMPT_INJECTION_PATTERN,
    PrivacyViolation,
    QUALITY_COLUMNS,
    USAGE_COLUMNS,
)
from .jsonio import (
    _read_input_snapshot,
)
from .periods import (
    _period_key,
)
from .privacy import (
    _prohibited_name,
)


def _require_exact_columns(
    actual_columns: Sequence[str] | None,
    expected_columns: Sequence[str],
    dataset_name: str,
) -> None:
    if not actual_columns:
        raise DataValidationError(f"{dataset_name} has no header row.")

    normalised = tuple(column.strip() for column in actual_columns)
    if len(set(normalised)) != len(normalised):
        raise DataValidationError(f"{dataset_name} has duplicate columns.")

    expected = set(expected_columns)
    actual = set(normalised)
    extras = sorted(actual - expected)
    prohibited = [column for column in extras if _prohibited_name(column)]
    if prohibited:
        raise PrivacyViolation(
            f"{dataset_name} contains prohibited columns: {', '.join(prohibited)}."
        )

    missing = sorted(expected - actual)
    if missing or extras:
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if extras:
            details.append(f"unsupported {', '.join(extras)}")
        raise DataValidationError(
            f"{dataset_name} column contract failed: {'; '.join(details)}."
        )


def _read_csv_snapshot(
    snapshot: bytes,
    expected_columns: Sequence[str],
    dataset_name: str,
) -> list[dict[str, str]]:
    try:
        text = snapshot.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DataValidationError(
            f"{dataset_name} is not valid UTF-8."
        ) from exc

    try:
        source = io.StringIO(text, newline="")
        reader = csv.DictReader(source, restkey="__unexpected__")
        _require_exact_columns(reader.fieldnames, expected_columns, dataset_name)
        rows = []
        for row_number, row in enumerate(reader, start=2):
            unexpected = row.pop("__unexpected__", None)
            if unexpected:
                raise DataValidationError(
                    f"{dataset_name} row {row_number} has unexpected extra columns."
                )
            rows.append(
                {
                    key.strip(): (value or "").strip()
                    for key, value in row.items()
                }
            )
    except csv.Error as exc:
        raise DataValidationError(f"{dataset_name} contains invalid CSV.") from exc

    if not rows:
        raise DataValidationError(f"{dataset_name} contains no data rows.")
    return rows


def _parse_int(
    row: dict[str, str],
    field: str,
    dataset_name: str,
    row_number: int,
) -> int:
    try:
        return int(row[field])
    except (KeyError, ValueError) as exc:
        raise DataValidationError(
            f"{dataset_name} row {row_number} has invalid integer '{field}'."
        ) from exc


def _parse_float(
    row: dict[str, str],
    field: str,
    dataset_name: str,
    row_number: int,
) -> float:
    try:
        value = float(row[field])
    except (KeyError, ValueError) as exc:
        raise DataValidationError(
            f"{dataset_name} row {row_number} has invalid number '{field}'."
        ) from exc
    if not math.isfinite(value):
        raise DataValidationError(
            f"{dataset_name} row {row_number} has nonfinite '{field}'."
        )
    return value


def _validate_common_row(
    row: dict[str, str],
    dataset_name: str,
    row_number: int,
) -> tuple[str, str, int]:
    period = row.get("period", "").strip()
    cohort_id = row.get("cohort_id", "").strip()
    if not period:
        raise DataValidationError(
            f"{dataset_name} row {row_number} has an empty period."
        )
    _period_key(period, f"{dataset_name} row {row_number} period")
    if not cohort_id:
        raise DataValidationError(
            f"{dataset_name} row {row_number} has an empty cohort identifier."
        )
    if (
        _prohibited_name(cohort_id)
        or DIRECT_IDENTIFIER_PATTERN.search(cohort_id)
        or PROMPT_INJECTION_PATTERN.search(cohort_id)
        or not COHORT_ID_PATTERN.fullmatch(cohort_id)
    ):
        raise PrivacyViolation(
            f"{dataset_name} row {row_number} has unsafe cohort identifier."
        )

    cohort_size = _parse_int(
        row,
        "cohort_size",
        dataset_name,
        row_number,
    )
    if cohort_size < MIN_COHORT_SIZE:
        raise PrivacyViolation(
            f"{dataset_name} row {row_number} has cohort size {cohort_size}; "
            f"minimum size is {MIN_COHORT_SIZE}."
        )
    return period, cohort_id, cohort_size


def _parse_usage_rows(snapshot: bytes) -> list[dict[str, Any]]:
    raw_rows = _read_csv_snapshot(
        snapshot,
        USAGE_COLUMNS,
        "usage aggregates",
    )
    parsed_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for row_number, row in enumerate(raw_rows, start=2):
        period, cohort_id, cohort_size = _validate_common_row(
            row,
            "usage aggregates",
            row_number,
        )
        key = (period, cohort_id)
        if key in seen_keys:
            raise DataValidationError(
                f"usage aggregates contain duplicate key {period}/{cohort_id}."
            )
        seen_keys.add(key)

        active_users = _parse_int(
            row,
            "active_users",
            "usage aggregates",
            row_number,
        )
        usage_events = _parse_int(
            row,
            "usage_events",
            "usage aggregates",
            row_number,
        )
        if active_users < 0 or active_users > cohort_size:
            raise DataValidationError(
                f"usage aggregates row {row_number} has invalid active users."
            )
        if usage_events < 0:
            raise DataValidationError(
                f"usage aggregates row {row_number} has negative usage events."
            )
        if usage_events < active_users or (
            active_users == 0 and usage_events != 0
        ):
            raise DataValidationError(
                f"usage aggregates row {row_number} has incoherent usage totals."
            )

        parsed_rows.append(
            {
                "period": period,
                "cohort_id": cohort_id,
                "cohort_size": cohort_size,
                "active_users": active_users,
                "usage_events": usage_events,
            }
        )
    return parsed_rows


def load_usage_rows(path: Path) -> list[dict[str, Any]]:
    snapshot = _read_input_snapshot(
        path,
        MAX_AGGREGATE_INPUT_BYTES,
        "usage aggregates",
    )
    return _parse_usage_rows(snapshot)


def _parse_cycle_time_rows(snapshot: bytes) -> list[dict[str, Any]]:
    raw_rows = _read_csv_snapshot(
        snapshot,
        CYCLE_TIME_COLUMNS,
        "cycle time aggregates",
    )
    parsed_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for row_number, row in enumerate(raw_rows, start=2):
        period, cohort_id, cohort_size = _validate_common_row(
            row,
            "cycle time aggregates",
            row_number,
        )
        key = (period, cohort_id)
        if key in seen_keys:
            raise DataValidationError(
                f"cycle time aggregates contain duplicate key {period}/{cohort_id}."
            )
        seen_keys.add(key)

        completed_items = _parse_int(
            row,
            "completed_items",
            "cycle time aggregates",
            row_number,
        )
        median_hours = _parse_float(
            row,
            "median_cycle_time_hours",
            "cycle time aggregates",
            row_number,
        )
        if completed_items <= 0:
            raise DataValidationError(
                f"cycle time aggregates row {row_number} has no completed items."
            )
        if median_hours <= 0:
            raise DataValidationError(
                f"cycle time aggregates row {row_number} has invalid cycle time."
            )

        parsed_rows.append(
            {
                "period": period,
                "cohort_id": cohort_id,
                "cohort_size": cohort_size,
                "completed_items": completed_items,
                "median_cycle_time_hours": median_hours,
            }
        )
    return parsed_rows


def load_cycle_time_rows(path: Path) -> list[dict[str, Any]]:
    snapshot = _read_input_snapshot(
        path,
        MAX_AGGREGATE_INPUT_BYTES,
        "cycle time aggregates",
    )
    return _parse_cycle_time_rows(snapshot)


def _parse_quality_rows(snapshot: bytes) -> list[dict[str, Any]]:
    """Parse the optional aggregate quality input: exceptions among assessed items."""
    raw_rows = _read_csv_snapshot(
        snapshot,
        QUALITY_COLUMNS,
        "quality aggregates",
    )
    parsed_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for row_number, row in enumerate(raw_rows, start=2):
        period, cohort_id, cohort_size = _validate_common_row(
            row,
            "quality aggregates",
            row_number,
        )
        key = (period, cohort_id)
        if key in seen_keys:
            raise DataValidationError(
                f"quality aggregates contain duplicate key {period}/{cohort_id}."
            )
        seen_keys.add(key)

        assessed_items = _parse_int(
            row,
            "assessed_items",
            "quality aggregates",
            row_number,
        )
        exception_items = _parse_int(
            row,
            "exception_items",
            "quality aggregates",
            row_number,
        )
        if assessed_items <= 0:
            raise DataValidationError(
                f"quality aggregates row {row_number} has no assessed items."
            )
        if exception_items < 0 or exception_items > assessed_items:
            raise DataValidationError(
                f"quality aggregates row {row_number} has more exceptions "
                "than assessed items, or a negative count."
            )

        parsed_rows.append(
            {
                "period": period,
                "cohort_id": cohort_id,
                "cohort_size": cohort_size,
                "assessed_items": assessed_items,
                "exception_items": exception_items,
            }
        )
    return parsed_rows


def load_quality_rows(path: Path) -> list[dict[str, Any]]:
    snapshot = _read_input_snapshot(
        path,
        MAX_AGGREGATE_INPUT_BYTES,
        "quality aggregates",
    )
    return _parse_quality_rows(snapshot)
