"""Real synthetic evidence, privacy refusal, deliberate review and verification."""

from __future__ import annotations

import json
from pathlib import Path

from .contracts import DataValidationError, PrivacyViolation
from .evidence import build_evidence_pack_from_snapshots
from .integrity import verify_pack_integrity
from .resources import resource_bytes
from .review import attest_pack
from .storage import _atomic_publish_texts, write_evidence_pack


def run_demo(output: Path) -> dict[str, object]:
    if output.exists():
        raise DataValidationError("choose a new demo directory; existing content is not overwritten.")
    cycle, plan = resource_bytes("cycle_time.csv"), resource_bytes("baseline_plan.json")
    pack = build_evidence_pack_from_snapshots(resource_bytes("cohort_usage.csv"), cycle, plan)
    try:
        build_evidence_pack_from_snapshots(resource_bytes("refusal_usage.csv"), cycle, plan)
    except PrivacyViolation as exc:
        refusal = {"status": "privacy_refused", "reason": str(exc), "success_pack_created": False}
    else:
        raise DataValidationError("the undersized synthetic cohort unexpectedly passed.")
    if not verify_pack_integrity(pack)["overall_valid"]:
        raise DataValidationError("the generated demo evidence failed verification.")
    json_path, _ = write_evidence_pack(pack, output)
    reviewed = attest_pack(
        json_path, "finance_reviewer", "FIN_REVIEWER_01", "revise",
        "2026-09-01", "quality_evidence_required",
    )
    if not verify_pack_integrity(reviewed)["overall_valid"]:
        raise DataValidationError("the reviewed demo evidence failed verification.")
    _atomic_publish_texts((
        (output / "refusal.json", json.dumps(refusal, sort_keys=True, indent=2) + "\n"),
        (output / "evidence_pack.attested.json", json.dumps(reviewed, sort_keys=True, indent=2) + "\n"),
    ))
    return {
        "data_classification": "synthetic",
        "model_required": False,
        "confidence": pack["evidence"]["analysis"]["confidence"]["grade"],
        "privacy_refusal": True,
        "review_decision": "revise",
        "review_source": "explicit_synthetic_demo_choice_not_a_model",
        "integrity_valid": True,
        "output_directory": str(output),
        "causal_impact_proven": False,
    }
