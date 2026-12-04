"""Review responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    AttestationError,
    DataValidationError,
    MAX_EVIDENCE_PACK_BYTES,
    REVIEWER_REFERENCE_PATTERN,
    REVIEW_REASON_CODES,
)
from .integrity import (
    verify_pack_integrity,
)
from .jsonio import (
    _parse_json_snapshot,
    _read_input_snapshot,
    canonical_digest,
)
from .periods import (
    _validate_date,
)
from .validation import (
    _safe_identifier,
)


def attest_pack(
    pack_path: Path,
    reviewer_role: str,
    reviewer_reference: str,
    decision: str,
    review_date: str,
    reason_code: str,
) -> dict[str, Any]:
    snapshot = _read_input_snapshot(
        pack_path,
        MAX_EVIDENCE_PACK_BYTES,
        "evidence pack",
        AttestationError,
    )
    pack = _parse_json_snapshot(
        snapshot,
        "evidence pack",
        AttestationError,
    )

    integrity = verify_pack_integrity(pack)
    if not integrity["overall_valid"]:
        raise AttestationError(
            "evidence pack integrity failed before attestation."
        )
    expected_digest = pack["pack_digest"]
    if reviewer_role not in {
        "business_owner",
        "finance_reviewer",
        "privacy_reviewer",
    }:
        raise AttestationError("reviewer role is unsupported.")
    if decision not in {"accept", "reject", "revise"}:
        raise AttestationError("review decision is unsupported.")
    if not _safe_identifier(
        reviewer_reference,
        REVIEWER_REFERENCE_PATTERN,
    ):
        raise AttestationError(
            "reviewer reference must use a pseudonymous identifier."
        )
    if reason_code not in REVIEW_REASON_CODES:
        raise AttestationError("review reason code is unsupported.")
    try:
        _validate_date(review_date, "review_date")
    except DataValidationError as exc:
        raise AttestationError("review date is invalid.") from exc

    updated = copy.deepcopy(pack)
    record = {
        "reviewer_role": reviewer_role,
        "reviewer_reference": reviewer_reference,
        "decision": decision,
        "review_date": review_date,
        "reason_code": reason_code,
        "evidence_digest": expected_digest,
    }
    updated.setdefault("attestations", []).append(record)
    digest_source = copy.deepcopy(updated)
    digest_source.pop("attested_pack_digest", None)
    updated["attested_pack_digest"] = canonical_digest(digest_source)
    if not verify_pack_integrity(updated)["overall_valid"]:
        raise AttestationError("attested evidence pack validation failed.")
    return updated
