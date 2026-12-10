"""Derivations responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Sequence
from .analysis import (
    _coded_analysis,
    _reportable_analysis,
    analyse_evidence,
)
from .contracts import (
    MAX_RAW_RETENTION_DAYS,
    MIN_COHORT_SIZE,
)
from .jsonio import (
    canonical_digest,
    sha256_bytes,
)


def _input_manifest(
    usage_snapshot: bytes,
    cycle_snapshot: bytes,
    plan_snapshot: bytes,
    usage_rows: Sequence[dict[str, Any]],
    cycle_rows: Sequence[dict[str, Any]],
    quality_snapshot: bytes | None = None,
    quality_rows: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    manifest = {
        "usage_aggregates": {
            "role": "usage_aggregates",
            "sha256": sha256_bytes(usage_snapshot),
            "size_bytes": len(usage_snapshot),
            "rows": len(usage_rows),
        },
        "cycle_time_aggregates": {
            "role": "cycle_time_aggregates",
            "sha256": sha256_bytes(cycle_snapshot),
            "size_bytes": len(cycle_snapshot),
            "rows": len(cycle_rows),
        },
        "baseline_plan": {
            "role": "baseline_plan",
            "sha256": sha256_bytes(plan_snapshot),
            "size_bytes": len(plan_snapshot),
            "rows": 1,
        },
    }
    if quality_snapshot is not None and quality_rows is not None:
        manifest["quality_aggregates"] = {
            "role": "quality_aggregates",
            "sha256": sha256_bytes(quality_snapshot),
            "size_bytes": len(quality_snapshot),
            "rows": len(quality_rows),
        }
    return manifest


def _derive_run_id(manifest: dict[str, Any], structured_plan: dict[str, Any]) -> str:
    return canonical_digest(
        {
            "manifest": manifest,
            "initiative_id": structured_plan["initiative_id"],
            "as_of_date": structured_plan["as_of_date"],
        }
    )[:16]


def _derive_status(analysis: dict[str, Any]) -> str:
    return (
        "insufficient_evidence"
        if analysis["confidence"]["grade"] == "Insufficient"
        else "ready_for_review"
    )


def _derive_privacy() -> dict[str, Any]:
    return {
        "status": "passed",
        "minimum_cohort_size": MIN_COHORT_SIZE,
        "prompt_content": "excluded_by_schema",
        "individual_scoring": "not_implemented",
        "person_level_joins": "not_implemented",
        "differencing_risk": "requires_customer_privacy_review",
    }


def _derive_retention(raw_retention_days: int) -> dict[str, Any]:
    return {
        "raw_retention_days": raw_retention_days,
        "maximum_raw_retention_days": MAX_RAW_RETENTION_DAYS,
        "raw_copies_created": False,
        "source_files_modified": False,
        "derived_aggregates_retained": True,
    }


def _derive_manifest_row_counts(
    observation_roots: dict[str, list[dict[str, Any]]]
) -> dict[str, int]:
    counts = {
        "usage_aggregates": len(observation_roots["usage"]),
        "cycle_time_aggregates": len(observation_roots["cycle_time"]),
        "baseline_plan": 1,
    }
    if "quality" in observation_roots:
        counts["quality_aggregates"] = len(observation_roots["quality"])
    return counts


def _derive_analysis_observation_counts(analysis: dict[str, Any]) -> dict[str, int]:
    coverage = analysis["coverage"]
    comparison = analysis["comparison"]
    quality = analysis["quality"]
    counts = {
        "usage_aggregates": (
            coverage["baseline"]["usage_observations"]
            + coverage["review"]["usage_observations"]
            + (comparison["usage_observations"] if comparison else 0)
        ),
        "cycle_time_aggregates": (
            coverage["baseline"]["cycle_time_observations"]
            + coverage["review"]["cycle_time_observations"]
            + (comparison["cycle_time_observations"] if comparison else 0)
        ),
        "baseline_plan": 1,
    }
    if quality is not None:
        counts["quality_aggregates"] = (
            quality["baseline_observations"] + quality["review_observations"]
        )
    return counts


def _manifest_rows_match_analysis(
    manifest: dict[str, Any],
    observation_roots: dict[str, list[dict[str, Any]]],
    analysis: dict[str, Any],
) -> bool:
    expected = _derive_manifest_row_counts(observation_roots)
    analysis_counts = _derive_analysis_observation_counts(analysis)
    return (
        set(manifest) == set(expected)
        and all(
            manifest[role]["rows"] == row_count
            for role, row_count in expected.items()
        )
        and expected == analysis_counts
    )


def _analysis_plan_from_structured(structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "baseline_periods": copy.deepcopy(structured["baseline_periods"]),
        "review_periods": copy.deepcopy(structured["review_periods"]),
        "thresholds": copy.deepcopy(structured["thresholds"]),
        "known_confounders": copy.deepcopy(structured["known_confounders"]),
        "quality_guardrail": {
            "available": structured["quality_guardrail_available"],
            "measure": structured["quality_guardrail_measure"],
            "maximum_exception_rate_increase": structured[
                "quality_guardrail_maximum_exception_rate_increase"
            ],
        },
        "cohort_roles": copy.deepcopy(structured["cohort_roles"]),
    }


def _derive_analysis_from_roots(
    observation_roots: dict[str, list[dict[str, Any]]],
    structured: dict[str, Any],
) -> dict[str, Any]:
    return _coded_analysis(
        _reportable_analysis(
            analyse_evidence(
                observation_roots["usage"],
                observation_roots["cycle_time"],
                _analysis_plan_from_structured(structured),
                observation_roots.get("quality"),
            )
        )
    )
