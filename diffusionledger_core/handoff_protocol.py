"""aggregate_handoff.v1 codec, vendored identically in both independent packages.

See docs/AGGREGATE_HANDOFF.md. Every operation uses bounded exact byte snapshots.
The trusted package fixture catalog, not a caller's synthetic label, binds data.
The same catalog is the producer registry: a producer is accepted only when the
installed package approves its identifier, its artifact roles and its fixtures.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import stat
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

SCHEMA = "aggregate_handoff.v1"
FILENAMES = {
    "usage": "cohort_usage.csv", "cycle_time": "cycle_time.csv",
    "plan": "baseline_plan.json", "cost_context": "cost_summary.json",
}
LIMITS = {"usage": 64 * 1024 * 1024, "cycle_time": 64 * 1024 * 1024, "plan": 2 * 1024 * 1024, "cost_context": 1024 * 1024}
USAGE_FIELDS = {"period", "cohort_id", "cohort_size", "active_users", "usage_events"}
CYCLE_FIELDS = {"period", "cohort_id", "cohort_size", "completed_items", "median_cycle_time_hours"}
LIMITATION_CODES = ["synthetic_not_observed", "not_billing_invoice", "not_causal_evidence", "not_ledger_finance_input"]
INTEGER_MAX = 9_223_372_036_854_775_807
DEFAULT_PRODUCER = "asterward-relay"
REQUIRED_ROLES = ("usage", "cycle_time", "plan")
MANIFEST_NAME = "handoff_manifest.json"


class HandoffError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class HandoffBundle:
    """cost_context is None when the producer profile has no cost context role."""

    manifest: Mapping[str, object]
    snapshots: Mapping[str, bytes]
    cost_context: Mapping[str, object] | None


def canonical(value: object) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise HandoffError("json_invalid", "Handoff JSON cannot be canonically encoded.") from exc


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    document: dict[str, object] = {}
    for key, value in pairs:
        if key in document:
            raise HandoffError("json_invalid", "Handoff JSON contains repeated fields.")
        document[key] = value
    return document


def _constant(_: str) -> object:
    raise HandoffError("json_invalid", "Handoff JSON contains a nonfinite value.")


def _integer(value: str) -> int:
    if len(value.lstrip("-")) > 256:
        raise HandoffError("json_invalid", "Handoff JSON integer is oversized.")
    return int(value)


def decode(data: bytes, maximum: int) -> object:
    if len(data) > maximum:
        raise HandoffError("input_limit", "A handoff artifact exceeds its byte limit.")
    try:
        value = json.loads(
            data.decode("utf-8-sig"), object_pairs_hook=_pairs,
            parse_constant=_constant, parse_int=_integer,
        )
    except (UnicodeError, ValueError, RecursionError) as exc:
        if isinstance(exc, HandoffError):
            raise
        raise HandoffError("json_invalid", "Handoff JSON is invalid.") from exc
    pending: list[tuple[object, int]] = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 128:
            raise HandoffError("json_invalid", "Handoff JSON is nested too deeply.")
        if isinstance(item, float) and not math.isfinite(item):
            raise HandoffError("json_invalid", "Handoff JSON contains a nonfinite value.")
        if isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeError as exc:
                raise HandoffError("json_invalid", "Handoff JSON has invalid Unicode.") from exc
        elif isinstance(item, dict):
            pending.extend((key, depth + 1) for key in item)
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value


def _object(value: object, fields: set[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != fields:
        raise HandoffError("schema_invalid", f"{label} has missing or unknown fields.")
    return value


def _count(value: object, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= INTEGER_MAX:
        raise HandoffError("value_invalid", "Handoff count or monetary units are invalid.")
    return value


def _period(value: object) -> str:
    if not isinstance(value, str):
        raise HandoffError("period_invalid", "A handoff period is invalid.")
    try:
        if re.fullmatch(r"\d{4}-W\d{2}", value) is None:
            raise ValueError("ISO week required")
        date.fromisocalendar(int(value[:4]), int(value[6:]), 1)
    except ValueError as exc:
        raise HandoffError("period_invalid", "A handoff period is invalid.") from exc
    return value


def _cohort(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value) is None:
        raise HandoffError("privacy_refusal", "A synthetic cohort identifier is invalid.")
    return value


def _csv_rows(data: bytes, role: str) -> list[dict[str, str]]:
    fields = USAGE_FIELDS if role == "usage" else CYCLE_FIELDS
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        if reader.fieldnames is None or len(reader.fieldnames) != len(fields) or set(reader.fieldnames) != fields:
            raise HandoffError("privacy_refusal", "Aggregate columns do not match the approved contract.")
        rows = list(reader)
    except (UnicodeError, csv.Error) as exc:
        raise HandoffError("csv_invalid", "An aggregate handoff artifact is invalid.") from exc
    if not rows:
        raise HandoffError("csv_invalid", "Aggregate handoff artifacts cannot be empty.")
    keys: set[tuple[str, str]] = set()
    for row in rows:
        if set(row) != fields or any(not isinstance(value, str) for value in row.values()):
            raise HandoffError("csv_invalid", "Aggregate rows have missing or extra values.")
        key = (_period(row["period"]), _cohort(row["cohort_id"]))
        if key in keys:
            raise HandoffError("duplicate_observation", "Aggregate period/cohort keys are repeated.")
        keys.add(key)
        counts = ("cohort_size", "active_users", "usage_events") if role == "usage" else ("cohort_size", "completed_items")
        numbers: dict[str, int] = {}
        for field in counts:
            raw = row[field]
            if re.fullmatch(r"(?:0|[1-9]\d{0,18})", raw) is None:
                raise HandoffError("value_invalid", "Aggregate counts must be canonical nonnegative integers.")
            numbers[field] = _count(int(raw))
        if numbers["cohort_size"] < 10:
            raise HandoffError("privacy_refusal", "Every cohort requires at least ten people.")
        if role == "usage":
            active, events = numbers["active_users"], numbers["usage_events"]
            if active > numbers["cohort_size"] or (active == 0) != (events == 0) or events < active:
                raise HandoffError("value_invalid", "Aggregate usage counts are inconsistent.")
        else:
            try:
                cycle = float(row["median_cycle_time_hours"])
            except ValueError as exc:
                raise HandoffError("value_invalid", "Cycle time must be a finite positive number.") from exc
            if not math.isfinite(cycle) or cycle <= 0 or numbers["completed_items"] < 1:
                raise HandoffError("value_invalid", "Outcome aggregates are invalid.")
    return rows


def validate_cost(value: object, usage_keys: set[tuple[str, str]]) -> dict[str, object]:
    """Validate sidecar context without turning it into ledger authority."""
    cost = _object(
        value, {"schema_version", "data_classification", "billing_basis", "coverage", "rows", "limitations"},
        "Cost context",
    )
    if cost["schema_version"] != "optimizer_cost_context.v1" or cost["data_classification"] != "synthetic":
        raise HandoffError("version_unsupported", "Expected synthetic optimizer_cost_context.v1.")
    basis = _object(cost["billing_basis"], {"id", "version", "currency", "units_per_currency", "price_kind"}, "Billing basis")
    if (
        basis["id"] != "synthetic-pricebook" or basis["version"] != "1"
        or basis["currency"] != "USD" or type(basis["units_per_currency"]) is not int
        or basis["units_per_currency"] != 1_000_000
        or basis["price_kind"] != "synthetic"
    ):
        raise HandoffError("billing_basis_invalid", "The synthetic billing basis is not approved.")
    coverage = _object(cost["coverage"], {"status", "reason_codes"}, "Cost coverage")
    reasons = coverage["reason_codes"]
    if (
        not isinstance(reasons, list) or any(reason not in ("missing_usage", "missing_price", "scope_incomplete") for reason in reasons)
        or len(reasons) != len(set(reasons))
    ):
        raise HandoffError("coverage_invalid", "Cost coverage reasons are invalid.")
    rows = cost["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1024:
        raise HandoffError("value_invalid", "Cost context requires bounded aggregate rows.")
    keys: set[tuple[str, str]] = set()
    known = 0
    for item in rows:
        row = _object(item, {"period", "cohort_id", "cost_units", "cost_status"}, "Cost row")
        key = (_period(row["period"]), _cohort(row["cohort_id"]))
        if key in keys:
            raise HandoffError("duplicate_observation", "Cost context keys are repeated.")
        keys.add(key)
        if row["cost_units"] is None:
            if row["cost_status"] != "unknown":
                raise HandoffError("coverage_invalid", "An unknown cost cannot be relabelled.")
        else:
            _count(row["cost_units"])
            known += 1
            if row["cost_status"] != "synthetic_estimate":
                raise HandoffError("coverage_invalid", "Demo costs must remain synthetic estimates.")
    if keys != usage_keys:
        raise HandoffError("coverage_invalid", "Cost and usage period/cohort keys differ.")
    status = coverage["status"]
    valid = (
        (status == "complete" and not reasons and known == len(rows))
        or (status == "partial" and bool(reasons) and known > 0)
        or (status == "unknown" and bool(reasons) and known == 0)
    )
    if not valid or cost["limitations"] != LIMITATION_CODES:
        raise HandoffError("coverage_invalid", "Cost status or required limitations are inconsistent.")
    return cost


def _invalid_catalog() -> HandoffError:
    return HandoffError("fixture_unapproved", "The trusted fixture catalog is invalid.")


def producer_registry(catalog: object) -> dict[str, tuple[str, ...]]:
    """Return the approved producer identifiers and the artifact roles each must supply.

    fixture_catalog.v1 approves the default producer with all four roles.
    fixture_catalog.v2 lists every approved producer and its roles explicitly.
    """
    if isinstance(catalog, dict) and catalog.get("schema_version") == "fixture_catalog.v2":
        document = _object(catalog, {"schema_version", "producers", "fixtures"}, "Fixture catalog")
        records = document["producers"]
        if not isinstance(records, list) or not 1 <= len(records) <= 64 or not isinstance(document["fixtures"], list):
            raise _invalid_catalog()
        registry: dict[str, tuple[str, ...]] = {}
        for item in records:
            record = _object(item, {"id", "roles"}, "Producer record")
            identifier, roles = record["id"], record["roles"]
            if (
                not isinstance(identifier, str) or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", identifier) is None
                or identifier in registry or not isinstance(roles, list)
                or any(not isinstance(role, str) for role in roles) or len(roles) != len(set(roles))
                or not set(REQUIRED_ROLES) <= set(roles) <= set(FILENAMES)
            ):
                raise _invalid_catalog()
            registry[identifier] = tuple(role for role in FILENAMES if role in roles)
        return registry
    document = _object(catalog, {"schema_version", "fixtures"}, "Fixture catalog")
    if document["schema_version"] != "fixture_catalog.v1" or not isinstance(document["fixtures"], list):
        raise _invalid_catalog()
    return {DEFAULT_PRODUCER: tuple(FILENAMES)}


def _fixture(catalog: object, identifier: str) -> dict[str, object]:
    """Return one approved fixture with its producer identifier and roles resolved."""
    registry = producer_registry(catalog)
    assert isinstance(catalog, dict)
    explicit = catalog["schema_version"] == "fixture_catalog.v2"
    matches = [item for item in catalog["fixtures"] if isinstance(item, dict) and item.get("id") == identifier]
    if len(matches) != 1:
        raise HandoffError("fixture_unapproved", "The fixture is not approved by this installed package.")
    fields = {"id", "producer_version", "artifacts"} | ({"producer_id"} if explicit else set())
    record = dict(_object(matches[0], fields, "Fixture record"))
    producer_id = record.setdefault("producer_id", DEFAULT_PRODUCER)
    if not isinstance(producer_id, str) or producer_id not in registry:
        raise HandoffError("fixture_unapproved", "The fixture names a producer that is not registered.")
    record["roles"] = registry[producer_id]
    return record


def validate_snapshots(snapshots: Mapping[str, bytes], fixture: dict[str, object]) -> tuple[dict[str, int], dict[str, object] | None]:
    roles = fixture["roles"]
    assert isinstance(roles, tuple)
    if set(snapshots) != set(roles):
        raise HandoffError("role_invalid", "The bundle must contain exactly the artifact roles of its producer.")
    approved = fixture["artifacts"]
    if not isinstance(approved, dict) or set(approved) != set(roles):
        raise HandoffError("fixture_unapproved", "The trusted artifact catalog is invalid.")
    for role, data in snapshots.items():
        if not isinstance(data, bytes) or len(data) > LIMITS[role]:
            raise HandoffError("input_limit", "A handoff artifact exceeds its byte limit.")
        if hashlib.sha256(data).hexdigest() != approved[role]:
            raise HandoffError("fixture_unapproved", "Artifact bytes differ from the approved synthetic fixture.")
    usage = _csv_rows(snapshots["usage"], "usage")
    cycle = _csv_rows(snapshots["cycle_time"], "cycle_time")
    plan = decode(snapshots["plan"], LIMITS["plan"])
    if not isinstance(plan, dict) or plan.get("schema_version") != "2.0" or plan.get("data_classification") != "synthetic":
        raise HandoffError("version_unsupported", "The bridge requires an approved synthetic schema 2.0 plan.")
    counts = {"usage": len(usage), "cycle_time": len(cycle)}
    if "cost_context" not in roles:
        return counts, None
    keys = {(row["period"], row["cohort_id"]) for row in usage}
    cost = validate_cost(decode(snapshots["cost_context"], LIMITS["cost_context"]), keys)
    return counts, cost


def build_manifest(
    snapshots: Mapping[str, bytes], fixture_id: str, producer_version: str, catalog: object,
    producer_id: str = DEFAULT_PRODUCER,
) -> dict[str, object]:
    fixture = _fixture(catalog, fixture_id)
    if producer_id != fixture["producer_id"] or producer_version != fixture["producer_version"]:
        raise HandoffError("producer_invalid", "This producer or producer version is not approved for the fixture.")
    counts, _ = validate_snapshots(snapshots, fixture)
    artifacts: dict[str, object] = {}
    for role, data in snapshots.items():
        record: dict[str, object] = {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
        if role in counts:
            record["rows"] = counts[role]
        artifacts[role] = record
    manifest: dict[str, object] = {
        "schema_version": SCHEMA, "data_classification": "synthetic", "fixture_id": fixture_id,
        "producer": {"id": producer_id, "version": producer_version},
        "artifacts": artifacts,
    }
    manifest["bundle_digest"] = hashlib.sha256(canonical(manifest)).hexdigest()
    return manifest


def _linked(path: Path) -> bool:
    value = path.lstat()
    return path.is_symlink() or bool(getattr(value, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _snapshot(path: Path, maximum: int) -> bytes:
    if _linked(path) or not path.is_file():
        raise HandoffError("links_not_supported", "Handoff links and non-files are unsupported.")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise HandoffError("input_limit", "A handoff artifact exceeds its byte limit.")
    return data


def read_bundle(directory: Path, catalog: object) -> HandoffBundle:
    registry = producer_registry(catalog)
    try:
        if _linked(directory) or not directory.is_dir():
            raise HandoffError("links_not_supported", "The handoff must be a normal directory.")
        entries = {item.name: item for item in directory.iterdir()}
        if MANIFEST_NAME not in entries or not set(entries) <= {MANIFEST_NAME, *FILENAMES.values()}:
            raise HandoffError("role_invalid", "The handoff directory has missing or unexpected entries.")
        manifest = _object(
            decode(_snapshot(entries[MANIFEST_NAME], 64 * 1024), 64 * 1024),
            {"schema_version", "data_classification", "fixture_id", "producer", "artifacts", "bundle_digest"},
            "Handoff manifest",
        )
        if manifest["schema_version"] != SCHEMA or manifest["data_classification"] != "synthetic":
            raise HandoffError("version_unsupported", "Expected synthetic aggregate_handoff.v1.")
        fixture_id = manifest["fixture_id"]
        producer = _object(manifest["producer"], {"id", "version"}, "Producer")
        producer_id = producer["id"]
        if (
            not isinstance(fixture_id, str) or not isinstance(producer["version"], str)
            or not isinstance(producer_id, str) or producer_id not in registry
        ):
            raise HandoffError("producer_invalid", "The manifest producer is not registered by this installed package.")
        roles = registry[producer_id]
        if set(entries) != {MANIFEST_NAME, *(FILENAMES[role] for role in roles)}:
            raise HandoffError("role_invalid", "The handoff directory has missing or unexpected entries.")
        snapshots = {role: _snapshot(entries[FILENAMES[role]], LIMITS[role]) for role in roles}
    except OSError as exc:
        raise HandoffError("input_unreadable", "The handoff cannot be read.") from exc
    expected = build_manifest(snapshots, fixture_id, producer["version"], catalog, producer_id)
    if manifest != expected:
        raise HandoffError("integrity_failed", "Manifest hashes, sizes, counts or digest do not match the snapshots.")
    fixture = _fixture(catalog, fixture_id)
    _, cost = validate_snapshots(snapshots, fixture)
    return HandoffBundle(
        MappingProxyType(manifest), MappingProxyType(snapshots),
        None if cost is None else MappingProxyType(cost),
    )


def publish_bundle(directory: Path, snapshots: Mapping[str, bytes], manifest: dict[str, object], catalog: object) -> Path:
    """Publish the manifest last; a failed write leaves no usable partial bundle."""
    manifest = _object(
        manifest, {"schema_version", "data_classification", "fixture_id", "producer", "artifacts", "bundle_digest"},
        "Handoff manifest",
    )
    producer = _object(manifest["producer"], {"id", "version"}, "Producer")
    if (
        not isinstance(manifest["fixture_id"], str) or not isinstance(producer["version"], str)
        or not isinstance(producer["id"], str)
    ):
        raise HandoffError("producer_invalid", "The manifest identity is invalid.")
    expected = build_manifest(snapshots, manifest["fixture_id"], producer["version"], catalog, producer["id"])
    if manifest != expected:
        raise HandoffError("integrity_failed", "Refusing to publish an inconsistent manifest.")
    created: list[Path] = []
    owned = False
    try:
        directory.parent.mkdir(parents=True, exist_ok=True)
        directory.mkdir(exist_ok=False)
        owned = True
        for role, name in FILENAMES.items():
            if role not in snapshots:
                continue
            path = directory / name
            with path.open("xb") as stream:
                created.append(path)
                stream.write(snapshots[role])
                stream.flush()
                os.fsync(stream.fileno())
        path = directory / MANIFEST_NAME
        with path.open("xb") as stream:
            created.append(path)
            stream.write(canonical(manifest) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        read_bundle(directory, catalog)
    except (OSError, HandoffError) as exc:
        if owned:
            try:
                for path in reversed(created):
                    path.unlink(missing_ok=True)
                directory.rmdir()
            except OSError as cleanup:
                raise HandoffError("cleanup_failed", "A failed bundle requires explicit output cleanup.") from cleanup
        if isinstance(exc, HandoffError):
            raise
        raise HandoffError("output_unwritable", "The output exists or cannot be written; it was not overwritten.") from exc
    return directory
