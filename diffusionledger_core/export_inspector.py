"""Structure-only inspection of a vendor usage export.

The inspector answers one question before a pilot: does a real export have
the shape the intake adapters expect? It reads the file and reports layout,
column or field names, value kinds and date formats.

It never returns a cell value, a JSON value, a date, a number taken from the
data or a person key. The only figures in a report are counts: bytes, rows,
columns, distinct values, text lengths and how many values are of each kind.
A name is printed only when it looks like a plain column or field name.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from datetime import date
from typing import Any, Iterable, Sequence

from .contracts import DataValidationError, MAX_AGGREGATE_INPUT_BYTES
from .intake import (
    DASHBOARD_DEFAULT_COLUMNS,
    DASHBOARD_IDENTIFYING_COLUMNS,
    _normalised,
    REPORT_EVENT_FIELDS,
    REPORT_PERSON_FIELDS,
    REPORT_SCOPES,
    USAGE_DASHBOARD_EXPORT,
    USAGE_METRICS_REPORT,
)

EXPORT_STRUCTURE_SCHEMA = "export_structure.v1"
INSPECTOR_VERSION = "1.0.0"
MAX_OBJECT_KEYS = 40
MAX_JSON_DEPTH = 32
MAX_NAME_CHARS = 64

EMPTY = "empty"
WHOLE = "whole number"
WHOLE_SEPARATED = "whole number with thousands separators"
DECIMAL = "decimal number"
DECIMAL_COMMA = "number with a decimal comma"
PERCENT = "percentage"
BOOLEAN = "true or false"
EMAIL = "email address"
GUID = "GUID"
TEXT = "text"
NULL = "null"
SLASH_DATE = "date N/N/YYYY"
ISO_DATE = "date YYYY-MM-DD"

_DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_GUID = re.compile(r"\{?[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}?")
_NAME = re.compile(r"[\w .\-/()%#&:+]+")
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_ISO_TIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})([T ])\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?"
)
_SLASH = re.compile(r"(\d{1,2})([/.\-])(\d{1,2})\2(\d{4})( \d{1,2}:\d{2}(:\d{2})?( ?[AaPp][Mm])?)?")
_PATTERNS = (
    (re.compile(r"-?\d+"), WHOLE),
    (re.compile(r"-?\d{1,3}(?:,\d{3})+"), WHOLE_SEPARATED),
    (re.compile(r"-?(?:\d+\.\d+|\.\d+)(?:[eE][+-]?\d+)?"), DECIMAL),
    (re.compile(r"-?\d+,\d+"), DECIMAL_COMMA),
    (re.compile(r"-?\d+(?:[.,]\d+)?\s?%"), PERCENT),
    (re.compile(r"(?i:true|false|yes|no)"), BOOLEAN),
    (re.compile(r"\d{4}/\d{2}/\d{2}"), "date YYYY/MM/DD"),
    (re.compile(r"\d{4}-W\d{2}"), "week YYYY-Www"),
    (re.compile(r"\d{4}-\d{2}"), "month YYYY-MM"),
    (re.compile(r"\d{1,2}[ -][A-Za-z]{3}[ -]\d{4}"), "date D Mon YYYY"),
    (re.compile(r"[A-Za-z]{3,9} \d{1,2}, \d{4}"), "date Month D, YYYY"),
)
_NUMBER_KINDS = {WHOLE, WHOLE_SEPARATED, DECIMAL, DECIMAL_COMMA, PERCENT}
_QUOTED_KINDS = _NUMBER_KINDS | {BOOLEAN}
IN_QUOTES = " in quotes"




def _calendar_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _classify(text: str) -> tuple[str, dict[str, date]]:
    """Return the kind of one stripped text value and any dates it can be read as."""
    if not text:
        return EMPTY, {}
    match = _ISO_DATE.fullmatch(text)
    if match:
        day = _calendar_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        return (ISO_DATE, {"iso": day}) if day else (TEXT, {})
    match = _ISO_TIME.fullmatch(text)
    if match:
        try:
            day = date.fromisoformat(match.group(1))
        except ValueError:
            return TEXT, {}
        label = f"date and time YYYY-MM-DD{match.group(2)}hh:mm"
        label += ":ss" if match.group(3) else ""
        label += ".fff" if match.group(4) else ""
        zone = match.group(5)
        label += "" if zone is None else ("Z" if zone == "Z" else "+hh:mm")
        return label, {"iso": day}
    match = _SLASH.fullmatch(text)
    if match:
        first, second, year = int(match.group(1)), int(match.group(3)), int(match.group(4))
        readings = {
            "month_first": _calendar_date(year, first, second),
            "day_first": _calendar_date(year, second, first),
        }
        readings = {name: day for name, day in readings.items() if day is not None}
        if not readings:
            return TEXT, {}
        shape = f"N{match.group(2)}N{match.group(2)}YYYY"
        return (f"date and time {shape} h:mm" if match.group(5) else f"date {shape}"), readings
    if _EMAIL.fullmatch(text):
        return EMAIL, {}
    if _GUID.fullmatch(text):
        return GUID, {}
    for pattern, kind in _PATTERNS:
        if pattern.fullmatch(text):
            return kind, {}
    return TEXT, {}


def _withheld_reason(name: Any) -> str | None:
    """Say why a name must not be printed, or None when it is a plain name."""
    if not isinstance(name, str) or not name.strip():
        return "blank"
    text = name.strip()
    if _EMAIL.search(text):
        return "looks like an email address"
    if _GUID.search(text):
        return "looks like a GUID"
    kind, _ = _classify(text)
    if kind != TEXT:
        return f"looks like data ({kind})"
    if re.search(r"\d{5,}", text):
        return "holds a long number"
    if len(text) > MAX_NAME_CHARS or _NAME.fullmatch(text) is None:
        return "is not a plain column or field name"
    return None


class _Stats:
    """Counts for one column or one JSON path. Values are held only to count them."""

    def __init__(self) -> None:
        self.kinds: Counter[str] = Counter()
        self.distinct: set[Any] = set()
        self.lengths: list[int] = []
        self.negative = 0
        self.with_spaces = 0
        self.first_above_12 = 0
        self.second_above_12 = 0
        self.dates: dict[str, set[date]] = {"iso": set(), "month_first": set(), "day_first": set()}
        self.slash_values = 0

    def add_text(self, value: str, json_string: bool = False) -> None:
        text = value.strip()
        kind, readings = _classify(text)
        # A JSON string that reads as a number is not a JSON number.
        self.kinds[kind + IN_QUOTES if json_string and kind in _QUOTED_KINDS else kind] += 1
        if kind == EMPTY:
            return
        self.distinct.add(text)
        if kind in _NUMBER_KINDS and text.startswith("-"):
            self.negative += 1
        if kind in (TEXT, EMAIL, GUID):
            self.lengths = [min(self.lengths[:1] + [len(text)]), max(self.lengths[1:] + [len(text)])]
            self.with_spaces += 1 if " " in text else 0
        if "iso" in readings:
            self.dates["iso"].add(readings["iso"])
        elif readings:
            self.slash_values += 1
            match = _SLASH.fullmatch(text)
            self.first_above_12 += 1 if int(match.group(1)) > 12 else 0
            self.second_above_12 += 1 if int(match.group(3)) > 12 else 0
            for name, day in readings.items():
                self.dates[name].add(day)

    def add_json(self, value: Any) -> None:
        if isinstance(value, str):
            self.add_text(value, json_string=True)
        elif value is None:
            self.kinds[NULL] += 1
        elif isinstance(value, bool):
            self.kinds[BOOLEAN] += 1
            self.distinct.add(("bool", value))
        elif isinstance(value, (int, float)):
            self.kinds[WHOLE if isinstance(value, int) else DECIMAL] += 1
            self.distinct.add(("number", value))
            self.negative += 1 if value < 0 else 0
        elif isinstance(value, dict):
            self.kinds["object"] += 1
        else:
            self.kinds["list"] += 1

    def merge(self, other: "_Stats") -> None:
        self.kinds.update(other.kinds)
        self.distinct |= other.distinct
        if other.lengths:
            both = self.lengths + other.lengths
            self.lengths = [min(both), max(both)]
        for field in ("negative", "with_spaces", "first_above_12", "second_above_12", "slash_values"):
            setattr(self, field, getattr(self, field) + getattr(other, field))
        for name, days in other.dates.items():
            self.dates[name] |= days

    def _date_facts(self, days: set[date]) -> dict[str, Any]:
        ordered = sorted(days)
        gaps = {(later - earlier).days for earlier, later in zip(ordered, ordered[1:])}
        if not gaps:
            spacing = "one date only"
        elif len(gaps) == 1:
            gap = gaps.pop()
            spacing = "consecutive days" if gap == 1 else f"every {gap} days"
        else:
            spacing = "irregular"
        return {
            "distinct_dates": len(ordered),
            "weekdays": [_WEEKDAYS[index] for index in sorted({day.weekday() for day in ordered})],
            "spacing": spacing,
        }

    def date_summary(self) -> dict[str, Any] | None:
        if self.dates["iso"]:
            return {"order": "year first", **self._date_facts(self.dates["iso"])}
        if not self.slash_values:
            return None
        if self.second_above_12 and not self.first_above_12:
            return {"order": "month first", **self._date_facts(self.dates["month_first"])}
        if self.first_above_12 and not self.second_above_12:
            return {"order": "day first", **self._date_facts(self.dates["day_first"])}
        if self.first_above_12:
            return {"order": "mixed: both parts go above 12"}
        return {
            "order": "cannot be told: no part goes above 12",
            "if_month_first": self._date_facts(self.dates["month_first"]),
            "if_day_first": self._date_facts(self.dates["day_first"]),
        }

    def summary(self) -> dict[str, Any]:
        filled = sum(count for kind, count in self.kinds.items() if kind not in (EMPTY, NULL, "object", "list"))
        notes: list[str] = []
        if self.kinds.get(EMAIL):
            notes.append("Values look like email addresses.")
        if self.kinds.get(GUID):
            notes.append("Values look like GUIDs.")
        if self.with_spaces:
            notes.append("Some text values contain spaces.")
        if filled > 1 and len(self.distinct) == filled:
            notes.append("Every filled value is different.")
        if self.negative:
            notes.append("Some numbers are below zero.")
        result: dict[str, Any] = {
            "kinds": dict(sorted(self.kinds.items())),
            "distinct_values": len(self.distinct),
            "notes": notes,
        }
        if self.lengths:
            result["text_length"] = {"shortest": self.lengths[0], "longest": self.lengths[1]}
        dates = self.date_summary()
        if dates:
            result["dates"] = dates
        return result


def _decode(data: bytes) -> tuple[str, str]:
    for mark, encoding, label in (
        (b"\xef\xbb\xbf", "utf-8-sig", "UTF-8 with a byte order mark"),
        (b"\xff\xfe", "utf-16", "UTF-16"),
        (b"\xfe\xff", "utf-16", "UTF-16"),
    ):
        if data.startswith(mark):
            break
    else:
        encoding, label = "utf-8", "UTF-8"
    try:
        return data.decode(encoding), label
    except UnicodeError as exc:
        raise DataValidationError("the export is not UTF-8 or UTF-16 text.") from None


def _line_endings(text: str) -> str:
    windows = text.count("\r\n")
    unix = text.count("\n") - windows
    if windows and unix:
        return "mixed"
    return "CRLF" if windows else "LF" if unix else "none"


def _named(name: Any, withhold: bool) -> dict[str, Any]:
    reason = "names withheld on request" if withhold else _withheld_reason(name)
    if reason:
        return {"name": None, "name_withheld": reason}
    return {"name": name.strip()}


def _inspect_csv(text: str, withhold: bool) -> tuple[dict[str, Any], list[dict[str, Any]], list[_Stats]]:
    first_line = text.split("\n", 1)[0]
    delimiter = max(_DELIMITERS, key=lambda mark: (first_line.count(mark), mark == ","))
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error as exc:
        raise DataValidationError("the export is not a readable delimited text file.") from None
    rows = [row for row in rows if row]
    if not rows:
        raise DataValidationError("the export has no rows.")
    header, body = rows[0], rows[1:]
    stats = [_Stats() for _ in header]
    other_width = 0
    for row in body:
        other_width += 1 if len(row) != len(header) else 0
        for column, value in zip(stats, row):
            column.add_text(value)
    first_row_is_data = any(
        _classify(name.strip())[0] not in (TEXT, EMPTY) or (name.strip() and name.strip() in column.distinct)
        for name, column in zip(header, stats)
    )
    fields = []
    for position, (name, column) in enumerate(zip(header, stats), start=1):
        label = (
            {"name": None, "name_withheld": "the first row looks like data"}
            if first_row_is_data and not withhold else _named(name, withhold)
        )
        fields.append({"position": position, **label, **column.summary()})
    printable = [field["name"] for field in fields if field["name"] is not None]
    layout = {
        "delimiter": _DELIMITERS[delimiter],
        "columns": len(header),
        "data_rows": len(body),
        "rows_with_another_field_count": other_width,
        "repeated_column_names": len(printable) - len(set(printable)),
        "first_row_looks_like_data": first_row_is_data,
    }
    return layout, fields, stats


class _Node:
    """One JSON path. List items and folded keys have their own slots."""

    def __init__(self) -> None:
        self.stats = _Stats()
        self.children: dict[str, _Node] = {}
        self.items: _Node | None = None
        self.folded: _Node | None = None
        self.withheld_keys = 0

    def merge(self, other: "_Node") -> None:
        self.stats.merge(other.stats)
        for key, child in other.children.items():
            self.children.setdefault(key, _Node()).merge(child)
        for slot in ("items", "folded"):
            theirs = getattr(other, slot)
            if theirs is not None:
                setattr(self, slot, getattr(self, slot) or _Node())
                getattr(self, slot).merge(theirs)
        self.withheld_keys += other.withheld_keys


def _walk(value: Any, node: _Node, depth: int) -> None:
    node.stats.add_json(value)
    if depth >= MAX_JSON_DEPTH:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            _walk(child, node.children.setdefault(key, _Node()), depth + 1)
    elif isinstance(value, list):
        node.items = node.items or _Node()
        for child in value:
            _walk(child, node.items, depth + 1)


def _collapse(node: _Node, withhold: bool) -> None:
    """Fold field names that look like data into one unnamed entry, top down."""
    too_many = len(node.children) > MAX_OBJECT_KEYS
    for key in list(node.children):
        if withhold or too_many or _withheld_reason(key):
            node.folded = node.folded or _Node()
            node.folded.merge(node.children.pop(key))
            node.withheld_keys += 1
    for child in (*node.children.values(), node.items, node.folded):
        if child is not None:
            _collapse(child, withhold)


def _flatten(node: _Node, path: str, fields: list[dict[str, Any]], leaves: dict[str, list[_Stats]]) -> None:
    entry = {"path": path, **node.stats.summary()}
    if node.withheld_keys:
        entry["field_names_withheld"] = node.withheld_keys
    fields.append(entry)
    for key, child in sorted(node.children.items()):
        leaves.setdefault(key, []).append(child.stats)
        _flatten(child, f"{path}.{key}", fields, leaves)
    if node.folded is not None:
        _flatten(node.folded, path + ".{*}", fields, leaves)
    if node.items is not None:
        _flatten(node.items, path + "[]", fields, leaves)


def _inspect_json(text: str, withhold: bool) -> tuple[str, dict[str, Any], list[dict[str, Any]], dict[str, list[_Stats]]]:
    stripped = text.strip()
    try:
        documents = [json.loads(stripped)]
        layout = "JSON array" if isinstance(documents[0], list) else "JSON object"
    except (ValueError, RecursionError):
        try:
            documents = [json.loads(line) for line in stripped.splitlines() if line.strip()]
        except (ValueError, RecursionError) as exc:
            raise DataValidationError("the export starts like JSON but cannot be read as JSON or NDJSON.") from None
        layout = "NDJSON, one JSON document per line"
    root = _Node()
    try:
        for document in documents:
            _walk(document, root, 0)
        _collapse(root, withhold)
    except RecursionError as exc:
        raise DataValidationError("the export is nested too deeply to inspect.") from None
    fields: list[dict[str, Any]] = []
    leaves: dict[str, list[_Stats]] = {}
    _flatten(root, "$", fields, leaves)
    return layout, {"documents": len(documents), "paths": len(fields)}, fields, leaves


def _finding(status: str, text: str) -> dict[str, str]:
    return {"status": status, "text": text}


def _quoted(names: Iterable[str]) -> str:
    return ", ".join(json.dumps(name) for name in names)


def _report_checks(leaves: dict[str, list[_Stats]]) -> list[dict[str, str]]:
    findings = []

    def kinds(field: str) -> set[str]:
        return {kind for stats in leaves.get(field, []) for kind in stats.kinds}

    for field in ("day", "daily_active_users", "weekly_active_users"):
        if field in leaves:
            findings.append(_finding("ok", f"Field {field} is present."))
        else:
            findings.append(_finding("problem", f"Field {field} is missing. The adapter needs it."))
    scopes = [field for field in REPORT_SCOPES.values() if field in leaves]
    if scopes:
        findings.append(_finding("ok", f"Scope field present: {_quoted(scopes)}."))
    else:
        findings.append(_finding(
            "problem", "No organization_id or enterprise_id field. The adapter needs one to tell cohorts apart."
        ))
    events = [field for field in REPORT_EVENT_FIELDS if field in leaves]
    if events:
        findings.append(_finding("ok", f"Supported event fields present: {_quoted(events)}."))
    else:
        findings.append(_finding("problem", "None of the supported event fields is present."))
    people = [field for field in REPORT_PERSON_FIELDS if field in leaves]
    if people:
        findings.append(_finding(
            "problem", f"Per-user fields present: {_quoted(people)}. The adapter refuses per-user exports."
        ))
    if "day" in leaves and kinds("day") != {ISO_DATE}:
        findings.append(_finding("problem", "Field day is not always a YYYY-MM-DD date."))
    for field in ["weekly_active_users", *events]:
        if field in leaves and kinds(field) != {WHOLE}:
            findings.append(_finding("problem", f"Field {field} is not always a whole number."))
    if "day_totals" in leaves:
        findings.append(_finding("note", "Records sit inside day_totals. The adapter unwraps them."))
    return findings


def _dashboard_checks(fields: Sequence[dict[str, Any]], stats: Sequence[_Stats]) -> list[dict[str, str]]:
    findings = []
    by_name = {field["name"]: (field, column) for field, column in zip(fields, stats) if field["name"]}
    if not by_name:
        return [_finding("note", "Column names were withheld, so the fit was not checked.")]
    if len(by_name) < len(fields):
        findings.append(_finding(
            "note", "Some column names were withheld. The checks below cover only the named columns."
        ))
    for role, name in DASHBOARD_DEFAULT_COLUMNS.items():
        if name in by_name:
            findings.append(_finding("ok", f"Default {role} column {json.dumps(name)} is present."))
        else:
            findings.append(_finding(
                "note", f"No column named {json.dumps(name)}. Declare the {role} column in the intake map."
            ))
    identifying = sorted(name for name in by_name if _normalised(name) in DASHBOARD_IDENTIFYING_COLUMNS)
    if identifying:
        findings.append(_finding(
            "problem", f"Identifying columns: {_quoted(identifying)}. The adapter refuses this export."
        ))
    ends_in_id = sorted(
        name for name in by_name
        if _normalised(name).endswith("id") and name not in identifying
        and name != DASHBOARD_DEFAULT_COLUMNS["person"]
    )
    if ends_in_id:
        findings.append(_finding(
            "note",
            f"Columns ending in id: {_quoted(ends_in_id)}. The adapter refuses each one the intake map does not declare.",
        ))
    for name, (_, column) in sorted(by_name.items()):
        if column.kinds.get(EMAIL):
            findings.append(_finding(
                "problem", f"Column {json.dumps(name)} holds email addresses. Only the de-identified export is accepted."
            ))
    person = by_name.get(DASHBOARD_DEFAULT_COLUMNS["person"])
    if person and person[1].with_spaces:
        findings.append(_finding(
            "problem", "The person column holds values with spaces. The adapter treats those as identifiable."
        ))
    dated = by_name.get(DASHBOARD_DEFAULT_COLUMNS["date"])
    if dated:
        accepted = {ISO_DATE, SLASH_DATE}
        seen = {kind for kind in dated[1].kinds if kind != EMPTY}
        summary = dated[1].date_summary() or {}
        facts = summary if "weekdays" in summary else summary.get("if_month_first", {})
        if not seen <= accepted or dated[1].kinds.get(EMPTY):
            findings.append(_finding("problem", "The date column is not always YYYY-MM-DD or M/D/YYYY."))
        elif summary.get("order") in ("day first", "mixed: both parts go above 12"):
            findings.append(_finding("problem", "The date column is day first. The adapter reads M/D/YYYY."))
        elif facts.get("weekdays") == ["Sunday"]:
            findings.append(_finding("ok", "Every date is a Sunday, as the weekly export requires."))
        else:
            findings.append(_finding(
                "problem", "Not every date is a Sunday. Only the weekly export is supported."
            ))
    counts = sorted(
        name for name, (_, column) in by_name.items()
        if set(column.kinds) == {WHOLE} and not column.negative
    )
    if counts:
        findings.append(_finding(
            "note", f"Whole number columns that could be declared as actions or enabled_days: {_quoted(counts)}."
        ))
    else:
        findings.append(_finding("problem", "No column holds only whole numbers at or above zero."))
    groups = sorted(
        name for name, (field, column) in by_name.items()
        if set(column.kinds) <= {TEXT, EMPTY} and column.kinds.get(TEXT)
        and name != DASHBOARD_DEFAULT_COLUMNS["person"]
        and len(column.distinct) * 2 < sum(column.kinds.values())
    )
    if groups:
        findings.append(_finding("note", f"Text columns that could be declared as the group: {_quoted(groups)}."))
    return findings


def inspect_export(data: bytes, withhold_names: bool = False) -> dict[str, Any]:
    """Return a structure report for one export. The report holds no values."""
    if not isinstance(data, bytes) or len(data) > MAX_AGGREGATE_INPUT_BYTES:
        raise DataValidationError("the export exceeds the accepted size limit.")
    try:
        return _inspect(data, withhold_names)
    except DataValidationError:
        raise
    except Exception:
        # An unexpected error could quote the export in its message or context.
        raise DataValidationError("the export could not be inspected.") from None


def _inspect(data: bytes, withhold_names: bool) -> dict[str, Any]:
    if data.startswith(b"PK\x03\x04"):
        raise DataValidationError(
            "the export is a workbook or ZIP archive. Save it as CSV or JSON text first."
        )
    text, encoding = _decode(data)
    if not text.strip():
        raise DataValidationError("the export is empty.")
    report: dict[str, Any] = {
        "schema_version": EXPORT_STRUCTURE_SCHEMA,
        "inspector_version": INSPECTOR_VERSION,
        "holds_values": False,
        "file": {"bytes": len(data), "encoding": encoding, "line_endings": _line_endings(text)},
    }
    checks = []
    if text.lstrip()[0] in "{[":
        layout, shape, fields, leaves = _inspect_json(text, withhold_names)
        report["file"]["layout"] = layout
        report["json"] = shape
        findings = (
            [_finding("note", "Field names were withheld, so the fit was not checked.")]
            if withhold_names else _report_checks(leaves)
        )
        checks.append({"producer": USAGE_METRICS_REPORT, "applies": True, "findings": findings})
        checks.append({"producer": USAGE_DASHBOARD_EXPORT, "applies": False, "findings": []})
    else:
        shape, fields, stats = _inspect_csv(text, withhold_names)
        report["file"]["layout"] = "delimited text"
        report["csv"] = shape
        checks.append({"producer": USAGE_METRICS_REPORT, "applies": False, "findings": []})
        checks.append({"producer": USAGE_DASHBOARD_EXPORT, "applies": True, "findings": _dashboard_checks(fields, stats)})
    if encoding == "UTF-16":
        for check in checks:
            if check["applies"]:
                check["findings"].insert(0, _finding("problem", "The file is UTF-16. The adapter reads UTF-8 only."))
    report["fields"] = fields
    report["adapter_checks"] = checks
    return report


def render_structure_report(report: dict[str, Any]) -> str:
    """Render the report as plain text. Names are printed as ASCII JSON strings."""
    file = report["file"]
    lines = [
        "Export structure. This report holds names, kinds and counts only. It holds no values.",
        f"File: {file['bytes']} bytes, {file['encoding']}, line endings {file['line_endings']}, {file['layout']}.",
    ]
    if "csv" in report:
        shape = report["csv"]
        lines.append(
            f"Delimiter: {shape['delimiter']}. Columns: {shape['columns']}. Data rows: {shape['data_rows']}. "
            f"Rows with another field count: {shape['rows_with_another_field_count']}."
        )
        if shape["first_row_looks_like_data"]:
            lines.append("The first row looks like data, not a header. Column names are withheld.")
    else:
        lines.append(f"Documents: {report['json']['documents']}. Paths: {report['json']['paths']}.")
    lines.append("")
    for field in report["fields"]:
        if "path" in field:
            title = field["path"].encode("ascii", "backslashreplace").decode("ascii")
        elif field["name"] is None:
            title = f"Column {field['position']} (name withheld: {field['name_withheld']})"
        else:
            title = f"Column {field['position']} {json.dumps(field['name'])}"
        kinds = ", ".join(f"{kind} x{count}" for kind, count in field["kinds"].items())
        distinct = "" if set(field["kinds"]) <= {"object", "list"} else f" Distinct values: {field['distinct_values']}."
        lines.append(f"{title}: {kinds or 'no values'}.{distinct}")
        if "field_names_withheld" in field:
            lines.append(f"  Field names withheld here: {field['field_names_withheld']}.")
        if "text_length" in field:
            lines.append(
                f"  Text length: {field['text_length']['shortest']} to {field['text_length']['longest']} characters."
            )
        dates = field.get("dates")
        if dates:
            lines.append(f"  Date order: {dates['order']}.")
            for label, facts in (("", dates), (" if month first", dates.get("if_month_first")),
                                 (" if day first", dates.get("if_day_first"))):
                if facts and "weekdays" in facts:
                    lines.append(
                        f"  Dates{label}: {facts['distinct_dates']} distinct, {facts['spacing']}, "
                        f"falling on {', '.join(facts['weekdays'])}."
                    )
        for note in field["notes"]:
            lines.append(f"  {note}")
    for check in report["adapter_checks"]:
        if not check["applies"]:
            continue
        lines.extend(["", f"Fit for the {check['producer']} adapter:"])
        for finding in check["findings"]:
            lines.append(f"  [{finding['status']}] {finding['text']}")
    return "\n".join(lines) + "\n"
