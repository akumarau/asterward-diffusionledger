"""Standalone evidence pack verifier.

An auditor can run this module on its own to check one evidence pack. It runs
the same schema, field registry, derivation and digest checks as
``diffusionledger verify``. It reads the pack, and the original input files
when they are supplied, and writes only to standard output. It never calls a
model, starts a process or opens a network connection.

Usage::

    diffusionledger-verify evidence_pack.json
    diffusionledger-verify evidence_pack.json --usage usage.csv \\
        --cycle-time cycle_time.csv --plan plan.json

Exit codes: 0 when every check passes, 5 when any check fails or the pack
cannot be read, 2 for a usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .contracts import (
    CONTRACT_VERSION,
    IntegrityError,
    MAX_AGGREGATE_INPUT_BYTES,
    MAX_EVIDENCE_PACK_BYTES,
    MAX_PLAN_INPUT_BYTES,
)
from .field_registry import (
    FIELD_RULE_REGISTRY_DIGEST,
    FIELD_RULE_REGISTRY_VERSION,
)
from .integrity import verify_pack_integrity
from .jsonio import (
    _parse_json_snapshot,
    _read_input_snapshot,
    sha256_bytes,
)


VERIFIER_VERSION = "0.4.0"
EXIT_PASS = 0
EXIT_FAIL = 5

# Command line option, manifest role, size limit.
_ORIGINAL_INPUTS = (
    ("usage", "usage_aggregates", MAX_AGGREGATE_INPUT_BYTES),
    ("cycle_time", "cycle_time_aggregates", MAX_AGGREGATE_INPUT_BYTES),
    ("plan", "baseline_plan", MAX_PLAN_INPUT_BYTES),
    ("quality", "quality_aggregates", MAX_AGGREGATE_INPUT_BYTES),
)

# A pack records this input only when a quality file was analysed.
_OPTIONAL_ROLES = {"quality_aggregates"}

SCOPE_NOTES = (
    "A pass shows the pack is complete, internally consistent and unchanged "
    "since it was written, and that every system value recomputes from the "
    "aggregate observations it carries.",
    "A pass does not show that the aggregate observations are true. Supply "
    "the original input files to confirm the pack was built from them.",
    "Reviewer records are digest bound integrity records, not legal "
    "signatures.",
    "Evidence is descriptive association only. It makes no causal claim.",
)


def _declared_registry(pack: Any) -> tuple[Any, Any]:
    try:
        declared = pack["evidence"]["field_rule_registry"]
        return declared["version"], declared["digest"]
    except (KeyError, TypeError):
        return None, None


def _reviewer_records(pack: Any) -> list[dict[str, Any]]:
    try:
        records = pack["attestations"]
    except (KeyError, TypeError):
        return []
    if not isinstance(records, list):
        return []
    return [record for record in records if isinstance(record, dict)]


def _original_input_results(
    pack: Any,
    originals: dict[str, Path | None],
) -> dict[str, str]:
    """Compare supplied original files with the pack's input manifest."""
    try:
        manifest = pack["evidence"]["input_manifest"]
    except (KeyError, TypeError):
        manifest = None
    results: dict[str, str] = {}
    for option, role, maximum_bytes in _ORIGINAL_INPUTS:
        path = originals.get(option)
        if path is None:
            if role in _OPTIONAL_ROLES and not (
                isinstance(manifest, dict) and role in manifest
            ):
                continue
            results[role] = "not_supplied"
            continue
        try:
            snapshot = _read_input_snapshot(
                path, maximum_bytes, "original input", IntegrityError
            )
            recorded = manifest[role]
            matches = (
                recorded["sha256"] == sha256_bytes(snapshot)
                and recorded["size_bytes"] == len(snapshot)
            )
        except (IntegrityError, KeyError, TypeError):
            matches = False
        results[role] = "match" if matches else "mismatch"
    return results


