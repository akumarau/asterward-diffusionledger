import copy
import functools
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import diffusionledger as ledger  # noqa: E402
from diffusionledger_core import field_registry as registry_module  # noqa: E402
from diffusionledger_core import field_rules as rules_module  # noqa: E402


USAGE = ROOT / "data" / "usage_aggregates.csv"
CYCLE = ROOT / "data" / "cycle_time_aggregates.csv"
PLAN = ROOT / "data" / "baseline_plan.json"

MUTATING_METADATA_KEYS = {
    "bounds",
    "bounds_inclusive",
    "canonical_precision",
    "cardinality",
    "data_types",
    "enum",
    "fixed",
    "fixed_value",
    "local_shape",
    "presence",
    "presence_condition",
}
DESCRIPTIVE_METADATA_KEYS = {
    "attacker_rehash_expectation",
    "authority_class",
    "derivation_rule_id",
    "external_inputs_required_for_authenticity",
    "external_signature_required_for_authenticity",
    "path_pattern",
    "source_of_truth_paths",
}


def _build(plan: Path = PLAN) -> dict:
    return ledger.build_evidence_pack(USAGE, CYCLE, plan)


def _attest(pack: dict) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "pack.json"
        path.write_text(json.dumps(pack), encoding="utf-8")
        return ledger.attest_pack(
            path,
            reviewer_role="finance_reviewer",
            reviewer_reference="FIN_REVIEWER_01",
            decision="revise",
            review_date="2026-09-01",
            reason_code="quality_evidence_required",
        )


def _locate(root: object, sought: str) -> tuple[object, object, object]:
    found: tuple[object, object, object] | None = None

    def visit(value: object, path: str, parent: object, key: object) -> None:
        nonlocal found
        if path == sought:
            found = (parent, key, value)
            return
        if found is not None:
            return
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, f"{path}.{child_key}" if path else child_key, value, child_key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]", value, index)

    visit(root, "", {}, "")
    if found is None:
        raise KeyError(sought)
    return found


def _get(root: object, path: str) -> object:
    return _locate(root, path)[2]


def _replace(root: dict, path: str, value: object) -> dict:
    changed = copy.deepcopy(root)
    parent, key, _ = _locate(changed, path)
    parent[key] = value  # type: ignore[index]
    return changed


def _delete(root: dict, path: str) -> dict:
    changed = copy.deepcopy(root)
    parent, key, _ = _locate(changed, path)
    del parent[key]  # type: ignore[index]
    return changed


def _rehash(pack: dict, protected_path: str = "") -> dict:
    changed = copy.deepcopy(pack)
    if protected_path != "pack_digest":
        changed["pack_digest"] = ledger.canonical_digest(changed["evidence"])
    for index, record in enumerate(changed["attestations"]):
        if protected_path != f"attestations[{index}].evidence_digest":
            record["evidence_digest"] = changed["pack_digest"]
    if changed["attestations"] and protected_path != "attested_pack_digest":
        source = copy.deepcopy(changed)
        source.pop("attested_pack_digest", None)
        changed["attested_pack_digest"] = ledger.canonical_digest(source)
    return changed


def _wrong_type(allowed: tuple[str, ...]) -> object:
    if "integer" in allowed or "number" in allowed:
        return False
    candidates = (
        (None, "null"),
        (False, "boolean"),
        (0, "integer"),
        (0.5, "number"),
        ("wrong_type", "string"),
        ([], "array"),
        ({}, "object"),
    )
    return next(value for value, name in candidates if name not in allowed)


def _different_fixed(value: object) -> object:
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, float):
        return value + 1.0
    if isinstance(value, str):
        return value + "_changed"
    raise TypeError(f"unsupported fixed value {value!r}")


def _different_enum(value: object, enum: tuple[object, ...]) -> object:
    if isinstance(value, bool):
        candidates: tuple[object, ...] = (not value,)
    elif isinstance(value, int):
        candidates = tuple(range(10))
    elif isinstance(value, float):
        candidates = tuple(float(index) + 0.5 for index in range(10))
    elif isinstance(value, str):
        candidates = tuple(f"__invalid_enum_{index}__" for index in range(10))
    else:
        raise TypeError(f"unsupported enum value {value!r}")
    return next(candidate for candidate in candidates if candidate not in enum)


