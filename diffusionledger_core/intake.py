"""Vendor export adapters for the ledger usage input.

Each adapter turns one vendor usage export into the existing five column usage
aggregate. An adapter never infers a population: the cohort size is declared in
the intake map or counted from licensed rows, and never derived from activity.

Producer identifiers describe the shape of an export, not who makes it. Report
field names live only in this module. Dashboard metric column names are never
assumed: the intake map declares them. The shared handoff protocol knows
producers by the identifiers the installed fixture catalog registers.
See docs/INTAKE_ADAPTERS.md for the export formats these follow.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, timedelta
from typing import Any, Callable, Mapping, Sequence

from .contracts import (
    DIRECT_IDENTIFIER_PATTERN,
    MAX_AGGREGATE_INPUT_BYTES,
    MIN_COHORT_SIZE,
    DataValidationError,
    PrivacyViolation,
)
from .handoff_protocol import HandoffError, decode

INTAKE_MAP_SCHEMA = "intake_map.v1"
INTAKE_REPORT_SCHEMA = "intake_report.v1"
ADAPTER_VERSION = "1.0.0"
MAX_INTAKE_MAP_BYTES = 1024 * 1024
USAGE_HEADER = ("period", "cohort_id", "cohort_size", "active_users", "usage_events")

USAGE_METRICS_REPORT = "usage-metrics-report"
USAGE_DASHBOARD_EXPORT = "usage-dashboard-export"

REPORT_EVENT_FIELDS = (
    "user_initiated_interaction_count",
    "code_generation_activity_count",
    "code_acceptance_activity_count",
)
REPORT_PERSON_FIELDS = ("user_id", "user_login", "login", "assignee", "seats")
REPORT_SCOPES = {"organization": "organization_id", "enterprise": "enterprise_id"}

DASHBOARD_DEFAULT_COLUMNS = {"person": "PersonId", "date": "MetricDate"}
DASHBOARD_DECLARED_COLUMNS = ("actions", "enabled_days")
DASHBOARD_IDENTIFYING_COLUMNS = {
    "userprincipalname", "upn", "email", "emailaddress", "mail", "displayname",
    "name", "fullname", "login", "username", "employeeid", "staffid",
}
_COHORT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
_COUNT = re.compile(r"(?:0|[1-9]\d{0,17})")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _map_object(value: Any, allowed: set[str], required: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DataValidationError(f"{label} must be a JSON object.")
    unknown = sorted(set(value) - allowed)
    missing = sorted(required - set(value))
    if unknown or missing:
        raise DataValidationError(
            f"{label} has unsupported fields ({', '.join(unknown) or 'none'}) "
            f"or missing fields ({', '.join(missing) or 'none'})."
        )
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise DataValidationError(f"{label} must be short non-empty text.")
    return value.strip()


def _cohort_id(value: Any) -> str:
    if not isinstance(value, str) or _COHORT_ID.fullmatch(value) is None:
        raise DataValidationError("intake map cohort identifiers must use letters, digits, underscore or hyphen.")
    if DIRECT_IDENTIFIER_PATTERN.search(value):
        raise PrivacyViolation("intake map cohort identifier looks like a person identifier.")
    return value


def _decode(data: bytes, label: str) -> Any:
    try:
        return decode(data, MAX_AGGREGATE_INPUT_BYTES)
    except HandoffError as exc:
        raise DataValidationError(f"{label} is not valid JSON.") from exc


def parse_intake_map(snapshot: bytes) -> dict[str, Any]:
    """Validate the customer's declaration of which export groups become which cohorts."""
    if len(snapshot) > MAX_INTAKE_MAP_BYTES:
        raise DataValidationError("intake map exceeds the accepted size limit.")
    document = _decode(snapshot, "intake map")
    if not isinstance(document, dict) or document.get("schema_version") != INTAKE_MAP_SCHEMA:
        raise DataValidationError(f"intake map must declare schema_version {INTAKE_MAP_SCHEMA}.")
    producer = document.get("producer")
    if producer not in ADAPTERS:
        raise DataValidationError("intake map names a producer this package has no adapter for.")
    cohorts = document.get("cohorts")
    if not isinstance(cohorts, list) or not 1 <= len(cohorts) <= 1024:
        raise DataValidationError("intake map must declare between 1 and 1024 cohorts.")
    if producer == USAGE_METRICS_REPORT:
        _map_object(document, {"schema_version", "producer", "event_field", "cohorts"},
                    {"schema_version", "producer", "cohorts"}, "intake map")
        event_field = document.get("event_field", REPORT_EVENT_FIELDS[0])
        if event_field not in REPORT_EVENT_FIELDS:
            raise DataValidationError("intake map event_field is not an approved activity count.")
        parsed: dict[str, Any] = {"producer": producer, "event_field": event_field, "cohorts": {}}
        for index, item in enumerate(cohorts, start=1):
            record = _map_object(item, {"scope", "entity_id", "cohort_id", "cohort_size"},
                                 {"scope", "entity_id", "cohort_id", "cohort_size"}, f"intake map cohort {index}")
            if record["scope"] not in REPORT_SCOPES:
                raise DataValidationError(f"intake map cohort {index} scope must be organization or enterprise.")
            size = record["cohort_size"]
            if type(size) is not int:
                raise DataValidationError(f"intake map cohort {index} cohort_size must be a whole number.")
            if size < MIN_COHORT_SIZE:
                raise PrivacyViolation(
                    f"intake map cohort {index} has cohort size {size}; the minimum is {MIN_COHORT_SIZE}."
                )
            key = (record["scope"], _text(record["entity_id"], f"intake map cohort {index} entity_id"))
            if key in parsed["cohorts"]:
                raise DataValidationError("intake map declares the same export entity twice.")
            parsed["cohorts"][key] = {"cohort_id": _cohort_id(record["cohort_id"]), "cohort_size": size}
    else:
        _map_object(document, {"schema_version", "producer", "group_column", "columns", "cohorts"},
                    {"schema_version", "producer", "group_column", "columns", "cohorts"}, "intake map")
        columns = dict(DASHBOARD_DEFAULT_COLUMNS)
        declared = _map_object(
            document["columns"], set(DASHBOARD_DEFAULT_COLUMNS) | set(DASHBOARD_DECLARED_COLUMNS),
            set(DASHBOARD_DECLARED_COLUMNS), "intake map columns",
        )
        for role, name in declared.items():
            columns[role] = _text(name, f"intake map column {role}")
        columns["group"] = _text(document["group_column"], "intake map group_column")
        if len(set(columns.values())) != len(columns):
            raise DataValidationError("intake map column names must be distinct.")
        parsed = {"producer": producer, "columns": columns, "cohorts": {}}
        for index, item in enumerate(cohorts, start=1):
            record = _map_object(item, {"group", "cohort_id"}, {"group", "cohort_id"}, f"intake map cohort {index}")
            group = _text(record["group"], f"intake map cohort {index} group")
            if group in parsed["cohorts"]:
                raise DataValidationError("intake map declares the same export group twice.")
            parsed["cohorts"][group] = {"cohort_id": _cohort_id(record["cohort_id"])}
    identifiers = [cohort["cohort_id"] for cohort in parsed["cohorts"].values()]
    if len(set(identifiers)) != len(identifiers):
        raise DataValidationError("intake map assigns one cohort identifier to more than one group.")
    return parsed