def verify_pack_file(
    pack_path: Path,
    originals: dict[str, Path | None] | None = None,
) -> dict[str, Any]:
    """Verify one evidence pack file and return a structured report."""
    snapshot = _read_input_snapshot(
        pack_path, MAX_EVIDENCE_PACK_BYTES, "evidence pack", IntegrityError
    )
    pack = _parse_json_snapshot(snapshot, "evidence pack", IntegrityError)
    checks = verify_pack_integrity(pack)
    declared_version, declared_digest = _declared_registry(pack)
    registry_matches = (
        declared_version == FIELD_RULE_REGISTRY_VERSION
        and declared_digest == FIELD_RULE_REGISTRY_DIGEST
    )
    inputs = _original_input_results(pack, originals or {})
    records = _reviewer_records(pack) if checks["overall_valid"] else []
    overall = (
        checks["overall_valid"]
        and registry_matches
        and "mismatch" not in inputs.values()
    )
    return {
        "verifier_version": VERIFIER_VERSION,
        "contract_version": CONTRACT_VERSION,
        "verifier_field_rule_registry": {
            "version": FIELD_RULE_REGISTRY_VERSION,
            "digest": FIELD_RULE_REGISTRY_DIGEST,
        },
        "pack_file_sha256": sha256_bytes(snapshot),
        "pack_field_rule_registry": {
            "version": declared_version if isinstance(declared_version, str) else None,
            "digest": declared_digest if isinstance(declared_digest, str) else None,
        },
        "checks": {
            "pack_schema": checks["schema_valid"],
            "evidence_digest": checks["evidence_digest_valid"],
            "attestation_digest": checks["attestation_digest_valid"],
            "run_identifier": checks["run_id_valid"],
            "field_rule_registry": registry_matches,
        },
        "original_inputs": inputs,
        "reviewer_records": [
            {
                "reviewer_role": record.get("reviewer_role"),
                "decision": record.get("decision"),
                "review_date": record.get("review_date"),
                "reason_code": record.get("reason_code"),
            }
            for record in records
        ],
        "overall_valid": overall,
        "scope": list(SCOPE_NOTES),
    }


def _status(value: bool) -> str:
    return "PASS" if value else "FAIL"


def render_report(report: dict[str, Any]) -> str:
    """Render the report as plain ASCII text for a terminal or a file note."""
    verifier = report["verifier_field_rule_registry"]
    declared = report["pack_field_rule_registry"]
    checks = report["checks"]
    lines = [
        f"Asterward Diffusion Ledger verifier {report['verifier_version']}",
        f"Verifier field rule registry: {verifier['version']} ({verifier['digest']})",
        f"Pack file SHA-256: {report['pack_file_sha256']}",
        f"Pack field rule registry: {declared['version'] or 'unreadable'}",
        "",
        f"Pack schema: {_status(checks['pack_schema'])}",
        f"Evidence digest: {_status(checks['evidence_digest'])}",
        f"Attestation digest: {_status(checks['attestation_digest'])}",
        f"Run identifier: {_status(checks['run_identifier'])}",
        f"Field rule registry: {_status(checks['field_rule_registry'])}",
    ]
    if not checks["field_rule_registry"] and declared["version"]:
        lines.append(
            "  This verifier checks registry "
            f"{verifier['version']} only. Use the verifier released with "
            f"registry {declared['version']} for this pack."
        )
    labels = {
        "match": "MATCH",
        "mismatch": "MISMATCH",
        "not_supplied": "not supplied",
    }
    for role, result in report["original_inputs"].items():
        lines.append(f"Original input {role}: {labels[result]}")
    records = report["reviewer_records"]
    lines.append(f"Reviewer records: {len(records)}")
    for record in records:
        lines.append(
            "  "
            f"{record['reviewer_role']} {record['decision']} "
            f"on {record['review_date']} ({record['reason_code']})"
        )
    lines.append("")
    lines.append(f"Overall integrity: {_status(report['overall_valid'])}")
    lines.append("")
    lines.append("What this result means:")
    lines.extend(f"- {note}" for note in report["scope"])
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diffusionledger-verify",
        description=(
            "Verify one Asterward Diffusion Ledger evidence pack. Reads "
            "files only. No model, process or network use."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=(
            f"diffusionledger-verify {VERIFIER_VERSION} "
            f"(field rule registry {FIELD_RULE_REGISTRY_VERSION})"
        ),
    )
    parser.add_argument("pack", help="Path to evidence_pack.json.")
    parser.add_argument(
        "--usage", help="Original usage aggregates file, to match its digest."
    )
    parser.add_argument(
        "--cycle-time",
        dest="cycle_time",
        help="Original cycle time aggregates file, to match its digest.",
    )
    parser.add_argument(
        "--plan", help="Original baseline plan file, to match its digest."
    )
    parser.add_argument(
        "--quality",
        help=(
            "Original quality aggregates file, to match its digest. Only a "
            "pack built with a quality input records one."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Write the report as JSON instead of text.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    originals = {
        option: Path(value) if value else None
        for option, value in (
            ("usage", args.usage),
            ("cycle_time", args.cycle_time),
            ("plan", args.plan),
            ("quality", args.quality),
        )
    }
    try:
        report = verify_pack_file(Path(args.pack), originals)
    except IntegrityError as exc:
        print(f"Integrity verification failed: {exc}", file=sys.stderr)
        return EXIT_FAIL
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_report(report), end="")
    return EXIT_PASS if report["overall_valid"] else EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
