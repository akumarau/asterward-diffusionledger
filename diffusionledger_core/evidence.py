"""Evidence responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Iterable, Sequence
from .analysis import (
    _coded_analysis,
    _reportable_analysis,
    analyse_evidence,
)
from .contracts import (
    AUTHORITY_CONTRACT,
    CONTRACT_VERSION,
    EvidenceError,
    MAX_AGGREGATE_INPUT_BYTES,
    MAX_PLAN_INPUT_BYTES,
)
from .derivations import (
    _derive_manifest_row_counts,
    _derive_privacy,
    _derive_retention,
    _derive_run_id,
    _derive_status,
    _input_manifest,
)
from .field_registry import (
    FIELD_RULE_REGISTRY_DIGEST,
    FIELD_RULE_REGISTRY_VERSION,
)
from .field_rules import (
    validate_pack_against_registry,
)
from .finance import (
    _financial_values,
)
from .inputs import (
    _parse_cycle_time_rows,
    _parse_quality_rows,
    _parse_usage_rows,
)
from .jsonio import (
    _read_input_snapshot,
    canonical_digest,
)
from .narration import (
    build_narrative,
)
from .model_adapter import ModelAdapter
from .plan import (
    _parse_plan,
)
from .templates import (
    _authoritative_record,
    _customer_context,
    _limitation_ids,
    _structured_plan,
)


def build_evidence_pack(
    usage_path: Path,
    cycle_path: Path,
    plan_path: Path,
    narrative_command: str | ModelAdapter | None = None,
    quality_path: Path | None = None,
) -> dict[str, Any]:
    usage_snapshot = _read_input_snapshot(
        usage_path, MAX_AGGREGATE_INPUT_BYTES, "usage aggregates"
    )
    usage_rows = _parse_usage_rows(usage_snapshot)
    cycle_snapshot = _read_input_snapshot(
        cycle_path, MAX_AGGREGATE_INPUT_BYTES, "cycle time aggregates"
    )
    cycle_rows = _parse_cycle_time_rows(cycle_snapshot)
    plan_snapshot = _read_input_snapshot(
        plan_path, MAX_PLAN_INPUT_BYTES, "baseline plan"
    )
    plan = _parse_plan(plan_snapshot)
    quality_snapshot = (
        _read_input_snapshot(
            quality_path, MAX_AGGREGATE_INPUT_BYTES, "quality aggregates"
        )
        if quality_path is not None
        else None
    )
    return _compose_pack(
        usage_rows, cycle_rows, plan,
        usage_snapshot, cycle_snapshot, plan_snapshot, narrative_command,
        quality_snapshot,
    )


def build_evidence_pack_from_snapshots(
    usage_snapshot: bytes,
    cycle_snapshot: bytes,
    plan_snapshot: bytes,
    narrative_command: str | ModelAdapter | None = None,
    quality_snapshot: bytes | None = None,
) -> dict[str, Any]:
    """Analyse the exact validated handoff bytes without reopening source files.

    BRIDGE-06 and DL-PKG-07 use the same input parsers and canonical composition
    as the original path-based API.
    """
    if (
        not all(isinstance(value, bytes) for value in (usage_snapshot, cycle_snapshot, plan_snapshot))
        or len(usage_snapshot) > MAX_AGGREGATE_INPUT_BYTES
        or len(cycle_snapshot) > MAX_AGGREGATE_INPUT_BYTES
        or len(plan_snapshot) > MAX_PLAN_INPUT_BYTES
        or (
            quality_snapshot is not None
            and (
                not isinstance(quality_snapshot, bytes)
                or len(quality_snapshot) > MAX_AGGREGATE_INPUT_BYTES
            )
        )
    ):
        raise EvidenceError("input snapshots exceed their declared size limits.")
    return _compose_pack(
        _parse_usage_rows(usage_snapshot),
        _parse_cycle_time_rows(cycle_snapshot),
        _parse_plan(plan_snapshot),
        usage_snapshot, cycle_snapshot, plan_snapshot, narrative_command,
        quality_snapshot,
    )


def _compose_pack(
    usage_rows: list[dict[str, Any]],
    cycle_rows: list[dict[str, Any]],
    plan: dict[str, Any],
    usage_snapshot: bytes,
    cycle_snapshot: bytes,
    plan_snapshot: bytes,
    narrative_command: str | ModelAdapter | None,
    quality_snapshot: bytes | None = None,
) -> dict[str, Any]:
    quality_rows = (
        _parse_quality_rows(quality_snapshot)
        if quality_snapshot is not None
        else None
    )
    raw_analysis = analyse_evidence(usage_rows, cycle_rows, plan, quality_rows)
    analysis = _coded_analysis(_reportable_analysis(raw_analysis))
    manifest = _input_manifest(
        usage_snapshot,
        cycle_snapshot,
        plan_snapshot,
        usage_rows,
        cycle_rows,
        quality_snapshot,
        quality_rows,
    )
    observation_roots = {
        "usage": copy.deepcopy(usage_rows),
        "cycle_time": copy.deepcopy(cycle_rows),
    }
    if quality_rows is not None:
        observation_roots["quality"] = copy.deepcopy(quality_rows)
    for role, row_count in _derive_manifest_row_counts(observation_roots).items():
        manifest[role]["rows"] = row_count
    structured_plan = _structured_plan(plan)
    run_id = _derive_run_id(manifest, structured_plan)
    claim_id = (
        "claim.no_comparison"
        if analysis["confidence"]["grade"] == "Insufficient"
        else "claim.descriptive_cooccurrence"
    )
    evidence = {
        "schema_version": CONTRACT_VERSION,
        "run_id": run_id,
        "authority_contract": copy.deepcopy(AUTHORITY_CONTRACT),
        "field_rule_registry": {
            "version": FIELD_RULE_REGISTRY_VERSION,
            "digest": FIELD_RULE_REGISTRY_DIGEST,
        },
        "input_manifest": manifest,
        "observation_roots": observation_roots,
        "structured_plan": structured_plan,
        "customer_context": _customer_context(plan),
        "status": _derive_status(analysis),
        "privacy": _derive_privacy(),
        "retention": _derive_retention(plan["raw_retention_days"]),
        "analysis": analysis,
        "financial_values": _financial_values(plan),
        "authoritative_claims": [_authoritative_record(claim_id, analysis)],
        "limitations": [
            _authoritative_record(identifier, analysis)
            for identifier in _limitation_ids(plan)
        ],
        "narrative": build_narrative(analysis, plan, narrative_command),
        "review_policy": {
            "attestation_scope": "complete_structured_pack",
            "customer_assertions_endorsed": False,
            "legal_signature": False,
        },
    }
    pack = {
        "schema_version": CONTRACT_VERSION,
        "run_id": run_id,
        "evidence": evidence,
        "pack_digest": canonical_digest(evidence),
        "attestations": [],
    }
    if not validate_pack_against_registry(pack):
        raise EvidenceError("generated evidence does not match field-rule registry.")
    return pack
