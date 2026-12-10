"""Integrity responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Sequence
from .analysis import (
    _decoded_analysis,
)
from .contracts import (
    AUTHORITY_CONTRACT,
    CONFOUNDER_SEVERITIES,
    CONTRACT_VERSION,
    DataValidationError,
    MAX_NARRATOR_SENTENCE_ID_CHARS,
    MAX_RAW_RETENTION_DAYS,
    NARRATOR_ERROR_CODES,
    REVIEWER_REFERENCE_PATTERN,
    RUN_ID_PATTERN,
    SHA256_PATTERN,
    SYSTEM_TEMPLATE_SOURCE,
    TEMPLATE_REGISTRY_VERSION,
)
from .derivations import (
    _derive_analysis_from_roots,
    _derive_privacy,
    _derive_retention,
    _derive_run_id,
    _derive_status,
    _manifest_rows_match_analysis,
)
from .field_registry import (
    FIELD_RULE_REGISTRY_DIGEST,
    FIELD_RULE_REGISTRY_VERSION,
)
from .finance import (
    _valid_financial_values,
)
from .jsonio import (
    canonical_digest,
)
from .schema_checks import (
    _decoded_measurement,
    _valid_analysis,
    _valid_attestation_record,
    _valid_authoritative_record,
    _valid_context,
    _valid_input_manifest,
    _valid_measurement_plan,
    _valid_observation_roots,
)
from .templates import (
    _context_by_id,
    _eligible_narrative_ids,
    _render_template,
)
from .validation import (
    _exact_object,
    _json_integer,
    _safe_identifier,
    _valid_iso_date_text,
    _valid_iso_period_text,
)


def _valid_evidence(value: Any) -> bool:
    fields = {
        "schema_version",
        "run_id",
        "authority_contract",
        "field_rule_registry",
        "input_manifest",
        "observation_roots",
        "structured_plan",
        "customer_context",
        "status",
        "privacy",
        "retention",
        "analysis",
        "financial_values",
        "authoritative_claims",
        "limitations",
        "narrative",
        "review_policy",
    }
    if (
        not _exact_object(value, fields)
        or value["schema_version"] != CONTRACT_VERSION
        or value["authority_contract"] != AUTHORITY_CONTRACT
        or value["field_rule_registry"]
        != {
            "version": FIELD_RULE_REGISTRY_VERSION,
            "digest": FIELD_RULE_REGISTRY_DIGEST,
        }
        or not _valid_input_manifest(value["input_manifest"])
        or not _valid_observation_roots(value["observation_roots"])
        or not isinstance(value["run_id"], str)
        or RUN_ID_PATTERN.fullmatch(value["run_id"]) is None
    ):
        return False
    structured = value["structured_plan"]
    structured_fields = {
        "initiative_id",
        "data_classification",
        "as_of_date",
        "baseline_periods",
        "review_periods",
        "measure",
        "thresholds",
        "interventions",
        "known_confounders",
        "quality_guardrail_available",
        "quality_guardrail_measure",
        "quality_guardrail_maximum_exception_rate_increase",
        "cohort_roles",
        "raw_retention_days",
    }
    if not _exact_object(structured, structured_fields):
        return False
    if ("quality" in value["observation_roots"]) != (
        structured["quality_guardrail_measure"] is not None
    ):
        return False
    if (
        not _safe_identifier(structured["initiative_id"], REVIEWER_REFERENCE_PATTERN)
        or structured["data_classification"]
        not in {"synthetic", "customer_supplied_aggregate"}
        or not _valid_iso_date_text(structured["as_of_date"])
        or not isinstance(structured["quality_guardrail_available"], bool)
        or not _json_integer(structured["raw_retention_days"], 0)
        or structured["raw_retention_days"] > MAX_RAW_RETENTION_DAYS
        or not isinstance(structured["interventions"], list)
        or not isinstance(structured["known_confounders"], list)
    ):
        return False
    if any(
        not _exact_object(item, {"period", "context_id"})
        or not _valid_iso_period_text(item["period"])
        or item["context_id"] != f"intervention.{index}.description"
        for index, item in enumerate(structured["interventions"])
    ):
        return False
    if any(
        not _exact_object(item, {"severity", "status"})
        or item["severity"] not in CONFOUNDER_SEVERITIES
        or item["status"] not in {"documented", "unresolved", "addressed", "closed"}
        for item in structured["known_confounders"]
    ):
        return False
    if not _valid_context(value["customer_context"], structured):
        return False
    try:
        context = _context_by_id(value)
        measurement = _decoded_measurement(structured, context)
    except (KeyError, TypeError):
        return False
    if not _valid_measurement_plan(measurement):
        return False
    decoded = _decoded_analysis(value["analysis"])
    if decoded is None or not _valid_analysis(decoded, measurement):
        return False
    try:
        if value["analysis"] != _derive_analysis_from_roots(
            value["observation_roots"], structured
        ):
            return False
    except (DataValidationError, KeyError, TypeError, ValueError):
        return False
    expected_status = _derive_status(value["analysis"])
    if value["status"] != expected_status:
        return False
    privacy = value["privacy"]
    if privacy != _derive_privacy():
        return False
    retention = value["retention"]
    if retention != _derive_retention(structured["raw_retention_days"]):
        return False
    if not _manifest_rows_match_analysis(
        value["input_manifest"], value["observation_roots"], value["analysis"]
    ):
        return False
    financial = value["financial_values"]
    if not _valid_financial_values(financial):
        return False
    claims = value["authoritative_claims"]
    expected_claim = (
        "claim.no_comparison"
        if decoded["confidence"]["grade"] == "Insufficient"
        else "claim.descriptive_cooccurrence"
    )
    if (
        not isinstance(claims, list)
        or len(claims) != 1
        or not _valid_authoritative_record(
            claims[0], value["analysis"], {expected_claim}
        )
    ):
        return False
    limitations = value["limitations"]
    expected_limitations = {
        "limitation.synthetic_permissions",
        "limitation.time_trends",
        "limitation.differencing",
        "limitation.confounders",
        "limitation.finance_derived"
        if any(
            financial[currency]["derivation"] == "exchange_rate_conversion"
            for currency in ("aud", "usd")
        )
        else "limitation.finance_supplied",
    }
    if not structured["quality_guardrail_available"]:
        expected_limitations.add("limitation.quality_missing")
    if structured["quality_guardrail_measure"] is not None:
        expected_limitations.add("limitation.quality_supplied")
    if structured["cohort_roles"] is not None:
        expected_limitations.add("limitation.comparison_descriptive")
    if (
        not isinstance(limitations, list)
        or {item.get("template_id") for item in limitations}
        != expected_limitations
        or any(
            not _valid_authoritative_record(item, value["analysis"])
            for item in limitations
        )
    ):
        return False
    narrative = value["narrative"]
    if not _exact_object(
        narrative,
        {
            "mode",
            "status",
            "sentence_ids",
            "text",
            "source",
            "registry_version",
            "model_error",
        },
    ):
        return False
    eligible = _eligible_narrative_ids(value["analysis"])
    ids = narrative["sentence_ids"]
    if (
        not isinstance(ids, list)
        or not ids
        or len(ids) > len(eligible)
        or any(
            not isinstance(identifier, str)
            or not identifier
            or len(identifier) > MAX_NARRATOR_SENTENCE_ID_CHARS
            for identifier in ids
        )
        or len(ids) != len(set(ids))
        or not all(identifier in eligible for identifier in ids)
        or narrative["text"]
        != " ".join(_render_template(identifier, value["analysis"]) for identifier in ids)
        or narrative["source"] != SYSTEM_TEMPLATE_SOURCE
        or narrative["registry_version"] != TEMPLATE_REGISTRY_VERSION
    ):
        return False
    state = (narrative["mode"], narrative["status"])
    if state == ("deterministic", "model_not_requested"):
        if ids != eligible or narrative["model_error"] is not None:
            return False
    elif state == ("deterministic", "model_rejected_or_unavailable"):
        if ids != eligible or narrative["model_error"] not in NARRATOR_ERROR_CODES:
            return False
    elif state == ("optional_model", "model_output_accepted"):
        if narrative["model_error"] is not None:
            return False
    else:
        return False
    return value["review_policy"] == {
        "attestation_scope": "complete_structured_pack",
        "customer_assertions_endorsed": False,
        "legal_signature": False,
    }


def _validate_named_cross_field_invariants(pack: dict[str, Any]) -> bool:
    """Execute the ten derivation rule families named by the registry."""
    evidence = pack["evidence"]
    digest = pack["pack_digest"]
    attestations = pack["attestations"]
    if (
        not _valid_evidence(evidence)
        or digest != canonical_digest(evidence)
        or pack["run_id"] != evidence["run_id"]
        or pack["run_id"]
        != _derive_run_id(evidence["input_manifest"], evidence["structured_plan"])
        or any(
            not _valid_attestation_record(record, digest) for record in attestations
        )
        or len({canonical_digest(record) for record in attestations})
        != len(attestations)
    ):
        return False
    if not attestations:
        return "attested_pack_digest" not in pack
    source = copy.deepcopy(pack)
    stored = source.pop("attested_pack_digest", None)
    return (
        isinstance(stored, str)
        and SHA256_PATTERN.fullmatch(stored) is not None
        and stored == canonical_digest(source)
    )


def verify_pack_integrity(pack: Any) -> dict[str, bool]:
    # DL-PKG-07: share registry checks without an import-time cycle.
    from .field_rules import validate_pack_against_registry
    invalid = {
        "schema_valid": False,
        "evidence_digest_valid": False,
        "attestation_digest_valid": False,
        "run_id_valid": False,
        "overall_valid": False,
    }
    if not isinstance(pack, dict):
        return invalid
    base_fields = {
        "schema_version", "run_id", "evidence", "pack_digest", "attestations"
    }
    if set(pack) not in (base_fields, base_fields | {"attested_pack_digest"}):
        return invalid
    try:
        evidence = pack["evidence"]
        digest = pack["pack_digest"]
        attestations = pack["attestations"]
        schema_valid = (
            pack["schema_version"] == CONTRACT_VERSION
            and isinstance(digest, str)
            and SHA256_PATTERN.fullmatch(digest) is not None
            and isinstance(attestations, list)
            and validate_pack_against_registry(pack)
            and _valid_evidence(evidence)
        )
        evidence_valid = digest == canonical_digest(evidence)
        expected_run_id = _derive_run_id(
            evidence["input_manifest"], evidence["structured_plan"]
        )
        run_valid = (
            schema_valid
            and pack["run_id"] == evidence["run_id"] == expected_run_id
        )
        records_valid = (
            schema_valid
            and all(
                _valid_attestation_record(record, digest) for record in attestations
            )
            and len(
                {
                    canonical_digest(record)
                    for record in attestations
                }
            )
            == len(attestations)
        )
        if attestations:
            source = copy.deepcopy(pack)
            stored = source.pop("attested_pack_digest", None)
            attestations_valid = (
                records_valid
                and isinstance(stored, str)
                and SHA256_PATTERN.fullmatch(stored) is not None
                and stored == canonical_digest(source)
            )
        else:
            attestations_valid = records_valid and "attested_pack_digest" not in pack
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return invalid
    return {
        "schema_valid": schema_valid,
        "evidence_digest_valid": evidence_valid,
        "attestation_digest_valid": attestations_valid,
        "run_id_valid": run_valid,
        "overall_valid": schema_valid and evidence_valid and attestations_valid and run_valid,
    }
