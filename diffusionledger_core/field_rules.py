"""Field rules responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence
from .contracts import (
    DataValidationError,
    RUN_ID_PATTERN,
    SHA256_PATTERN,
)
from .field_registry import (
    _FIELD_RULE_REGISTRY,
    _field_pattern_matches,
    _registry_value_type,
    field_rule_coverage,
    resolve_field_rule,
)
from .integrity import (
    _validate_named_cross_field_invariants,
)
from .jsonio import (
    canonical_digest,
)
from .validation import (
    _nonempty_text,
    _valid_iso_date_text,
    _valid_iso_period_text,
)


def validate_pack_against_registry(pack: Any) -> bool:
    if not isinstance(pack, dict):
        return False
    coverage = field_rule_coverage(pack)
    if not coverage["valid"]:
        return False
    values: dict[str, Any] = {}

    def visit(value: Any, path: str) -> None:
        if path:
            values[path] = value
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")

    visit(pack, "")

    def pattern_instances(pattern: str) -> list[tuple[str, Any]]:
        return [
            (path, value)
            for path, value in values.items()
            if _field_pattern_matches(pattern, path)
        ]

    def expected_instance_count(pattern: str) -> int:
        if pattern.startswith(
            "evidence.authority_contract.structural_text_sources."
        ):
            return 1
        if "." not in pattern:
            if pattern.endswith("[]"):
                value = pack.get(pattern[:-2])
                return len(value) if isinstance(value, list) else 0
            return 1
        parent_pattern, final = pattern.rsplit(".", 1)
        parent_instances = pattern_instances(parent_pattern)
        parents = [value for _, value in parent_instances if isinstance(value, dict)]
        if not parent_instances:
            return 0 if "[]" in parent_pattern or "*" in parent_pattern else 1
        if final == "*":
            return sum(len(parent) for parent in parents)
        if final.endswith("[]"):
            key = final[:-2]
            return sum(
                len(parent[key])
                for parent in parents
                if key in parent and isinstance(parent[key], list)
            )
        return len(parents)

    for rule in _FIELD_RULE_REGISTRY:
        instances = pattern_instances(rule["path_pattern"])
        condition = rule["presence_condition"]
        expected = expected_instance_count(rule["path_pattern"])
        if condition == "attestations_nonempty":
            expected = 1 if pack.get("attestations") else 0
        if rule["presence"] == "optional":
            if len(instances) not in {0, expected}:
                return False
        elif len(instances) != expected:
            return False

    for path, value in values.items():
        rule = resolve_field_rule(path)
        if rule is None or _registry_value_type(value) not in rule["data_types"]:
            return False
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(value):
                return False
            bounds = rule["bounds"]
            if bounds is not None and (
                (
                    bounds[0] is not None
                    and (
                        value < bounds[0]
                        or (
                            value == bounds[0]
                            and not rule["bounds_inclusive"][0]
                        )
                    )
                )
                or (
                    bounds[1] is not None
                    and (
                        value > bounds[1]
                        or (
                            value == bounds[1]
                            and not rule["bounds_inclusive"][1]
                        )
                    )
                )
            ):
                return False
            precision = rule["canonical_precision"]
            if (
                isinstance(value, float)
                and precision is not None
                and value != round(value, precision)
            ):
                return False
        if rule["enum"] is not None and value not in rule["enum"]:
            return False
        if rule["fixed"] and value != rule["fixed_value"]:
            return False
        shape = rule["local_shape"]
        if shape == "canonical_unique_array":
            try:
                fingerprints = [canonical_digest(item) for item in value]
            except (TypeError, ValueError):
                return False
            if len(fingerprints) != len(set(fingerprints)):
                return False
            cardinality = rule["cardinality"]
            if cardinality == "exactly_one_unique" and len(value) != 1:
                return False
            if cardinality == "one_or_more_unique" and not value:
                return False
        elif shape == "iso_date" and not _valid_iso_date_text(value):
            return False
        elif shape == "iso_period" and not _valid_iso_period_text(value):
            return False
        elif shape == "sha256" and (
            not isinstance(value, str) or SHA256_PATTERN.fullmatch(value) is None
        ):
            return False
        elif shape == "run_id" and (
            not isinstance(value, str) or RUN_ID_PATTERN.fullmatch(value) is None
        ):
            return False
        elif (
            shape == "nonempty_string"
            and value is not None
            and not _nonempty_text(value, 10_000)
        ):
            return False
    try:
        return _validate_named_cross_field_invariants(pack)
    except (DataValidationError, KeyError, TypeError, ValueError):
        return False


def field_rule_mutation(path: str, value: Any) -> Any:
    """Return a deterministic type-aware mutation for coverage tests."""
    rule = resolve_field_rule(path)
    if rule is None:
        raise KeyError(path)
    data_type = _registry_value_type(value)
    if data_type == "boolean":
        return not value
    if data_type in {"integer", "number"}:
        return value + 1
    if data_type == "string":
        return value + "_mutated"
    if data_type == "null":
        return "mutated"
    if data_type == "array":
        return list(value) + ["mutated"]
    if data_type == "object":
        return {**value, "unknown_mutated_field": True}
    raise TypeError(f"unsupported mutation type for {path}")
