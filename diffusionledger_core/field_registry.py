"""Field registry responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import math
import re
from types import MappingProxyType
from collections.abc import Mapping
from typing import Any, Iterable, Sequence
from .contracts import (
    AUTHORITY_CONTRACT,
    CONFOUNDER_SEVERITIES,
    CONTRACT_VERSION,
    CUSTOMER_CONTEXT_SOURCE,
    CUSTOMER_CONTEXT_STATUS,
    MAX_RAW_RETENTION_DAYS,
    MIN_COHORT_SIZE,
    PERCENT_DECIMAL_PLACES,
    RATIO_DECIMAL_PLACES,
    REVIEW_REASON_CODES,
    SYSTEM_TEMPLATE_SOURCE,
    TEMPLATE_REGISTRY_VERSION,
)
from .jsonio import (
    canonical_digest,
)


FIELD_RULE_REGISTRY_VERSION = "2.5.0"


_OBJECT_FIELD_PATTERNS = """
evidence evidence.authority_contract
evidence.authority_contract.structural_text_sources
evidence.field_rule_registry evidence.input_manifest
evidence.input_manifest.* evidence.observation_roots
evidence.observation_roots.usage[] evidence.observation_roots.cycle_time[]
evidence.observation_roots.quality[]
evidence.structured_plan evidence.structured_plan.cohort_roles
evidence.analysis.quality evidence.analysis.comparison
evidence.structured_plan.measure evidence.structured_plan.thresholds
evidence.structured_plan.interventions[]
evidence.structured_plan.known_confounders[]
evidence.customer_context evidence.customer_context.records[]
evidence.privacy evidence.retention evidence.analysis
evidence.analysis.baseline evidence.analysis.baseline.usage
evidence.analysis.baseline.cycle_time evidence.analysis.review
evidence.analysis.review.usage evidence.analysis.review.cycle_time
evidence.analysis.changes evidence.analysis.coverage
evidence.analysis.coverage.baseline evidence.analysis.coverage.review
evidence.analysis.association evidence.analysis.confidence
evidence.financial_values evidence.financial_values.aud
evidence.financial_values.usd evidence.financial_values.exchange_rate
evidence.financial_values.currency_consistency
evidence.authoritative_claims[] evidence.limitations[]
evidence.narrative evidence.review_policy attestations[]
""".split()


_ARRAY_FIELD_PATTERNS = """
attestations evidence.structured_plan.baseline_periods
evidence.observation_roots.usage evidence.observation_roots.cycle_time
evidence.observation_roots.quality
evidence.structured_plan.cohort_roles.adopter
evidence.structured_plan.cohort_roles.comparison
evidence.analysis.comparison.cohort_ids
evidence.structured_plan.review_periods evidence.structured_plan.interventions
evidence.structured_plan.known_confounders evidence.customer_context.records
evidence.analysis.cohort_ids evidence.analysis.confidence.reason_codes
evidence.authoritative_claims evidence.limitations
evidence.narrative.sentence_ids
""".split()


_SCALAR_FIELD_PATTERNS = """
schema_version run_id pack_digest attested_pack_digest
evidence.schema_version evidence.run_id
evidence.authority_contract.contract_version
evidence.authority_contract.template_registry_version
evidence.authority_contract.authoritative_text_source
evidence.authority_contract.customer_context_source
evidence.authority_contract.customer_context_verification
evidence.authority_contract.customer_context_influence
evidence.authority_contract.model_role
evidence.authority_contract.reviewer_scope
evidence.authority_contract.legal_signature
evidence.authority_contract.universal_arbitrary_english_detection
evidence.authority_contract.internal_consistency_scope
evidence.authority_contract.external_authenticity_scope
evidence.authority_contract.coherent_source_rewrite_detection
evidence.authority_contract.structural_text_sources.analysis.cohort_ids
evidence.authority_contract.structural_text_sources.analysis.comparison.cohort_ids
evidence.authority_contract.structural_text_sources.structured_plan.cohort_roles
evidence.authority_contract.structural_text_sources.structured_plan.quality_guardrail_measure
evidence.authority_contract.structural_text_sources.input_manifest.*.role
evidence.authority_contract.structural_text_sources.input_manifest.*.sha256
evidence.authority_contract.structural_text_sources.input_manifest.*.size_bytes
evidence.authority_contract.structural_text_sources.input_manifest.*.rows
evidence.authority_contract.structural_text_sources.structured_plan.initiative_id
evidence.authority_contract.structural_text_sources.structured_plan.periods
evidence.authority_contract.structural_text_sources.structured_plan.status_codes
evidence.field_rule_registry.version evidence.field_rule_registry.digest
evidence.input_manifest.*.role evidence.input_manifest.*.sha256
evidence.input_manifest.*.size_bytes evidence.input_manifest.*.rows
evidence.observation_roots.usage[].period
evidence.observation_roots.usage[].cohort_id
evidence.observation_roots.usage[].cohort_size
evidence.observation_roots.usage[].active_users
evidence.observation_roots.usage[].usage_events
evidence.observation_roots.cycle_time[].period
evidence.observation_roots.cycle_time[].cohort_id
evidence.observation_roots.cycle_time[].cohort_size
evidence.observation_roots.cycle_time[].median_cycle_time_hours
evidence.observation_roots.cycle_time[].completed_items
evidence.observation_roots.quality[].period
evidence.observation_roots.quality[].cohort_id
evidence.observation_roots.quality[].cohort_size
evidence.observation_roots.quality[].assessed_items
evidence.observation_roots.quality[].exception_items
evidence.structured_plan.initiative_id
evidence.structured_plan.data_classification evidence.structured_plan.as_of_date
evidence.structured_plan.baseline_periods[]
evidence.structured_plan.review_periods[]
evidence.structured_plan.measure.field evidence.structured_plan.measure.direction
evidence.structured_plan.measure.unit
evidence.structured_plan.thresholds.minimum_period_coverage_ratio
evidence.structured_plan.thresholds.minimum_completed_items_per_window
evidence.structured_plan.thresholds.minimum_directional_consistency
evidence.structured_plan.thresholds.minimum_absolute_correlation
evidence.structured_plan.interventions[].period
evidence.structured_plan.interventions[].context_id
evidence.structured_plan.known_confounders[].severity
evidence.structured_plan.known_confounders[].status
evidence.structured_plan.quality_guardrail_available
evidence.structured_plan.quality_guardrail_measure
evidence.structured_plan.quality_guardrail_maximum_exception_rate_increase
evidence.structured_plan.cohort_roles.adopter[]
evidence.structured_plan.cohort_roles.comparison[]
evidence.analysis.quality.baseline_observations
evidence.analysis.quality.review_observations
evidence.analysis.quality.baseline_assessed_items
evidence.analysis.quality.review_assessed_items
evidence.analysis.quality.baseline_exception_items
evidence.analysis.quality.review_exception_items
evidence.analysis.quality.baseline_exception_rate
evidence.analysis.quality.review_exception_rate
evidence.analysis.quality.exception_rate_change_percentage_points
evidence.analysis.quality.sufficient
evidence.analysis.quality.within_tolerance
evidence.analysis.comparison.cohort_ids[]
evidence.analysis.comparison.usage_observations
evidence.analysis.comparison.cycle_time_observations
evidence.analysis.comparison.baseline_completed_items
evidence.analysis.comparison.review_completed_items
evidence.analysis.comparison.baseline_median_cycle_time_hours
evidence.analysis.comparison.review_median_cycle_time_hours
evidence.analysis.comparison.cycle_time_percent
evidence.analysis.comparison.review_active_user_rate
evidence.analysis.comparison.difference_in_change_percentage_points
evidence.analysis.comparison.sufficient
evidence.analysis.comparison.adopter_improvement_exceeds_twice_comparison
evidence.structured_plan.raw_retention_days
evidence.customer_context.source evidence.customer_context.verification_status
evidence.customer_context.authoritative evidence.customer_context.influence
evidence.customer_context.records[].id evidence.customer_context.records[].value
evidence.customer_context.records[].source
evidence.customer_context.records[].verification_status
evidence.customer_context.records[].authoritative
evidence.status evidence.privacy.status evidence.privacy.minimum_cohort_size
evidence.privacy.prompt_content evidence.privacy.individual_scoring
evidence.privacy.person_level_joins evidence.privacy.differencing_risk
evidence.retention.raw_retention_days
evidence.retention.maximum_raw_retention_days
evidence.retention.raw_copies_created evidence.retention.source_files_modified
evidence.retention.derived_aggregates_retained
evidence.analysis.cohort_ids[]
evidence.analysis.baseline.usage.active_user_rate
evidence.analysis.baseline.usage.active_users
evidence.analysis.baseline.usage.cohort_exposures
evidence.analysis.baseline.usage.usage_events
evidence.analysis.baseline.usage.events_per_active_user
evidence.analysis.baseline.cycle_time.median_cohort_period_cycle_time_hours
evidence.analysis.baseline.cycle_time.completed_items
evidence.analysis.baseline.cycle_time.cohort_period_observations
evidence.analysis.review.usage.active_user_rate
evidence.analysis.review.usage.active_users
evidence.analysis.review.usage.cohort_exposures
evidence.analysis.review.usage.usage_events
evidence.analysis.review.usage.events_per_active_user
evidence.analysis.review.cycle_time.median_cohort_period_cycle_time_hours
evidence.analysis.review.cycle_time.completed_items
evidence.analysis.review.cycle_time.cohort_period_observations
evidence.analysis.changes.active_user_rate_percent
evidence.analysis.changes.active_user_rate_percentage_points
evidence.analysis.changes.cycle_time_percent
evidence.analysis.coverage.baseline.expected_observations
evidence.analysis.coverage.baseline.usage_observations
evidence.analysis.coverage.baseline.cycle_time_observations
evidence.analysis.coverage.baseline.paired_observations
evidence.analysis.coverage.baseline.paired_ratio
evidence.analysis.coverage.review.expected_observations
evidence.analysis.coverage.review.usage_observations
evidence.analysis.coverage.review.cycle_time_observations
evidence.analysis.coverage.review.paired_observations
evidence.analysis.coverage.review.paired_ratio
evidence.analysis.association.review_window_paired_observations
evidence.analysis.association.exploratory_review_window_correlation
evidence.analysis.association.correlation_used_for_confidence
evidence.analysis.association.exploratory_threshold_met
evidence.analysis.association.directional_consistency
evidence.analysis.association.baseline_cycle_time_slope_hours_per_period
evidence.analysis.association.review_cycle_time_slope_hours_per_period
evidence.analysis.association.slope_change_hours_per_period
evidence.analysis.association.review_cycle_time_slope_tolerance_hours_per_period
evidence.analysis.association.review_cycle_time_trend_rising
evidence.analysis.association.projected_review_cycle_time_hours
evidence.analysis.association.review_deviation_from_projection_hours
evidence.analysis.association.projection_tolerance_hours
evidence.analysis.association.review_beyond_baseline_trend
evidence.analysis.association.pre_existing_favourable_cycle_time_trend
evidence.analysis.association.interpretation_code
evidence.analysis.confidence.grade
evidence.analysis.confidence.reason_codes[]
evidence.analysis.confidence.claim_ceiling_id
evidence.analysis.confidence.recommended_action_id
evidence.analysis.comparative_metrics_suppressed
evidence.financial_values.aud.amount evidence.financial_values.aud.source
evidence.financial_values.aud.derivation evidence.financial_values.usd.amount
evidence.financial_values.usd.source evidence.financial_values.usd.derivation
evidence.financial_values.exchange_rate.usd_per_aud
evidence.financial_values.exchange_rate.as_of_date
evidence.financial_values.exchange_rate.source
evidence.financial_values.currency_consistency.implied_usd_per_aud
evidence.financial_values.currency_consistency.declared_usd_per_aud
evidence.financial_values.currency_consistency.within_two_percent
evidence.financial_values.verified_by_system
evidence.authoritative_claims[].template_id
evidence.authoritative_claims[].text evidence.authoritative_claims[].source
evidence.authoritative_claims[].registry_version
evidence.limitations[].template_id evidence.limitations[].text
evidence.limitations[].source evidence.limitations[].registry_version
evidence.narrative.mode evidence.narrative.status
evidence.narrative.sentence_ids[] evidence.narrative.text
evidence.narrative.source evidence.narrative.registry_version
evidence.narrative.model_error
evidence.review_policy.attestation_scope
evidence.review_policy.customer_assertions_endorsed
evidence.review_policy.legal_signature
attestations[].reviewer_role attestations[].reviewer_reference
attestations[].decision attestations[].review_date
attestations[].reason_code attestations[].evidence_digest
""".split()


_INTEGER_FIELD_PATTERNS = {
    pattern
    for pattern in _SCALAR_FIELD_PATTERNS
    if pattern.endswith(
        (
            ".rows",
            ".size_bytes",
            ".raw_retention_days",
            ".minimum_cohort_size",
            ".active_users",
            ".cohort_exposures",
            ".usage_events",
            ".completed_items",
            ".cohort_period_observations",
            ".expected_observations",
            ".usage_observations",
            ".cycle_time_observations",
            ".paired_observations",
            ".review_window_paired_observations",
            ".minimum_completed_items_per_window",
        )
    )
}


_INTEGER_FIELD_PATTERNS.add("evidence.retention.maximum_raw_retention_days")


_INTEGER_FIELD_PATTERNS.update(
    {
        "evidence.observation_roots.usage[].cohort_size",
        "evidence.observation_roots.cycle_time[].cohort_size",
        "evidence.observation_roots.quality[].cohort_size",
        "evidence.observation_roots.quality[].assessed_items",
        "evidence.observation_roots.quality[].exception_items",
        "evidence.analysis.quality.baseline_observations",
        "evidence.analysis.quality.review_observations",
        "evidence.analysis.quality.baseline_assessed_items",
        "evidence.analysis.quality.review_assessed_items",
        "evidence.analysis.quality.baseline_exception_items",
        "evidence.analysis.quality.review_exception_items",
        "evidence.analysis.comparison.baseline_completed_items",
        "evidence.analysis.comparison.review_completed_items",
    }
)


_INTEGER_FIELD_PATTERNS.discard(
    "evidence.authority_contract.structural_text_sources.input_manifest.*.size_bytes"
)


_INTEGER_FIELD_PATTERNS.discard(
    "evidence.authority_contract.structural_text_sources.input_manifest.*.rows"
)


_BOOLEAN_FIELD_PATTERNS = {
    pattern
    for pattern in _SCALAR_FIELD_PATTERNS
    if pattern.endswith(
        (
            ".legal_signature",
            ".universal_arbitrary_english_detection",
            ".coherent_source_rewrite_detection",
            ".quality_guardrail_available",
            ".authoritative",
            ".raw_copies_created",
            ".source_files_modified",
            ".derived_aggregates_retained",
            ".correlation_used_for_confidence",
            ".exploratory_threshold_met",
            ".pre_existing_favourable_cycle_time_trend",
            ".review_beyond_baseline_trend",
            ".review_cycle_time_trend_rising",
            ".comparative_metrics_suppressed",
            ".sufficient",
            ".within_tolerance",
            ".adopter_improvement_exceeds_twice_comparison",
            ".within_two_percent",
            ".verified_by_system",
            ".customer_assertions_endorsed",
        )
    )
}


_NUMBER_FIELD_PATTERNS = {
    pattern
    for pattern in _SCALAR_FIELD_PATTERNS
    if pattern not in _INTEGER_FIELD_PATTERNS
    and pattern not in _BOOLEAN_FIELD_PATTERNS
    and pattern.endswith(
        (
            "_ratio",
            "_correlation",
            "_consistency",
            "_percent",
            "_percentage_points",
            "_rate",
            "_hours",
            "_period",
            ".amount",
            ".usd_per_aud",
        )
    )
}


_NUMBER_FIELD_PATTERNS.update(
    {
        "evidence.analysis.baseline.usage.events_per_active_user",
        "evidence.analysis.review.usage.events_per_active_user",
        "evidence.analysis.changes.active_user_rate_percentage_points",
        "evidence.financial_values.currency_consistency.implied_usd_per_aud",
        "evidence.financial_values.currency_consistency.declared_usd_per_aud",
        "evidence.structured_plan.quality_guardrail_maximum_exception_rate_increase",
    }
)


_NULLABLE_FIELD_PATTERNS = {
    "evidence.analysis.baseline.usage",
    "evidence.analysis.baseline.cycle_time",
    "evidence.analysis.review.usage",
    "evidence.analysis.review.cycle_time",
    "evidence.analysis.association.exploratory_review_window_correlation",
    "evidence.analysis.association.interpretation_code",
    "evidence.analysis.baseline.cycle_time.median_cohort_period_cycle_time_hours",
    "evidence.analysis.review.cycle_time.median_cohort_period_cycle_time_hours",
    "evidence.analysis.changes.active_user_rate_percent",
    "evidence.analysis.changes.active_user_rate_percentage_points",
    "evidence.analysis.changes.cycle_time_percent",
    "evidence.analysis.association.review_window_paired_observations",
    "evidence.analysis.association.exploratory_threshold_met",
    "evidence.analysis.association.directional_consistency",
    "evidence.analysis.association.baseline_cycle_time_slope_hours_per_period",
    "evidence.analysis.association.review_cycle_time_slope_hours_per_period",
    "evidence.analysis.association.slope_change_hours_per_period",
    "evidence.analysis.association.review_cycle_time_slope_tolerance_hours_per_period",
    "evidence.analysis.association.review_cycle_time_trend_rising",
    "evidence.analysis.association.projected_review_cycle_time_hours",
    "evidence.analysis.association.review_deviation_from_projection_hours",
    "evidence.analysis.association.projection_tolerance_hours",
    "evidence.analysis.association.review_beyond_baseline_trend",
    "evidence.analysis.association.pre_existing_favourable_cycle_time_trend",
    "evidence.financial_values.exchange_rate",
    "evidence.financial_values.currency_consistency",
    "evidence.financial_values.currency_consistency.implied_usd_per_aud",
    "evidence.narrative.model_error",
    "evidence.structured_plan.quality_guardrail_measure",
    "evidence.structured_plan.quality_guardrail_maximum_exception_rate_increase",
    "evidence.structured_plan.cohort_roles",
    "evidence.analysis.quality",
    "evidence.analysis.quality.baseline_exception_rate",
    "evidence.analysis.quality.review_exception_rate",
    "evidence.analysis.quality.exception_rate_change_percentage_points",
    "evidence.analysis.quality.within_tolerance",
    "evidence.analysis.comparison",
    "evidence.analysis.comparison.baseline_median_cycle_time_hours",
    "evidence.analysis.comparison.review_median_cycle_time_hours",
    "evidence.analysis.comparison.cycle_time_percent",
    "evidence.analysis.comparison.review_active_user_rate",
    "evidence.analysis.comparison.difference_in_change_percentage_points",
    "evidence.analysis.comparison.adopter_improvement_exceeds_twice_comparison",
}


# The quality observation root exists only when a quality input was supplied.
_OPTIONAL_FIELD_PATTERNS: set[str] = {"evidence.observation_roots.quality"}


_FIELD_ENUMS = {
    "schema_version": (CONTRACT_VERSION,),
    "evidence.schema_version": (CONTRACT_VERSION,),
    "evidence.authority_contract.contract_version": (CONTRACT_VERSION,),
    "evidence.authority_contract.template_registry_version": (
        TEMPLATE_REGISTRY_VERSION,
    ),
    "evidence.field_rule_registry.version": (FIELD_RULE_REGISTRY_VERSION,),
    "evidence.input_manifest.*.role": (
        "usage_aggregates",
        "cycle_time_aggregates",
        "baseline_plan",
        "quality_aggregates",
    ),
    "evidence.structured_plan.data_classification": (
        "synthetic",
        "customer_supplied_aggregate",
    ),
    "evidence.structured_plan.measure.field": ("median_cycle_time_hours",),
    "evidence.structured_plan.measure.direction": ("lower",),
    "evidence.structured_plan.measure.unit": ("hours",),
    "evidence.structured_plan.known_confounders[].severity": tuple(
        sorted(CONFOUNDER_SEVERITIES)
    ),
    "evidence.structured_plan.known_confounders[].status": (
        "documented",
        "unresolved",
        "addressed",
        "closed",
    ),
    "evidence.status": ("ready_for_review", "insufficient_evidence"),
    "evidence.privacy.status": ("passed",),
    "evidence.customer_context.source": (CUSTOMER_CONTEXT_SOURCE,),
    "evidence.customer_context.verification_status": (CUSTOMER_CONTEXT_STATUS,),
    "evidence.customer_context.records[].source": (CUSTOMER_CONTEXT_SOURCE,),
    "evidence.customer_context.records[].verification_status": (
        CUSTOMER_CONTEXT_STATUS,
    ),
    "evidence.analysis.confidence.grade": ("High", "Moderate", "Low", "Insufficient"),
    "evidence.authoritative_claims[].source": (SYSTEM_TEMPLATE_SOURCE,),
    "evidence.limitations[].source": (SYSTEM_TEMPLATE_SOURCE,),
    "evidence.narrative.source": (SYSTEM_TEMPLATE_SOURCE,),
    "evidence.narrative.mode": ("deterministic", "optional_model"),
    "evidence.narrative.status": (
        "model_not_requested",
        "model_rejected_or_unavailable",
        "model_output_accepted",
    ),
    "evidence.authoritative_claims[].registry_version": (TEMPLATE_REGISTRY_VERSION,),
    "evidence.limitations[].registry_version": (TEMPLATE_REGISTRY_VERSION,),
    "evidence.narrative.registry_version": (TEMPLATE_REGISTRY_VERSION,),
    "evidence.financial_values.aud.source": (
        CUSTOMER_CONTEXT_SOURCE,
        SYSTEM_TEMPLATE_SOURCE,
    ),
    "evidence.financial_values.usd.source": (
        CUSTOMER_CONTEXT_SOURCE,
        SYSTEM_TEMPLATE_SOURCE,
    ),
    "evidence.financial_values.aud.derivation": (
        "supplied_value",
        "exchange_rate_conversion",
    ),
    "evidence.financial_values.usd.derivation": (
        "supplied_value",
        "exchange_rate_conversion",
    ),
    "attestations[].reviewer_role": (
        "business_owner",
        "finance_reviewer",
        "privacy_reviewer",
    ),
    "attestations[].decision": ("accept", "reject", "revise"),
    "attestations[].reason_code": tuple(sorted(REVIEW_REASON_CODES)),
}


_FIELD_FIXED_VALUES = {
    "schema_version": CONTRACT_VERSION,
    "evidence.schema_version": CONTRACT_VERSION,
    "evidence.authority_contract.contract_version": CONTRACT_VERSION,
    "evidence.authority_contract.template_registry_version": TEMPLATE_REGISTRY_VERSION,
    "evidence.field_rule_registry.version": FIELD_RULE_REGISTRY_VERSION,
    "evidence.customer_context.source": CUSTOMER_CONTEXT_SOURCE,
    "evidence.customer_context.verification_status": CUSTOMER_CONTEXT_STATUS,
    "evidence.customer_context.authoritative": False,
    "evidence.customer_context.influence": "excluded_from_calculations_grades_and_claims",
    "evidence.customer_context.records[].source": CUSTOMER_CONTEXT_SOURCE,
    "evidence.customer_context.records[].verification_status": CUSTOMER_CONTEXT_STATUS,
    "evidence.customer_context.records[].authoritative": False,
    "evidence.privacy.status": "passed",
    "evidence.privacy.minimum_cohort_size": MIN_COHORT_SIZE,
    "evidence.privacy.prompt_content": "excluded_by_schema",
    "evidence.privacy.individual_scoring": "not_implemented",
    "evidence.privacy.person_level_joins": "not_implemented",
    "evidence.privacy.differencing_risk": "requires_customer_privacy_review",
    "evidence.retention.maximum_raw_retention_days": MAX_RAW_RETENTION_DAYS,
    "evidence.retention.raw_copies_created": False,
    "evidence.retention.source_files_modified": False,
    "evidence.retention.derived_aggregates_retained": True,
    "evidence.financial_values.verified_by_system": False,
    "evidence.review_policy.attestation_scope": "complete_structured_pack",
    "evidence.review_policy.customer_assertions_endorsed": False,
    "evidence.review_policy.legal_signature": False,
}


for _authority_key, _authority_value in AUTHORITY_CONTRACT.items():
    if not isinstance(_authority_value, dict):
        _FIELD_FIXED_VALUES[f"evidence.authority_contract.{_authority_key}"] = (
            _authority_value
        )


def _field_presence_condition(pattern: str) -> str:
    if pattern == "attested_pack_digest":
        return "attestations_nonempty"
    nullable_ancestors = tuple(
        candidate + "."
        for candidate in _NULLABLE_FIELD_PATTERNS
        if candidate in _OBJECT_FIELD_PATTERNS
    )
    if pattern.startswith(nullable_ancestors):
        return "parent_object_present"
    if "[]" in pattern or "*" in pattern:
        return "parent_collection_member_present"
    return "always"


def _field_cardinality(pattern: str) -> str:
    if pattern not in _ARRAY_FIELD_PATTERNS:
        return "one_per_parent_when_present" if "[]" in pattern or "*" in pattern else "exactly_one_when_present"
    if pattern == "attestations":
        return "zero_or_more_unique"
    if pattern == "evidence.authoritative_claims":
        return "exactly_one_unique"
    return "one_or_more_unique"


def _field_local_shape(pattern: str, data_types: tuple[str, ...]) -> str:
    if "object" in data_types:
        return "closed_json_object"
    if "array" in data_types:
        return "canonical_unique_array"
    if pattern.startswith("evidence.authority_contract.structural_text_sources."):
        return "nonempty_string"
    if pattern.endswith((".as_of_date", ".review_date")):
        return "iso_date"
    if pattern.endswith((".period", ".periods[]")):
        return "iso_period"
    if pattern.endswith((".sha256", ".digest", "_digest")) or pattern == "pack_digest":
        return "sha256"
    if pattern in {"run_id", "evidence.run_id"}:
        return "run_id"
    if "string" in data_types:
        return "nonempty_string"
    return "canonical_scalar"


def _field_authority(pattern: str) -> str:
    if pattern == "attestations":
        return "reviewer_record"
    if pattern.startswith("attestations[]"):
        return (
            "digest/integrity"
            if pattern.endswith(".evidence_digest")
            else "reviewer_record"
        )
    if pattern in {"pack_digest", "attested_pack_digest"} or pattern.endswith(
        (".sha256", ".digest")
    ):
        return "digest/integrity"
    if pattern == "evidence.structured_plan.interventions[].context_id":
        return "system_derived"
    if pattern.startswith("evidence.customer_context") or pattern.startswith(
        "evidence.structured_plan"
    ):
        return "customer_context"
    if pattern.startswith("evidence.input_manifest"):
        return (
            "system_template"
            if pattern.endswith(".role")
            else "source_root"
        )
    if pattern.startswith("evidence.observation_roots"):
        return "source_root"
    if pattern.startswith(
        ("evidence.authoritative_claims", "evidence.limitations", "evidence.narrative")
    ):
        return "system_template"
    if pattern.startswith(
        (
            "evidence.authority_contract",
            "evidence.privacy",
            "evidence.retention",
            "evidence.review_policy",
        )
    ):
        return "system_template"
    return "system_derived"


def _field_rule_id(pattern: str, authority: str) -> str:
    if pattern.endswith(".rows"):
        return "manifest_observation_count_binding"
    if pattern.startswith("evidence.analysis"):
        return "analysis_canonical_derivation"
    if pattern.startswith("evidence.financial_values"):
        return "financial_canonical_derivation"
    if pattern.startswith("evidence.customer_context"):
        return "customer_context_exact_projection"
    if pattern.startswith("evidence.structured_plan"):
        return "customer_plan_exact_projection"
    if authority == "system_template":
        return "closed_world_template_exactness"
    if authority == "digest/integrity":
        return "canonical_digest_binding"
    if authority == "reviewer_record":
        return "reviewer_record_binding"
    if authority == "source_root":
        return "source_root_shape_and_bounds"
    return "pack_identity_derivation"


def _field_data_type(pattern: str) -> tuple[str, ...]:
    if pattern in _OBJECT_FIELD_PATTERNS:
        result = ("object",)
    elif pattern in _ARRAY_FIELD_PATTERNS:
        result = ("array",)
    elif pattern in _INTEGER_FIELD_PATTERNS:
        result = ("integer",)
    elif pattern in _BOOLEAN_FIELD_PATTERNS:
        result = ("boolean",)
    elif pattern in _NUMBER_FIELD_PATTERNS:
        result = ("number",)
    else:
        result = ("string",)
    return result + (("null",) if pattern in _NULLABLE_FIELD_PATTERNS else ())


def _registry_rule(pattern: str) -> dict[str, Any]:
    authority = _field_authority(pattern)
    data_types = _field_data_type(pattern)
    external = authority in {
        "source_root",
        "customer_context",
        "reviewer_record",
        "system_derived",
    }
    precision = None
    if pattern in _NUMBER_FIELD_PATTERNS:
        precision = RATIO_DECIMAL_PLACES
    if "number" in data_types and pattern.endswith(("_percent", "_percentage_points")):
        precision = PERCENT_DECIMAL_PLACES
    elif "number" in data_types and pattern.endswith(".amount"):
        precision = 2
    elif "number" in data_types and pattern.endswith(
        (".usd_per_aud", "implied_usd_per_aud", "declared_usd_per_aud")
    ):
        precision = 6
    if authority == "source_root":
        precision = None
    bounds = None
    if pattern in _INTEGER_FIELD_PATTERNS:
        bounds = (0, None)
    elif "number" in data_types and pattern.endswith(
        (
            "_ratio",
            "_rate",
            "_consistency",
            ".amount",
            ".usd_per_aud",
            "implied_usd_per_aud",
            "declared_usd_per_aud",
            "events_per_active_user",
            "median_cohort_period_cycle_time_hours",
        )
    ):
        bounds = (0, 1) if pattern.endswith(("_ratio", "_rate", "_consistency")) else (0, None)
    presence_condition = _field_presence_condition(pattern)
    inclusive_minimum = not pattern.endswith(
        (
            ".usd_per_aud",
            "median_cohort_period_cycle_time_hours",
        )
    )
    return {
        "path_pattern": pattern,
        "authority_class": authority,
        "data_types": data_types,
        "presence": (
            "conditional"
            if presence_condition != "always"
            else "optional"
            if pattern in _OPTIONAL_FIELD_PATTERNS
            else "required"
        ),
        "presence_condition": presence_condition,
        "cardinality": _field_cardinality(pattern),
        "bounds": bounds,
        "bounds_inclusive": (
            (inclusive_minimum, True) if bounds is not None else None
        ),
        "enum": _FIELD_ENUMS.get(pattern),
        "fixed_value": _FIELD_FIXED_VALUES.get(pattern),
        "fixed": pattern in _FIELD_FIXED_VALUES,
        "canonical_precision": precision,
        "local_shape": _field_local_shape(pattern, data_types),
        "source_of_truth_paths": (
            ("external:original_input_bytes",)
            if authority == "source_root"
            else ("external:customer_plan",)
            if authority == "customer_context"
            else ("external:reviewer_decision",)
            if authority == "reviewer_record"
            else ("pack:declared_roots", "code:canonical_derivation")
            if authority == "system_derived"
            else ("code:canonical_derivation",)
        ),
        "derivation_rule_id": _field_rule_id(pattern, authority),
        "attacker_rehash_expectation": (
            "coherent_rewrite_may_pass_internal_checks"
            if authority in {"source_root", "customer_context", "reviewer_record"}
            else "mutation_rejected_after_rehash_coherent_root_rewrite_may_pass"
            if authority == "system_derived"
            else "mutation_rejected_after_attacker_rehash"
            if authority == "system_template"
            else "partial_tamper_rejected_coherent_rehash_is_not_authenticity"
        ),
        "external_inputs_required_for_authenticity": external,
        "external_signature_required_for_authenticity": authority
        == "reviewer_record",
    }


_FIELD_RULE_METADATA_KEYS = {
    "path_pattern",
    "authority_class",
    "data_types",
    "presence",
    "presence_condition",
    "cardinality",
    "bounds",
    "bounds_inclusive",
    "enum",
    "fixed_value",
    "fixed",
    "canonical_precision",
    "local_shape",
    "source_of_truth_paths",
    "derivation_rule_id",
    "attacker_rehash_expectation",
    "external_inputs_required_for_authenticity",
    "external_signature_required_for_authenticity",
}


_FIELD_RULE_DATA_TYPES = {
    "null",
    "boolean",
    "integer",
    "number",
    "string",
    "array",
    "object",
}


_FIELD_RULE_AUTHORITIES = {
    "source_root",
    "customer_context",
    "system_derived",
    "system_template",
    "digest/integrity",
    "reviewer_record",
}


_FIELD_RULE_PRESENCE_CONDITIONS = {
    "always",
    "attestations_nonempty",
    "parent_object_present",
    "parent_collection_member_present",
}


_FIELD_RULE_CARDINALITIES = {
    "exactly_one_when_present",
    "one_per_parent_when_present",
    "zero_or_more_unique",
    "one_or_more_unique",
    "exactly_one_unique",
}


_FIELD_RULE_LOCAL_SHAPES = {
    "canonical_scalar",
    "canonical_unique_array",
    "closed_json_object",
    "iso_date",
    "iso_period",
    "sha256",
    "run_id",
    "nonempty_string",
}


_FIELD_RULE_DERIVATIONS = {
    "analysis_canonical_derivation",
    "canonical_digest_binding",
    "closed_world_template_exactness",
    "customer_context_exact_projection",
    "customer_plan_exact_projection",
    "financial_canonical_derivation",
    "manifest_observation_count_binding",
    "pack_identity_derivation",
    "reviewer_record_binding",
    "source_root_shape_and_bounds",
}


_FIELD_RULE_SOURCE_PATHS = {
    "source_root": ("external:original_input_bytes",),
    "customer_context": ("external:customer_plan",),
    "reviewer_record": ("external:reviewer_decision",),
    "system_derived": ("pack:declared_roots", "code:canonical_derivation"),
    "system_template": ("code:canonical_derivation",),
    "digest/integrity": ("code:canonical_derivation",),
}


_FIELD_RULE_REHASH_EXPECTATIONS = {
    "source_root": "coherent_rewrite_may_pass_internal_checks",
    "customer_context": "coherent_rewrite_may_pass_internal_checks",
    "reviewer_record": "coherent_rewrite_may_pass_internal_checks",
    "system_derived": (
        "mutation_rejected_after_rehash_coherent_root_rewrite_may_pass"
    ),
    "system_template": "mutation_rejected_after_attacker_rehash",
    "digest/integrity": (
        "partial_tamper_rejected_coherent_rehash_is_not_authenticity"
    ),
}


_FIELD_PATH_PATTERN = re.compile(
    r"(?:[A-Za-z_][A-Za-z0-9_]*(?:\[\])?|\*)"
    r"(?:\.(?:[A-Za-z_][A-Za-z0-9_]*(?:\[\])?|\*))*\Z"
)


def _registry_value_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unsupported"


def validate_field_rule_registry_definition(rules: Any) -> bool:
    """Reject malformed or type-incompatible field-rule metadata."""
    if not isinstance(rules, (list, tuple)) or not rules:
        raise ValueError("field-rule registry must be a non-empty sequence")

    patterns: list[str] = []
    unique_cardinalities = {
        "zero_or_more_unique",
        "one_or_more_unique",
        "exactly_one_unique",
    }
    for index, rule in enumerate(rules):
        label = f"field-rule registry entry {index}"
        if not isinstance(rule, Mapping):
            raise ValueError(f"{label} must be an object")
        keys = set(rule)
        if keys != _FIELD_RULE_METADATA_KEYS:
            unsupported = sorted(
                (repr(key) for key in keys - _FIELD_RULE_METADATA_KEYS)
            )
            missing = sorted(_FIELD_RULE_METADATA_KEYS - keys)
            detail = (
                f"unsupported metadata {unsupported}"
                if unsupported
                else f"missing metadata {missing}"
            )
            raise ValueError(f"{label} has {detail}")

        pattern = rule["path_pattern"]
        if not isinstance(pattern, str) or _FIELD_PATH_PATTERN.fullmatch(pattern) is None:
            raise ValueError(f"{label} has malformed path_pattern")
        patterns.append(pattern)

        data_types = rule["data_types"]
        if (
            not isinstance(data_types, (list, tuple))
            or not data_types
            or any(not isinstance(type_name, str) for type_name in data_types)
            or any(type_name not in _FIELD_RULE_DATA_TYPES for type_name in data_types)
            or len(data_types) != len(set(data_types))
        ):
            raise ValueError(f"{pattern} has malformed data_types")
        non_null_types = set(data_types) - {"null"}
        if not non_null_types or (
            len(non_null_types) > 1
            and not non_null_types <= {"integer", "number"}
        ):
            raise ValueError(f"{pattern} has incompatible data_types")

        authority = rule["authority_class"]
        if not isinstance(authority, str) or authority not in _FIELD_RULE_AUTHORITIES:
            raise ValueError(f"{pattern} has malformed authority_class")
        presence = rule["presence"]
        condition = rule["presence_condition"]
        if not isinstance(presence, str) or presence not in {
            "required",
            "optional",
            "conditional",
        }:
            raise ValueError(f"{pattern} has malformed presence")
        if (
            not isinstance(condition, str)
            or condition not in _FIELD_RULE_PRESENCE_CONDITIONS
        ):
            raise ValueError(f"{pattern} has malformed presence_condition")
        if (presence == "conditional") != (condition != "always"):
            raise ValueError(f"{pattern} has incompatible presence metadata")

        cardinality = rule["cardinality"]
        if (
            not isinstance(cardinality, str)
            or cardinality not in _FIELD_RULE_CARDINALITIES
        ):
            raise ValueError(f"{pattern} has malformed cardinality")
        is_array = "array" in non_null_types
        if (cardinality in unique_cardinalities) != is_array:
            raise ValueError(f"{pattern} has type-incompatible cardinality")
        expected_scalar_cardinality = (
            "one_per_parent_when_present"
            if "[]" in pattern or "*" in pattern
            else "exactly_one_when_present"
        )
        if not is_array and cardinality != expected_scalar_cardinality:
            raise ValueError(f"{pattern} has incompatible scalar cardinality")

        bounds = rule["bounds"]
        bounds_inclusive = rule["bounds_inclusive"]
        has_numeric_type = bool(non_null_types & {"integer", "number"})
        if bounds is None:
            if bounds_inclusive is not None:
                raise ValueError(f"{pattern} declares inclusivity without bounds")
        else:
            if not has_numeric_type or not non_null_types <= {"integer", "number"}:
                raise ValueError(f"{pattern} has type-incompatible bounds")
            if (
                not isinstance(bounds, (list, tuple))
                or len(bounds) != 2
                or all(bound is None for bound in bounds)
                or any(
                    bound is not None
                    and (
                        isinstance(bound, bool)
                        or not isinstance(bound, (int, float))
                        or not math.isfinite(bound)
                    )
                    for bound in bounds
                )
            ):
                raise ValueError(f"{pattern} has malformed bounds")
            if (
                non_null_types == {"integer"}
                and any(
                    bound is not None and not isinstance(bound, int)
                    for bound in bounds
                )
            ):
                raise ValueError(f"{pattern} has non-integer integer bounds")
            if (
                not isinstance(bounds_inclusive, (list, tuple))
                or len(bounds_inclusive) != 2
                or any(type(flag) is not bool for flag in bounds_inclusive)
            ):
                raise ValueError(f"{pattern} has malformed bounds_inclusive")
            lower, upper = bounds
            if lower is not None and upper is not None and (
                lower > upper
                or (
                    lower == upper
                    and not all(bounds_inclusive)
                )
            ):
                raise ValueError(f"{pattern} has empty or reversed bounds")

        precision = rule["canonical_precision"]
        if precision is not None and (
            type(precision) is not int
            or precision < 0
            or "number" not in non_null_types
            or not non_null_types <= {"integer", "number"}
        ):
            raise ValueError(f"{pattern} has type-incompatible canonical_precision")

        enum = rule["enum"]
        if enum is not None:
            if not isinstance(enum, (list, tuple)) or not enum:
                raise ValueError(f"{pattern} has malformed enum")
            try:
                fingerprints = [canonical_digest(item) for item in enum]
            except (TypeError, ValueError):
                raise ValueError(f"{pattern} has malformed enum") from None
            if len(fingerprints) != len(set(fingerprints)) or any(
                _registry_value_type(item) not in data_types for item in enum
            ):
                raise ValueError(f"{pattern} has type-incompatible enum")

        fixed = rule["fixed"]
        if type(fixed) is not bool:
            raise ValueError(f"{pattern} has malformed fixed metadata")
        fixed_value = rule["fixed_value"]
        if fixed and _registry_value_type(fixed_value) not in data_types:
            raise ValueError(f"{pattern} has type-incompatible fixed_value")
        if fixed and enum is not None and fixed_value not in enum:
            raise ValueError(f"{pattern} has fixed_value outside enum")
        if not fixed and fixed_value is not None:
            raise ValueError(f"{pattern} has undeclared fixed_value")

        shape = rule["local_shape"]
        if not isinstance(shape, str) or shape not in _FIELD_RULE_LOCAL_SHAPES:
            raise ValueError(f"{pattern} has malformed local_shape")
        if (
            (shape == "canonical_unique_array") != is_array
            or (shape == "closed_json_object") != ("object" in non_null_types)
            or (
                shape
                in {
                    "iso_date",
                    "iso_period",
                    "sha256",
                    "run_id",
                    "nonempty_string",
                }
                and "string" not in non_null_types
            )
            or (
                shape == "canonical_scalar"
                and bool(non_null_types & {"array", "object"})
            )
        ):
            raise ValueError(f"{pattern} has type-incompatible local_shape")

        source_paths = rule["source_of_truth_paths"]
        if (
            not isinstance(source_paths, (list, tuple))
            or not source_paths
            or any(not isinstance(path, str) for path in source_paths)
            or tuple(source_paths) != _FIELD_RULE_SOURCE_PATHS[authority]
        ):
            raise ValueError(f"{pattern} has malformed source_of_truth_paths")
        derivation = rule["derivation_rule_id"]
        if (
            not isinstance(derivation, str)
            or derivation not in _FIELD_RULE_DERIVATIONS
        ):
            raise ValueError(f"{pattern} has unsupported derivation_rule_id")
        if (
            rule["attacker_rehash_expectation"]
            != _FIELD_RULE_REHASH_EXPECTATIONS[authority]
        ):
            raise ValueError(f"{pattern} has malformed attacker_rehash_expectation")
        if type(rule["external_inputs_required_for_authenticity"]) is not bool:
            raise ValueError(f"{pattern} has malformed authenticity metadata")
        if (
            rule["external_inputs_required_for_authenticity"]
            != (authority in {
                "source_root",
                "customer_context",
                "reviewer_record",
                "system_derived",
            })
        ):
            raise ValueError(f"{pattern} has incompatible authenticity metadata")
        if (
            type(rule["external_signature_required_for_authenticity"]) is not bool
            or rule["external_signature_required_for_authenticity"]
            != (authority == "reviewer_record")
        ):
            raise ValueError(f"{pattern} has incompatible signature metadata")

    if len(patterns) != len(set(patterns)):
        raise ValueError("field-rule registry has duplicate path patterns")
    for index, left in enumerate(patterns):
        left_parts = left.split(".")
        for right in patterns[index + 1 :]:
            right_parts = right.split(".")
            if len(left_parts) == len(right_parts) and all(
                a == b or a == "*" or b == "*"
                for a, b in zip(left_parts, right_parts)
            ):
                raise ValueError(
                    f"field-rule registry has overlapping patterns: {left}, {right}"
                )
    return True


_FIELD_RULE_PLAIN = tuple(
    _registry_rule(pattern)
    for pattern in dict.fromkeys(
        _OBJECT_FIELD_PATTERNS
        + _ARRAY_FIELD_PATTERNS
        + _SCALAR_FIELD_PATTERNS
    )
)


validate_field_rule_registry_definition(_FIELD_RULE_PLAIN)


FIELD_RULE_REGISTRY_DIGEST = canonical_digest(list(_FIELD_RULE_PLAIN))


_FIELD_RULE_REGISTRY = tuple(
    MappingProxyType(
        {
            key: tuple(value) if isinstance(value, tuple) else value
            for key, value in rule.items()
        }
    )
    for rule in _FIELD_RULE_PLAIN
)


def get_field_rule_registry() -> tuple[MappingProxyType, ...]:
    """Return the immutable, code-owned field-rule registry."""
    return _FIELD_RULE_REGISTRY


def _normalise_emitted_path(path: str) -> str:
    return re.sub(r"\[\d+\]", "[]", path)


def _field_pattern_matches(pattern: str, path: str) -> bool:
    pattern_parts = pattern.split(".")
    path_parts = _normalise_emitted_path(path).split(".")
    return len(pattern_parts) == len(path_parts) and all(
        expected == "*" or expected == actual
        for expected, actual in zip(pattern_parts, path_parts)
    )


def resolve_field_rules(path: str) -> tuple[MappingProxyType, ...]:
    return tuple(
        rule
        for rule in _FIELD_RULE_REGISTRY
        if _field_pattern_matches(rule["path_pattern"], path)
    )


def resolve_field_rule(path: str) -> MappingProxyType | None:
    matches = resolve_field_rules(path)
    return matches[0] if len(matches) == 1 else None


def enumerate_emitted_paths(pack: Any) -> tuple[str, ...]:
    paths: list[str] = []

    def visit(value: Any, path: str) -> None:
        if path:
            paths.append(path)
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")

    visit(pack, "")
    return tuple(paths)


def field_rule_coverage(pack: Any) -> dict[str, Any]:
    uncovered: list[str] = []
    ambiguous: list[str] = []
    resolved: dict[str, str] = {}
    for path in enumerate_emitted_paths(pack):
        matches = resolve_field_rules(path)
        if not matches:
            uncovered.append(path)
        elif len(matches) > 1:
            ambiguous.append(path)
        else:
            resolved[path] = matches[0]["path_pattern"]
    return {
        "registry_version": FIELD_RULE_REGISTRY_VERSION,
        "registry_digest": FIELD_RULE_REGISTRY_DIGEST,
        "emitted_path_count": len(resolved) + len(uncovered) + len(ambiguous),
        "resolved": MappingProxyType(resolved),
        "uncovered": tuple(uncovered),
        "ambiguous": tuple(ambiguous),
        "rule_ids": tuple(
            sorted({rule["derivation_rule_id"] for rule in _FIELD_RULE_REGISTRY})
        ),
        "valid": not uncovered and not ambiguous,
    }
