"""Consume approved synthetic bundles without changing evidence schema 2.0."""

from __future__ import annotations

import json
from pathlib import Path

from .contracts import DataValidationError, EvidenceError
from .evidence import build_evidence_pack_from_snapshots
from .handoff_protocol import HandoffError, read_bundle
from .model_adapter import ModelAdapter
from .rendering import render_markdown
from .resources import resource_json
from .storage import _atomic_publish_texts, _remove_stale_outputs


def analyse_handoff(
    directory: Path, output: Path, narrative: str | ModelAdapter | None = None,
) -> dict[str, object]:
    """BRIDGE-02/06: use the validated snapshots, not caller-controlled filenames."""
    artifacts = (
        output / "evidence_pack.json", output / "evidence_pack.md",
        output / "cost_context.json",
    )
    _remove_stale_outputs(artifacts, DataValidationError, "stale handoff outputs could not be removed.")
    bundle = read_bundle(directory, resource_json("fixture_catalog.json"))
    pack = build_evidence_pack_from_snapshots(
        bundle.snapshots["usage"], bundle.snapshots["cycle_time"], bundle.snapshots["plan"], narrative,
    )
    cost = dict(bundle.cost_context)
    try:
        _atomic_publish_texts((
            (artifacts[0], json.dumps(pack, sort_keys=True, indent=2, allow_nan=False) + "\n"),
            (artifacts[1], render_markdown(pack)),
            (artifacts[2], json.dumps(cost, sort_keys=True, indent=2, allow_nan=False) + "\n"),
        ))
    except (OSError, EvidenceError) as exc:
        _remove_stale_outputs(artifacts, DataValidationError, "partial handoff outputs could not be removed.")
        raise DataValidationError("combined outputs could not be published.") from exc
    return {
        "schema_version": "handoff_result.v1",
        "pack": pack, "cost_context": cost,
        "cost_context_authoritative": False,
        "bundle_digest": bundle.manifest["bundle_digest"],
    }