def _iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def _period_sort(period: str) -> tuple[int, int]:
    return int(period[:4]), int(period[6:])


def _check_row(period: str, cohort_id: str, size: int, active: int, events: int) -> None:
    if size < MIN_COHORT_SIZE:
        raise PrivacyViolation(
            f"{cohort_id} in {period} has cohort size {size}; the minimum is {MIN_COHORT_SIZE}."
        )
    if active > size:
        raise DataValidationError(
            f"{cohort_id} in {period} reports {active} active users for a cohort of {size}. "
            "Check the declared cohort size against the export scope."
        )
    if (active == 0) != (events == 0) or events < active:
        raise DataValidationError(
            f"{cohort_id} in {period} reports {active} active users and {events} usage events, "
            "which the usage contract treats as inconsistent. The adapter does not adjust either count."
        )


def _usage_csv(rows: Sequence[tuple[str, str, int, int, int]]) -> bytes:
    ordered = sorted(rows, key=lambda row: (_period_sort(row[0]), row[1]))
    lines = [",".join(USAGE_HEADER)] + [",".join(str(value) for value in row) for row in ordered]
    return ("\n".join(lines) + "\n").encode("utf-8")


# Usage metrics report: organisation or enterprise aggregate reports.


def _report_records(data: bytes, label: str) -> list[dict[str, Any]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise DataValidationError(f"{label} is not UTF-8 text.") from exc
    stripped = text.strip()
    if not stripped:
        raise DataValidationError(f"{label} is empty.")
    documents: list[Any]
    try:
        documents = [decode(stripped.encode("utf-8"), MAX_AGGREGATE_INPUT_BYTES)]
    except HandoffError:
        documents = [
            _decode(line.encode("utf-8"), f"{label} line {number}")
            for number, line in enumerate(stripped.splitlines(), start=1) if line.strip()
        ]
    records: list[dict[str, Any]] = []
    pending = list(documents)
    while pending:
        item = pending.pop(0)
        if isinstance(item, list):
            pending = list(item) + pending
            continue
        if not isinstance(item, dict):
            raise DataValidationError(f"{label} must contain JSON objects.")
        if any(field in item for field in REPORT_PERSON_FIELDS):
            raise PrivacyViolation(
                f"{label} is a per-user export. Only organisation or enterprise aggregate reports are accepted."
            )
        if "day_totals" in item:
            totals = item["day_totals"]
            if not isinstance(totals, list):
                raise DataValidationError(f"{label} has an invalid day_totals list.")
            for child in totals:
                if not isinstance(child, dict):
                    raise DataValidationError(f"{label} must contain JSON objects.")
                merged = dict(child)
                for field in REPORT_SCOPES.values():
                    if field in item:
                        merged.setdefault(field, item[field])
                pending.insert(0, merged)
            continue
        if "daily_active_users" not in item or "day" not in item:
            raise DataValidationError(f"{label} is not an aggregate usage metrics report.")
        records.append(item)
    return records


def _report_count(record: Mapping[str, Any], field: str, label: str) -> int:
    value = record.get(field)
    if type(value) is not int or value < 0:
        raise DataValidationError(f"{label} has no valid whole number for {field}.")
    return value


def _convert_metrics_report(exports: Sequence[bytes], intake_map: Mapping[str, Any]) -> tuple[list[tuple], dict[str, Any]]:
    event_field = intake_map["event_field"]
    days: dict[tuple[str, str], dict[date, tuple[int, int]]] = {}
    for number, data in enumerate(exports, start=1):
        label = f"export {number}"
        for record in _report_records(data, label):
            scope = "organization" if "organization_id" in record else "enterprise"
            entity = record.get(REPORT_SCOPES[scope])
            if isinstance(entity, int) and not isinstance(entity, bool):
                entity = str(entity)
            key = (scope, entity)
            if not isinstance(entity, str) or key not in intake_map["cohorts"]:
                raise DataValidationError(
                    f"{label} contains an {scope} the intake map does not declare. "
                    "Declare every export entity so no population is assumed."
                )
            try:
                day = date.fromisoformat(record["day"])
            except (TypeError, ValueError) as exc:
                raise DataValidationError(f"{label} has an invalid day.") from exc
            value = (
                _report_count(record, "weekly_active_users", label),
                _report_count(record, event_field, label),
            )
            existing = days.setdefault(key, {}).setdefault(day, value)
            if existing != value:
                raise DataValidationError(f"{label} repeats {day.isoformat()} with different values.")
    rows: list[tuple] = []
    omitted: list[dict[str, Any]] = []
    for key, by_day in days.items():
        cohort = intake_map["cohorts"][key]
        weeks: dict[str, list[date]] = {}
        for day in by_day:
            weeks.setdefault(_iso_week(day), []).append(day)
        for period, present in weeks.items():
            if len(present) != 7:
                omitted.append({"cohort_id": cohort["cohort_id"], "period": period, "days_present": len(present)})
                continue
            sunday = max(present)
            active = by_day[sunday][0]
            events = sum(by_day[day][1] for day in present)
            _check_row(period, cohort["cohort_id"], cohort["cohort_size"], active, events)
            rows.append((period, cohort["cohort_id"], cohort["cohort_size"], active, events))
    notes = {
        "definitions": {
            "cohort_size": "Declared in the intake map. The export carries no seat or licence count.",
            "active_users": "weekly_active_users on the Sunday record, the distinct count over the seven days of that ISO week.",
            "usage_events": f"Sum of {event_field} over the seven daily records of the ISO week.",
        },
        "omitted_incomplete_weeks": sorted(omitted, key=lambda item: (item["cohort_id"], _period_sort(item["period"]))),
    }
    return rows, notes


# Usage dashboard export: de-identified person rows, aggregated in memory and discarded.


def _normalised(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _week_start(value: str, label: str) -> date:
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
        else:
            match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
            if match is None:
                raise ValueError("unsupported date")
            day = date(int(match.group(3)), int(match.group(1)), int(match.group(2)))
    except ValueError as exc:
        raise DataValidationError(f"{label} has an unreadable date. Use YYYY-MM-DD or M/D/YYYY.") from exc
    if day.isoweekday() != 7:
        raise DataValidationError(
            f"{label} is not dated on a Sunday. Only the weekly export is supported, "
            "where each row is dated on the Sunday that starts its week."
        )
    return day


def _dashboard_count(value: str, column: str, label: str) -> int:
    if _COUNT.fullmatch(value.strip()) is None:
        raise DataValidationError(f"{label} has no valid whole number in '{column}'.")
    return int(value.strip())


def _convert_dashboard(exports: Sequence[bytes], intake_map: Mapping[str, Any]) -> tuple[list[tuple], dict[str, Any]]:
    columns = intake_map["columns"]
    seen: set[tuple[str, date]] = set()
    cells: dict[tuple[str, str], dict[str, int]] = {}
    unmapped_groups: set[str] = set()
    unlicensed_rows = 0
    for number, data in enumerate(exports, start=1):
        label = f"export {number}"
        try:
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
            header = reader.fieldnames
            if not header:
                raise DataValidationError(f"{label} has no header row.")
            declared = set(columns.values())
            identifying = sorted(
                name for name in header
                if _normalised(name) in DASHBOARD_IDENTIFYING_COLUMNS
                or (name not in declared and _normalised(name).endswith("id"))
            )
            if identifying:
                raise PrivacyViolation(
                    f"{label} is an identifiable export ({', '.join(identifying)}). "
                    "Only the de-identified export is accepted."
                )
            missing = sorted(name for name in columns.values() if name not in header)
            if missing:
                raise DataValidationError(f"{label} is missing columns: {', '.join(missing)}.")
            for line, row in enumerate(reader, start=2):
                where = f"{label} row {line}"
                person = (row.get(columns["person"]) or "").strip()
                if not person:
                    raise DataValidationError(f"{where} has no person key.")
                if _EMAIL.fullmatch(person) or " " in person:
                    raise PrivacyViolation(f"{label} carries identifiable person keys. Only the de-identified export is accepted.")
                week = _week_start(row.get(columns["date"]) or "", where)
                if (person, week) in seen:
                    raise DataValidationError(f"{where} repeats a person and week.")
                seen.add((person, week))
                actions = _dashboard_count(row.get(columns["actions"]) or "", columns["actions"], where)
                enabled = _dashboard_count(row.get(columns["enabled_days"]) or "", columns["enabled_days"], where)
                group = (row.get(columns["group"]) or "").strip()
                if group not in intake_map["cohorts"]:
                    unmapped_groups.add(group)
                    continue
                if enabled == 0:
                    unlicensed_rows += 1
                    continue
                period = _iso_week(week + timedelta(days=1))
                cell = cells.setdefault((period, group), {"size": 0, "active": 0, "events": 0})
                cell["size"] += 1
                cell["active"] += 1 if actions > 0 else 0
                cell["events"] += actions
        except (UnicodeError, csv.Error) as exc:
            raise DataValidationError(f"{label} is not a readable CSV export.") from exc
    rows: list[tuple] = []
    for (period, group), cell in cells.items():
        cohort_id = intake_map["cohorts"][group]["cohort_id"]
        _check_row(period, cohort_id, cell["size"], cell["active"], cell["events"])
        rows.append((period, cohort_id, cell["size"], cell["active"], cell["events"]))
    notes = {
        "definitions": {
            "cohort_size": f"Distinct people in the group with '{columns['enabled_days']}' above zero in that week.",
            "active_users": f"Those people with '{columns['actions']}' above zero in that week.",
            "usage_events": f"Sum of '{columns['actions']}' over those people in that week.",
        },
        "week_mapping": (
            "The export week runs Sunday to Saturday. Each week is reported under the ISO week "
            "of the following Monday, so six of its seven days fall in the named ISO week."
        ),
        "groups_not_mapped": len(unmapped_groups),
        "rows_without_enabled_days_excluded": unlicensed_rows,
        "person_rows_retained": 0,
    }
    return rows, notes


ADAPTERS: dict[str, Callable[[Sequence[bytes], Mapping[str, Any]], tuple[list[tuple], dict[str, Any]]]] = {
    USAGE_METRICS_REPORT: _convert_metrics_report,
    USAGE_DASHBOARD_EXPORT: _convert_dashboard,
}


def convert_usage_export(
    producer: str, exports: Sequence[bytes], intake_map_snapshot: bytes,
) -> tuple[bytes, dict[str, Any]]:
    """Return the usage aggregate bytes and a conversion report holding no person data."""
    if producer not in ADAPTERS:
        raise DataValidationError("no adapter is registered for this producer.")
    intake_map = parse_intake_map(intake_map_snapshot)
    if intake_map["producer"] != producer:
        raise DataValidationError("the intake map was written for a different producer.")
    if not exports:
        raise DataValidationError("at least one export file is required.")
    for data in exports:
        if not isinstance(data, bytes) or len(data) > MAX_AGGREGATE_INPUT_BYTES:
            raise DataValidationError("an export exceeds the accepted size limit.")
    rows, notes = ADAPTERS[producer](exports, intake_map)
    if not rows:
        raise DataValidationError("the export holds no complete week for any declared cohort.")
    usage = _usage_csv(rows)
    report = {
        "schema_version": INTAKE_REPORT_SCHEMA,
        "producer": {"id": producer, "version": ADAPTER_VERSION},
        "rows_written": len(rows),
        "periods": sorted({row[0] for row in rows}, key=_period_sort),
        "cohorts": sorted({row[1] for row in rows}),
        "export_sha256": [hashlib.sha256(data).hexdigest() for data in exports],
        "usage_sha256": hashlib.sha256(usage).hexdigest(),
        **notes,
    }
    return usage, report