EXTENDED = ROOT / "data" / "quality_comparison"


class ExecutableRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.generated = _build()
        cls.attested = _attest(cls.generated)
        # The demonstration pack has no quality input or comparison cohort,
        # so the pack that carries both supplies an instance of every rule.
        cls.registry_pack = _attest(
            ledger.build_evidence_pack(
                EXTENDED / "usage_aggregates.csv",
                EXTENDED / "cycle_time_aggregates.csv",
                EXTENDED / "baseline_plan.json",
                quality_path=EXTENDED / "quality_aggregates.csv",
            )
        )
        cls.registry = ledger.get_field_rule_registry()
        resolved = ledger.field_rule_coverage(cls.registry_pack)["resolved"]
        cls.instances: dict[str, list[str]] = {}
        for path, pattern in resolved.items():
            cls.instances.setdefault(pattern, []).append(path)

    def test_numeric_constraints_only_apply_to_numeric_rules(self) -> None:
        for rule in self.registry:
            with self.subTest(path=rule["path_pattern"]):
                non_null_types = set(rule["data_types"]) - {"null"}
                if rule["bounds"] is not None:
                    self.assertTrue(non_null_types & {"integer", "number"})
                    self.assertLessEqual(non_null_types, {"integer", "number"})
                    self.assertIsNotNone(rule["bounds_inclusive"])
                else:
                    self.assertIsNone(rule["bounds_inclusive"])
                if rule["canonical_precision"] is not None:
                    self.assertIn("number", non_null_types)
                    self.assertLessEqual(non_null_types, {"integer", "number"})

    def test_all_executable_metadata_is_type_compatible_and_structurally_valid(self) -> None:
        self.assertTrue(ledger.validate_field_rule_registry_definition(self.registry))
        unique_cardinalities = {
            "zero_or_more_unique",
            "one_or_more_unique",
            "exactly_one_unique",
        }
        string_shapes = {"iso_date", "iso_period", "sha256", "run_id", "nonempty_string"}
        for rule in self.registry:
            with self.subTest(path=rule["path_pattern"]):
                data_types = set(rule["data_types"])
                non_null_types = data_types - {"null"}
                is_array = "array" in non_null_types
                self.assertEqual(is_array, rule["cardinality"] in unique_cardinalities)
                self.assertEqual(
                    is_array,
                    rule["local_shape"] == "canonical_unique_array",
                )
                self.assertEqual(
                    "object" in non_null_types,
                    rule["local_shape"] == "closed_json_object",
                )
                if rule["local_shape"] in string_shapes:
                    self.assertIn("string", non_null_types)
                if rule["enum"] is not None:
                    self.assertTrue(rule["enum"])
                    self.assertEqual(
                        len(rule["enum"]),
                        len({ledger.canonical_digest(item) for item in rule["enum"]}),
                    )
                    self.assertTrue(
                        all(
                            ledger._registry_value_type(item) in data_types
                            for item in rule["enum"]
                        )
                    )
                if rule["fixed"]:
                    self.assertIn(
                        ledger._registry_value_type(rule["fixed_value"]),
                        data_types,
                    )
                    if rule["enum"] is not None:
                        self.assertIn(rule["fixed_value"], rule["enum"])
                else:
                    self.assertIsNone(rule["fixed_value"])
                self.assertEqual(
                    rule["presence"] == "conditional",
                    rule["presence_condition"] != "always",
                )

    def test_definition_validator_rejects_incompatible_metadata_before_pack_validation(
        self,
    ) -> None:
        cases = (
            (
                "bounds_on_object",
                "evidence.financial_values.exchange_rate",
                {"bounds": (0, None), "bounds_inclusive": (True, True)},
                "type-incompatible bounds",
            ),
            (
                "inclusivity_without_bounds",
                "evidence.financial_values.exchange_rate",
                {"bounds_inclusive": (True, True)},
                "inclusivity without bounds",
            ),
            (
                "precision_on_boolean",
                "evidence.financial_values.currency_consistency.within_two_percent",
                {"canonical_precision": 2},
                "type-incompatible canonical_precision",
            ),
            (
                "array_cardinality_on_scalar",
                "evidence.status",
                {"cardinality": "one_or_more_unique"},
                "type-incompatible cardinality",
            ),
            (
                "scalar_cardinality_on_array",
                "evidence.analysis.cohort_ids",
                {"cardinality": "exactly_one_when_present"},
                "type-incompatible cardinality",
            ),
            (
                "enum_wrong_type",
                "evidence.structured_plan.data_classification",
                {"enum": (False,)},
                "type-incompatible enum",
            ),
            (
                "duplicate_enum",
                "evidence.status",
                {"enum": ("ready_for_review", "ready_for_review")},
                "type-incompatible enum",
            ),
            (
                "fixed_value_wrong_type",
                "evidence.status",
                {"fixed": True, "fixed_value": False},
                "type-incompatible fixed_value",
            ),
            (
                "fixed_value_outside_enum",
                "evidence.status",
                {"fixed": True, "fixed_value": "unknown_status"},
                "fixed_value outside enum",
            ),
            (
                "string_shape_on_boolean",
                "evidence.financial_values.currency_consistency.within_two_percent",
                {"local_shape": "nonempty_string"},
                "type-incompatible local_shape",
            ),
            (
                "object_shape_on_array",
                "evidence.analysis.cohort_ids",
                {"local_shape": "closed_json_object"},
                "type-incompatible local_shape",
            ),
            (
                "conditional_presence_without_condition",
                "evidence.status",
                {"presence": "conditional"},
                "incompatible presence metadata",
            ),
            (
                "incompatible_data_types",
                "evidence.financial_values.exchange_rate",
                {"data_types": ("object", "string")},
                "incompatible data_types",
            ),
            (
                "non_string_metadata_key",
                "evidence.status",
                {1: "unsupported"},
                "unsupported metadata",
            ),
        )
        by_pattern = {
            rule["path_pattern"]: index for index, rule in enumerate(self.registry)
        }
        with mock.patch.object(rules_module, "validate_pack_against_registry") as pack_validator:
            for label, pattern, updates, expected_message in cases:
                with self.subTest(case=label):
                    rules = [dict(rule) for rule in self.registry]
                    rules[by_pattern[pattern]].update(updates)
                    messages = []
                    for _ in range(2):
                        with self.assertRaises(ValueError) as error:
                            ledger.validate_field_rule_registry_definition(rules)
                        messages.append(str(error.exception))
                    self.assertEqual(messages[0], messages[1])
                    self.assertIn(expected_message, messages[0])
            pack_validator.assert_not_called()

    def _mutations_for_rule(self, rule: object) -> list[tuple[str, str, dict]]:
        pattern = rule["path_pattern"]  # type: ignore[index]
        paths = self.instances.get(pattern, [])
        self.assertTrue(paths, f"registry rule has no emitted instance: {pattern}")
        path = paths[0]
        value = _get(self.registry_pack, path)
        mutations: list[tuple[str, str, dict]] = []

        mutations.append(
            ("wrong_type", path, _replace(self.registry_pack, path, _wrong_type(rule["data_types"])))  # type: ignore[index]
        )

        if (
            rule["presence"] == "required"  # type: ignore[index]
            and not pattern.endswith("[]")
        ):
            mutations.append(("required_presence", path, _delete(self.registry_pack, path)))

        if rule["enum"] is not None:  # type: ignore[index]
            candidate = _different_enum(value, rule["enum"])  # type: ignore[index]
            self.assertEqual(
                ledger._registry_value_type(value),
                ledger._registry_value_type(candidate),
                f"enum mutation changed base type: {pattern}",
            )
            mutations.append(("invalid_enum", path, _replace(self.registry_pack, path, candidate)))

        if rule["fixed"]:  # type: ignore[index]
            candidate = _different_fixed(rule["fixed_value"])  # type: ignore[index]
            self.assertEqual(
                ledger._registry_value_type(rule["fixed_value"]),  # type: ignore[index]
                ledger._registry_value_type(candidate),
                f"fixed-value mutation changed base type: {pattern}",
            )
            mutations.append(
                (
                    "fixed_value",
                    path,
                    _replace(self.registry_pack, path, candidate),
                )
            )

        bounds = rule["bounds"]  # type: ignore[index]
        if bounds is not None:
            lower, upper = bounds
            inclusive = rule["bounds_inclusive"]  # type: ignore[index]
            expects_integer = "integer" in rule["data_types"]  # type: ignore[index]
            if lower is not None:
                candidate = lower - 1 if inclusive[0] else lower
                if not expects_integer:
                    candidate = float(candidate)
                self.assertIn(
                    ledger._registry_value_type(candidate),
                    rule["data_types"],  # type: ignore[index]
                    f"lower-bound mutation changed base type: {pattern}",
                )
                mutations.append(("below_bounds", path, _replace(self.registry_pack, path, candidate)))
            if upper is not None:
                candidate = upper + 1 if inclusive[1] else upper
                if not expects_integer:
                    candidate = float(candidate)
                self.assertIn(
                    ledger._registry_value_type(candidate),
                    rule["data_types"],  # type: ignore[index]
                    f"upper-bound mutation changed base type: {pattern}",
                )
                mutations.append(("above_bounds", path, _replace(self.registry_pack, path, candidate)))

        precision = rule["canonical_precision"]  # type: ignore[index]
        if precision is not None:
            candidate = 10 ** (-(precision + 1))
            lower = bounds[0] if bounds is not None else None
            if lower is not None and candidate <= lower:
                candidate += lower
            self.assertEqual("number", ledger._registry_value_type(candidate))
            self.assertIn("number", rule["data_types"])  # type: ignore[index]
            mutations.append(
                ("noncanonical_precision", path, _replace(self.registry_pack, path, candidate))
            )

        shape = rule["local_shape"]  # type: ignore[index]
        shape_values = {
            "nonempty_string": "",
            "iso_date": "2026-02-30",
            "iso_period": "2026-W00",
            "sha256": "g" * 64,
            "run_id": "g" * 16,
        }
        if shape in shape_values:
            mutations.append(
                ("invalid_local_shape", path, _replace(self.registry_pack, path, shape_values[shape]))
            )
        elif shape == "closed_json_object":
            mutations.append(
                (
                    "unknown_extra_field",
                    path,
                    _replace(self.registry_pack, path, {**value, "__unknown_field__": True}),
                )
            )

        if shape == "canonical_unique_array":
            cardinality = rule["cardinality"]  # type: ignore[index]
            if cardinality in {"one_or_more_unique", "exactly_one_unique"}:
                mutations.append(("cardinality_underflow", path, _replace(self.registry_pack, path, [])))
            if cardinality == "exactly_one_unique":
                mutations.append(
                    ("cardinality_overflow", path, _replace(self.registry_pack, path, [value[0], value[0]]))
                )
            if value:
                mutations.append(
                    ("duplicate_like_path", path, _replace(self.registry_pack, path, [value[0], value[0]]))
                )
        return mutations

    def test_every_declared_constraint_has_an_exercised_operator(self) -> None:
        keys = {key for rule in self.registry for key in rule}
        accounted = MUTATING_METADATA_KEYS | DESCRIPTIVE_METADATA_KEYS
        self.assertEqual(
            set(),
            keys - accounted,
            f"unenforced registry metadata keys: {sorted(keys - accounted)}",
        )
        self.assertEqual(
            set(),
            accounted - keys,
            f"stale metadata operator mappings: {sorted(accounted - keys)}",
        )

    def test_every_rule_rejects_each_relevant_metadata_mutation(self) -> None:
        failures = []
        mutation_count = 0
        dimensions = set()
        cached_match = functools.lru_cache(maxsize=None)(ledger._field_pattern_matches)
        cached_rules = functools.lru_cache(maxsize=None)(ledger.resolve_field_rules)
        cached_rule = functools.lru_cache(maxsize=None)(ledger.resolve_field_rule)
        with (
            mock.patch.object(registry_module, "_field_pattern_matches", cached_match),
            mock.patch.object(rules_module, "_field_pattern_matches", cached_match),
            mock.patch.object(registry_module, "resolve_field_rules", cached_rules),
            mock.patch.object(rules_module, "resolve_field_rule", cached_rule),
            mock.patch.object(
                rules_module,
                "_validate_named_cross_field_invariants",
                return_value=True,
            ),
        ):
            for rule in self.registry:
                for dimension, path, changed in self._mutations_for_rule(rule):
                    mutation_count += 1
                    dimensions.add(dimension)
                    if ledger.validate_pack_against_registry(changed):
                        failures.append((rule["path_pattern"], path, dimension))
        self.assertGreaterEqual(mutation_count, len(self.registry) * 2)
        self.assertEqual(
            set(),
            {
                "required_presence",
                "wrong_type",
                "cardinality_underflow",
                "cardinality_overflow",
                "invalid_enum",
                "below_bounds",
                "above_bounds",
                "noncanonical_precision",
                "unknown_extra_field",
                "duplicate_like_path",
                "fixed_value",
                "invalid_local_shape",
            }
            - dimensions,
            f"unexercised mutation dimensions: {sorted(dimensions)}",
        )
        self.assertEqual([], failures, f"registry accepted metadata violations: {failures}")

    def test_verify_and_attest_represent_authorities_and_dimensions(self) -> None:
        probes = (
            ("system_derived", "wrong_type", "evidence.analysis.baseline.usage.active_users", False),
            ("system_template", "fixed_value", "evidence.privacy.status", "failed"),
            ("digest/integrity", "invalid_local_shape", "pack_digest", "g" * 64),
            (
                "customer_context",
                "invalid_enum",
                "evidence.structured_plan.data_classification",
                "__invalid_enum__",
            ),
            (
                "source_root",
                "below_bounds",
                "evidence.observation_roots.usage[0].cohort_size",
                -1,
            ),
            ("reviewer_record", "invalid_enum", "attestations[0].decision", "__invalid_enum__"),
            ("system_derived", "required_presence", "evidence.status", None),
            (
                "system_template",
                "cardinality_underflow",
                "evidence.authoritative_claims",
                [],
            ),
            (
                "system_derived",
                "noncanonical_precision",
                "evidence.analysis.coverage.baseline.paired_ratio",
                0.00001,
            ),
            ("system_derived", "unknown_extra_field", "evidence.analysis", {"unknown": True}),
            (
                "system_template",
                "duplicate_like_path",
                "evidence.narrative.sentence_ids",
                None,
            ),
        )
        covered_authorities = set()
        covered_dimensions = set()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mutated.json"
            for authority, dimension, field, replacement in probes:
                with self.subTest(authority=authority, dimension=dimension, path=field):
                    rule = ledger.resolve_field_rule(field)
                    self.assertEqual(authority, rule["authority_class"])
                    if dimension == "required_presence":
                        changed = _delete(self.attested, field)
                    elif dimension == "unknown_extra_field":
                        changed = _replace(
                            self.attested,
                            field,
                            {**_get(self.attested, field), **replacement},
                        )
                    elif dimension == "duplicate_like_path":
                        original = _get(self.attested, field)
                        changed = _replace(self.attested, field, [original[0], original[0]])
                    else:
                        changed = _replace(self.attested, field, replacement)
                    self.assertFalse(ledger.validate_pack_against_registry(changed))
                    changed = _rehash(changed, field)
                    self.assertFalse(ledger.verify_pack_integrity(changed)["overall_valid"])
                    path.write_text(json.dumps(changed), encoding="utf-8")
                    with self.assertRaises(ledger.AttestationError):
                        _attest(changed)
                    covered_authorities.add(authority)
                    covered_dimensions.add(dimension)
        self.assertEqual(
            {rule["authority_class"] for rule in self.registry}, covered_authorities
        )
        self.assertEqual({probe[1] for probe in probes}, covered_dimensions)


class FinanceRegistryBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.supplied_supplied = _build()
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        cls.derived_packs = {}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for missing in ("aud", "usd"):
                changed = copy.deepcopy(plan)
                changed["financial_context"][missing] = None
                plan_path = root / f"{missing}-derived.json"
                plan_path.write_text(json.dumps(changed), encoding="utf-8")
                cls.derived_packs[missing] = _build(plan_path)

    def _assert_all_entry_points_refuse(self, pack: dict) -> None:
        self.assertFalse(ledger.validate_pack_against_registry(pack))
        changed = _rehash(pack)
        self.assertFalse(ledger.verify_pack_integrity(changed)["overall_valid"])
        with self.assertRaises(ledger.AttestationError):
            _attest(changed)

    def _assert_local_metadata_refuses(self, pack: dict) -> None:
        with mock.patch.object(
            rules_module,
            "_validate_named_cross_field_invariants",
            return_value=True,
        ):
            self.assertFalse(ledger.validate_pack_against_registry(pack))

    def test_finance_containers_and_boolean_have_no_numeric_metadata(self) -> None:
        for path in (
            "evidence.financial_values.exchange_rate",
            "evidence.financial_values.currency_consistency",
        ):
            with self.subTest(path=path):
                rule = ledger.resolve_field_rule(path)
                self.assertIn("object", rule["data_types"])
                self.assertIsNone(rule["bounds"])
                self.assertIsNone(rule["bounds_inclusive"])
                self.assertIsNone(rule["canonical_precision"])

        boolean_path = (
            "evidence.financial_values.currency_consistency.within_two_percent"
        )
        boolean_rule = ledger.resolve_field_rule(boolean_path)
        self.assertEqual(("boolean",), boolean_rule["data_types"])
        self.assertIsNone(boolean_rule["bounds"])
        self.assertIsNone(boolean_rule["bounds_inclusive"])
        self.assertIsNone(boolean_rule["canonical_precision"])

    def test_finance_numeric_children_enforce_bounds_and_six_place_precision(
        self,
    ) -> None:
        cases = (
            ("evidence.financial_values.exchange_rate.usd_per_aud", 0.0),
            (
                "evidence.financial_values.currency_consistency.implied_usd_per_aud",
                -0.1,
            ),
            (
                "evidence.financial_values.currency_consistency.declared_usd_per_aud",
                -0.1,
            ),
        )
        for path, out_of_bounds in cases:
            with self.subTest(path=path):
                rule = ledger.resolve_field_rule(path)
                self.assertIn("number", rule["data_types"])
                self.assertIsNotNone(rule["bounds"])
                self.assertIsNotNone(rule["bounds_inclusive"])
                self.assertEqual(6, rule["canonical_precision"])
                self.assertEqual("number", ledger._registry_value_type(out_of_bounds))
                self._assert_local_metadata_refuses(
                    _replace(self.supplied_supplied, path, out_of_bounds)
                )
                noncanonical = 0.6500001
                self.assertEqual("number", ledger._registry_value_type(noncanonical))
                lower, upper = rule["bounds"]
                self.assertTrue(lower is None or noncanonical > lower)
                self.assertTrue(upper is None or noncanonical < upper)
                self.assertNotEqual(
                    noncanonical,
                    round(noncanonical, rule["canonical_precision"]),
                )
                self._assert_local_metadata_refuses(
                    _replace(self.supplied_supplied, path, noncanonical)
                )

    def test_valid_supplied_and_single_derived_boundaries_pass(self) -> None:
        for label, pack in (
            ("supplied_aud_supplied_usd", self.supplied_supplied),
            ("derived_aud_supplied_usd", self.derived_packs["aud"]),
            ("supplied_aud_derived_usd", self.derived_packs["usd"]),
        ):
            with self.subTest(case=label):
                self.assertTrue(ledger.validate_pack_against_registry(pack))
                self.assertTrue(ledger.verify_pack_integrity(pack)["overall_valid"])
                self.assertTrue(ledger.verify_pack_integrity(_attest(pack))["overall_valid"])

    def test_coherent_both_derived_circular_pack_is_refused(self) -> None:
        pack = copy.deepcopy(self.derived_packs["usd"])
        pack["evidence"]["financial_values"]["aud"].update(
            source="system_template", derivation="exchange_rate_conversion"
        )
        self._assert_all_entry_points_refuse(pack)

    def test_inconsistent_source_and_derivation_labels_are_refused(self) -> None:
        cases = (
            ("customer_source_derived_label", "usd", "source", "customer_provided"),
            ("system_source_supplied_label", "usd", "derivation", "supplied_value"),
            ("supplied_value_system_source", "aud", "source", "system_template"),
            ("supplied_value_derived_label", "aud", "derivation", "exchange_rate_conversion"),
        )
        for label, currency, field, replacement in cases:
            with self.subTest(case=label):
                pack = copy.deepcopy(self.derived_packs["usd"])
                pack["evidence"]["financial_values"][currency][field] = replacement
                self._assert_all_entry_points_refuse(pack)

    def test_at_least_one_supplied_currency_root_is_required(self) -> None:
        pack = copy.deepcopy(self.supplied_supplied)
        for currency in ("aud", "usd"):
            pack["evidence"]["financial_values"][currency].update(
                source="system_template", derivation="exchange_rate_conversion"
            )
        self._assert_all_entry_points_refuse(pack)


if __name__ == "__main__":
    unittest.main()
