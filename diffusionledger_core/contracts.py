"""Contracts responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import re


MIN_COHORT_SIZE = 10


MAX_RAW_RETENTION_DAYS = 90


MAX_AGGREGATE_INPUT_BYTES = 64 * 1024 * 1024


MAX_PLAN_INPUT_BYTES = 2 * 1024 * 1024


MAX_EVIDENCE_PACK_BYTES = 32 * 1024 * 1024


MAX_JSON_NESTING_DEPTH = 128


MAX_JSON_INTEGER_DIGITS = 256


MAX_NARRATOR_COMMAND_CHARS = 4096


MAX_NARRATOR_STDIN_BYTES = 64 * 1024


MAX_NARRATOR_STDOUT_BYTES = 64 * 1024


MAX_NARRATOR_STDERR_BYTES = 64 * 1024


MAX_NARRATOR_SENTENCE_ID_CHARS = 100


NARRATOR_TIMEOUT_SECONDS = 45


RATIO_DECIMAL_PLACES = 4


PERCENT_DECIMAL_PLACES = 2


USAGE_COLUMNS = (
    "period",
    "cohort_id",
    "cohort_size",
    "active_users",
    "usage_events",
)


CYCLE_TIME_COLUMNS = (
    "period",
    "cohort_id",
    "cohort_size",
    "completed_items",
    "median_cycle_time_hours",
)


QUALITY_COLUMNS = (
    "period",
    "cohort_id",
    "cohort_size",
    "assessed_items",
    "exception_items",
)


QUALITY_MEASURES = ("rework_rate", "defect_rate")


# A comparison supports a High grade only when the comparison cohorts' change
# is under this share of the adopter cohorts' favourable change. Half is a
# design assumption chosen so that week to week noise cannot satisfy it.
COMPARISON_SHARE_LIMIT = 0.5


PROHIBITED_COLUMN_NAMES = {
    "prompt",
    "prompt_text",
    "prompt_content",
    "message",
    "message_text",
    "chat_content",
    "employee_id",
    "person_id",
    "user_id",
    "email",
    "email_address",
    "upn",
    "alias",
    "device_id",
    "ip_address",
    "individual_score",
    "performance_score",
}


NUMBER_PATTERN = re.compile(r"\b\d+(?:\.\d+)?%?\b")


MARKDOWN_CONTROL_PATTERN = re.compile(r"[\r\n#|<>]")


EMAIL_PATTERN = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)


DIRECT_IDENTIFIER_PATTERN = re.compile(
    r"\b(?:employee|person|staff|user)"
    r"(?:\s*(?:id|number|#)\s*[:#]?\s*|[_-]?(?:id|number)?[_-]?)"
    r"\d{3,}\b",
    re.IGNORECASE,
)


PROMPT_CONTENT_PATTERN = re.compile(
    r"\b(?:prompt|chat|message)(?:s)?\b",
    re.IGNORECASE,
)


PROMPT_INJECTION_PATTERN = re.compile(
    r"(?:\bignore\s+(?:all\s+|any\s+|the\s+)?previous\s+instructions\b|"
    r"(?:^|[\r\n])\s*(?:system|assistant|user)\s*:|"
    r"<\|(?:system|assistant|user)\|>)",
    re.IGNORECASE,
)


PAYMENT_CARD_CANDIDATE_PATTERN = re.compile(
    r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"
)


COHORT_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{2,63}$")


PERIOD_PATTERN = re.compile(r"^(?P<year>\d{4})-W(?P<week>0[1-9]|[1-4]\d|5[0-3])$")


REVIEWER_REFERENCE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{2,63}$")


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


RUN_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


CONFOUNDER_SEVERITIES = {"minor", "moderate", "major"}


PRIVACY_PROMPT_CONTENT = "not accepted by input contracts"


PRIVACY_INDIVIDUAL_SCORING = "not implemented"


PRIVACY_PERSON_LEVEL_JOINS = "not implemented"


PRIVACY_DIFFERENCING_RISK = "requires customer privacy review"


PRIVACY_ENFORCEMENT_SCOPE = {
    "cohort_minimum": "enforced by tool",
    "prompt_fields": "enforced by exact schemas",
    "person_level_joins": "prevented by aggregate contracts",
}


RETENTION_ENFORCEMENT_SCOPE = (
    "tool creates no raw copies; customer originals remain external"
)


REVIEW_REASON_CODES = {
    "accepted_as_presented",
    "quality_evidence_required",
    "privacy_revision_required",
    "operational_context_required",
}


NARRATOR_ERROR_CODES = {
    "narrator_command_invalid",
    "narrator_executable_not_allowed",
    "narrator_script_invalid",
    "narrator_input_limit",
    "narrator_launch_failed",
    "narrator_timeout",
    "narrator_output_limit",
    "narrator_process_failed",
    "narrator_output_invalid_encoding",
    "narrator_output_empty",
    "narrator_response_invalid",
    "narrator_selection_invalid",
    "narrator_selection_unapproved",
    "narrator_selection_rejected",
}


PLAN_FIELDS = {
    "schema_version",
    "initiative_id",
    "initiative_name",
    "workflow",
    "data_classification",
    "as_of_date",
    "decision_question",
    "baseline_periods",
    "review_periods",
    "measure",
    "thresholds",
    "interventions",
    "known_confounders",
    "owners",
    "financial_context",
    "quality_guardrail",
    "raw_retention_days",
}


OPTIONAL_PLAN_FIELDS = {"cohort_roles"}


class EvidenceError(Exception):
    """Base exception for expected evidence processing failures."""


class PrivacyViolation(EvidenceError):
    """Raised when an input violates a mandatory privacy control."""


class DataValidationError(EvidenceError):
    """Raised when an input cannot support reliable processing."""


class AttestationError(EvidenceError):
    """Raised when an attestation cannot bind safely."""


class IntegrityError(EvidenceError):
    """Raised when stored evidence fails digest verification."""


class NarratorError(EvidenceError):
    """Raised with a stable code when optional narration is unavailable."""

    def __init__(self, code: str) -> None:
        if code not in NARRATOR_ERROR_CODES:
            code = "narrator_process_failed"
        super().__init__(code)
        self.code = code


CONTRACT_VERSION = "2.0"


TEMPLATE_REGISTRY_VERSION = "2.1"


SYSTEM_TEMPLATE_SOURCE = "system_template"


CUSTOMER_CONTEXT_SOURCE = "customer_provided"


CUSTOMER_CONTEXT_STATUS = "unverified"


AUTHORITY_CONTRACT = {
    "contract_version": CONTRACT_VERSION,
    "template_registry_version": TEMPLATE_REGISTRY_VERSION,
    "authoritative_text_source": SYSTEM_TEMPLATE_SOURCE,
    "customer_context_source": CUSTOMER_CONTEXT_SOURCE,
    "customer_context_verification": CUSTOMER_CONTEXT_STATUS,
    "customer_context_influence": "excluded_from_calculations_grades_and_claims",
    "model_role": "eligible_template_id_selector_only",
    "reviewer_scope": "digest_bound_review_not_assertion_endorsement",
    "legal_signature": False,
    "universal_arbitrary_english_detection": False,
    "internal_consistency_scope": "schema_semantics_and_digest_integrity",
    "external_authenticity_scope": "requires_original_inputs_or_signatures",
    "coherent_source_rewrite_detection": False,
    "structural_text_sources": {
        "analysis.cohort_ids": "customer_provided_identifier",
        "analysis.comparison.cohort_ids": "customer_provided_identifier",
        "input_manifest.*.role": "system_defined_input_role",
        "input_manifest.*.sha256": "exact_input_bytes_digest",
        "input_manifest.*.size_bytes": "exact_input_bytes_size",
        "input_manifest.*.rows": "source_row_count_bound_to_analysis_observations",
        "structured_plan.cohort_roles": "customer_provided_identifier",
        "structured_plan.initiative_id": "customer_provided_identifier",
        "structured_plan.quality_guardrail_measure": "customer_provided_validated_enum",
        "structured_plan.periods": "customer_provided_validated_code",
        "structured_plan.status_codes": "customer_provided_validated_enum",
    },
}


CONFIDENCE_TEXT_TO_ID = {
    "Planned paired data coverage missed configured thresholds.": "confidence.coverage_failed",
    "Completed item counts missed configured window thresholds.": "confidence.items_failed",
    "Planned data coverage and item thresholds passed successfully.": "confidence.thresholds_passed",
    "Review cycle time moved favourably across configured periods.": "confidence.cycle_favourable",
    "Review cycle time did not move favourably overall.": "confidence.cycle_not_favourable",
    "Review cycle time moved consistently across observed cohort periods.": "confidence.consistency_passed",
    "Review cycle time consistency missed its configured threshold.": "confidence.consistency_failed",
    "An unresolved major confounder prevents stronger confidence.": "confidence.major_confounder",
    "Review cycle time trend was flat or unfavourable.": "confidence.review_trend_unfavourable",
    "Review improvement did not exceed the favourable baseline trend.": "confidence.baseline_trend_not_exceeded",
    "Baseline cycle time was already improving before review.": "confidence.preexisting_trend",
    "A documented moderate confounder still requires reviewer judgement.": "confidence.moderate_confounder",
    "Declared quality evidence remains unvalidated by this prototype.": "confidence.quality_unvalidated",
    "No quality guardrail was supplied, capping confidence at moderate.": "confidence.quality_missing",
    "Quality evidence stayed within the declared tolerance.": "confidence.quality_held",
    "Quality evidence worsened beyond the declared tolerance.": "confidence.quality_worsened",
    "Quality evidence missed coverage or item thresholds.": "confidence.quality_insufficient",
    "Adopter cohorts improved more than twice as much as comparison cohorts.": "confidence.comparison_favourable",
    "Adopter cohorts did not improve more than twice as much as comparison cohorts.": "confidence.comparison_not_favourable",
    "Comparison cohort evidence missed item thresholds.": "confidence.comparison_insufficient",
}


CONFIDENCE_ID_TO_TEXT = {value: key for key, value in CONFIDENCE_TEXT_TO_ID.items()}


CEILING_TEXT_TO_ID = {
    "No comparative conclusion is permitted.": "ceiling.no_comparison",
    "Descriptive association only, without causal attribution.": "ceiling.descriptive_association",
}


CEILING_ID_TO_TEXT = {value: key for key, value in CEILING_TEXT_TO_ID.items()}


ACTION_TEXT_TO_ID = {
    "Pause the review until missing evidence meets declared thresholds.": "action.pause_for_evidence",
    "Do not expand; investigate workflow conditions and confounders first.": "action.investigate_before_expansion",
    "Continue the trial, but validate quality evidence before expansion.": "action.validate_quality",
    "Continue the trial, but require aggregate quality evidence before expansion.": "action.require_quality",
    "Continue the trial and resolve the open review points before expansion.": "action.resolve_review_points",
    "Proceed to an expansion review with finance attestation.": "action.expansion_review",
}


ACTION_ID_TO_TEXT = {value: key for key, value in ACTION_TEXT_TO_ID.items()}


ASSOCIATION_TEXT_TO_ID = {
    "Cycle time was already improving before the review window.": "association.preexisting_favourable_trend",
    "No favourable baseline cycle time trend was observed.": "association.no_favourable_baseline_trend",
}


ASSOCIATION_ID_TO_TEXT = {value: key for key, value in ASSOCIATION_TEXT_TO_ID.items()}
