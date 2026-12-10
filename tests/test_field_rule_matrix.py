import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import diffusionledger as ledger  # noqa: E402


GENERATED_PATH_COUNT = 535
ATTESTED_PATH_COUNT = 543
EXTENDED_GENERATED_PATH_COUNT = 769
EXTENDED_ATTESTED_PATH_COUNT = 777
FIELD_RULE_COUNT = 267
DEMONSTRATION_REJECTED = 204
EXTENDED_REJECTED = 237
EXTENDED = ROOT / "data" / "quality_comparison"
INVARIANT_RULE_COUNT = 10
SYSTEM_OWNED_AUTHORITIES = {
    "system_derived",
    "system_template",
    "digest/integrity",
}
def _build() -> dict:
    return ledger.build_evidence_pack(
        ROOT / "data" / "usage_aggregates.csv",
        ROOT / "data" / "cycle_time_aggregates.csv",
        ROOT / "data" / "baseline_plan.json",
    )


def _build_extended() -> dict:
    """A pack with a quality input and a comparison cohort.

    The demonstration pack carries neither, so this pack is what exercises
    the quality, comparison and cohort role rules.
    """
    return ledger.build_evidence_pack(
        EXTENDED / "usage_aggregates.csv",
        EXTENDED / "cycle_time_aggregates.csv",
        EXTENDED / "baseline_plan.json",
        quality_path=EXTENDED / "quality_aggregates.csv",
    )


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


def _locate(root: object, sought: str) -> tuple[object | None, object | None, object]:
    found: tuple[object | None, object | None, object] | None = None

    def visit(value: object, path: str, parent: object | None, key: object | None) -> None:
        nonlocal found
        if path == sought:
            found = (parent, key, value)
            return
        if found is not None:
            return
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(
                    child,
                    f"{path}.{child_key}" if path else child_key,
                    value,
                    child_key,
                )
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]", value, index)

    visit(root, "", None, None)
    if found is None:
        raise KeyError(sought)
    return found


def _get(root: object, path: str) -> object:
    return _locate(root, path)[2]


def _set(root: object, path: str, replacement: object) -> None:
    parent, key, _ = _locate(root, path)
    if parent is None:
        raise ValueError("cannot replace document root")
    parent[key] = replacement  # type: ignore[index]


def _delete(root: object, path: str) -> None:
    parent, key, _ = _locate(root, path)
    if parent is None:
        raise ValueError("cannot delete document root")
    del parent[key]  # type: ignore[index]


def _rehash(pack: dict, protected_path: str = "") -> dict:
    forged = copy.deepcopy(pack)
    if protected_path != "pack_digest":
        forged["pack_digest"] = ledger.canonical_digest(forged["evidence"])
    for index, record in enumerate(forged["attestations"]):
        digest_path = f"attestations[{index}].evidence_digest"
        if protected_path != digest_path and isinstance(record, dict):
            record["evidence_digest"] = forged["pack_digest"]
    if forged["attestations"] and protected_path != "attested_pack_digest":
        source = copy.deepcopy(forged)
        source.pop("attested_pack_digest", None)
        forged["attested_pack_digest"] = ledger.canonical_digest(source)
    return forged


def _mutated(pack: dict, path: str, replacement: object) -> dict:
    forged = copy.deepcopy(pack)
    _set(forged, path, replacement)
    return _rehash(forged, path)


def _assert_attest_refuses(case: unittest.TestCase, pack: dict, path: Path) -> None:
    path.write_text(json.dumps(pack), encoding="utf-8")
    with case.assertRaises(ledger.AttestationError):
        ledger.attest_pack(
            path,
            reviewer_role="finance_reviewer",
            reviewer_reference="FIN_REVIEWER_01",
            decision="reject",
            review_date="2026-09-01",
            reason_code="quality_evidence_required",
        )


def _required_and_cardinality_failures(attested: dict) -> tuple[list, list]:
    missing_failures = []
    for path in ledger.enumerate_emitted_paths(attested):
        rule = ledger.resolve_field_rule(path)
        if rule["presence"] != "required" or "[" in path.rsplit(".", 1)[-1]:
            continue
        forged = copy.deepcopy(attested)
        _delete(forged, path)
        if "evidence" in forged and "pack_digest" in forged and "attestations" in forged:
            forged = _rehash(forged, path)
        if ledger.verify_pack_integrity(forged)["overall_valid"]:
            missing_failures.append(path)

    arrays = [
        path
        for path in ledger.enumerate_emitted_paths(attested)
        if isinstance(_get(attested, path), list) and _get(attested, path)
    ]
    cardinality_failures = []
    for path in arrays:
        for replacement in ([], [_get(attested, path)[0]] * 2):
            forged = _mutated(attested, path, replacement)
            if ledger.verify_pack_integrity(forged)["overall_valid"]:
                cardinality_failures.append(path)
    return missing_failures, cardinality_failures


def _system_owned_mutation_results(
    case: unittest.TestCase,
    attested: dict,
) -> tuple[list, list]:
    rejected = []
    accepted = []
    attest_probes = {}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "forged.json"
        for emitted_path in ledger.enumerate_emitted_paths(attested):
            rule = ledger.resolve_field_rule(emitted_path)
            if rule["authority_class"] not in SYSTEM_OWNED_AUTHORITIES:
                continue
            replacement = ledger.field_rule_mutation(
                emitted_path, _get(attested, emitted_path)
            )
            forged = _mutated(attested, emitted_path, replacement)
            if ledger.verify_pack_integrity(forged)["overall_valid"]:
                accepted.append(emitted_path)
                continue
            rejected.append(emitted_path)
            attest_probes.setdefault(rule["derivation_rule_id"], forged)
        for forged in attest_probes.values():
            _assert_attest_refuses(case, forged, path)
    return rejected, accepted


class FieldRuleMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.generated = _build()
        cls.attested = _attest(cls.generated)
        cls.extended_generated = _build_extended()
        cls.extended_attested = _attest(cls.extended_generated)
        cls.registry = ledger.get_field_rule_registry()

    def test_stable_complete_exactly_one_path_resolution(self) -> None:
        self.assertEqual(FIELD_RULE_COUNT, len(self.registry))
        self.assertEqual(
            INVARIANT_RULE_COUNT,
            len({rule["derivation_rule_id"] for rule in self.registry}),
        )
        for label, pack, expected_count in (
            ("generated", self.generated, GENERATED_PATH_COUNT),
            ("attested", self.attested, ATTESTED_PATH_COUNT),
            ("extended", self.extended_generated, EXTENDED_GENERATED_PATH_COUNT),
            (
                "extended_attested",
                self.extended_attested,
                EXTENDED_ATTESTED_PATH_COUNT,
            ),
        ):
            with self.subTest(pack=label):
                paths = ledger.enumerate_emitted_paths(pack)
                coverage = ledger.field_rule_coverage(pack)
                self.assertEqual(expected_count, len(paths))
                self.assertEqual(expected_count, coverage["emitted_path_count"])
                self.assertEqual((), coverage["uncovered"])
                self.assertEqual((), coverage["ambiguous"])
                self.assertEqual(expected_count, len(coverage["resolved"]))
                self.assertTrue(coverage["valid"])
                for path in paths:
                    self.assertEqual(1, len(ledger.resolve_field_rules(path)), path)

        # The extended pack exercises every rule. The demonstration pack
        # exercises all but the rules beneath its null quality, comparison
        # and cohort role fields and its absent quality observation root.
        registered_patterns = {rule["path_pattern"] for rule in self.registry}
        extended_patterns = set(
            ledger.field_rule_coverage(self.extended_attested)["resolved"].values()
        )
        self.assertEqual(registered_patterns, extended_patterns)
        demonstration_patterns = set(
            ledger.field_rule_coverage(self.attested)["resolved"].values()
        )
        unexercised = registered_patterns - demonstration_patterns
        self.assertEqual(35, len(unexercised))
        self.assertTrue(
            all(
                pattern.startswith(
                    (
                        "evidence.analysis.quality.",
                        "evidence.analysis.comparison.",
                        "evidence.structured_plan.cohort_roles.",
                        "evidence.observation_roots.quality",
                    )
                )
                for pattern in unexercised
            ),
            sorted(unexercised),
        )

    def test_registry_is_immutable_and_patterns_cannot_overlap(self) -> None:
        with self.assertRaises(TypeError):
            self.registry[0]["presence"] = "optional"
        patterns = [rule["path_pattern"] for rule in self.registry]
        self.assertEqual(len(patterns), len(set(patterns)))
        overlaps = []
        for index, left in enumerate(patterns):
            left_parts = left.split(".")
            for right in patterns[index + 1 :]:
                right_parts = right.split(".")
                if len(left_parts) == len(right_parts) and all(
                    a == b or a == "*" or b == "*"
                    for a, b in zip(left_parts, right_parts)
                ):
                    overlaps.append((left, right))
        self.assertEqual([], overlaps)
        self.assertEqual((), ledger.resolve_field_rules("evidence.attacker_unknown"))

    def test_all_required_fields_and_array_cardinalities_are_enforced(self) -> None:
        for label, attested in (
            ("demonstration", self.attested),
            ("extended", self.extended_attested),
        ):
            with self.subTest(pack=label):
                missing, cardinality = _required_and_cardinality_failures(attested)
                self.assertEqual([], missing, f"required paths accepted: {missing}")
                self.assertEqual(
                    [],
                    cardinality,
                    f"array cardinality/duplicate accepted: {cardinality}",
                )

    def test_every_system_owned_path_rejects_mutation_after_outer_rehash(self) -> None:
        for label, attested, expected in (
            ("demonstration", self.attested, DEMONSTRATION_REJECTED),
            ("extended", self.extended_attested, EXTENDED_REJECTED),
        ):
            with self.subTest(pack=label):
                rejected, accepted = _system_owned_mutation_results(self, attested)
                self.assertEqual(
                    [], accepted, f"system-owned mutations accepted: {accepted}"
                )
                self.assertEqual(expected, len(rejected))

    def test_optional_quality_root_cannot_be_dropped_or_added(self) -> None:
        dropped = copy.deepcopy(self.extended_attested)
        del dropped["evidence"]["observation_roots"]["quality"]
        self.assertFalse(
            ledger.verify_pack_integrity(_rehash(dropped))["overall_valid"]
        )
        added = copy.deepcopy(self.attested)
        added["evidence"]["observation_roots"]["quality"] = copy.deepcopy(
            self.extended_attested["evidence"]["observation_roots"]["quality"]
        )
        self.assertFalse(
            ledger.verify_pack_integrity(_rehash(added))["overall_valid"]
        )

    def test_mutation_operator_classes_are_deterministic_and_rejected(self) -> None:
        cases = {
            "null": ("evidence.narrative.model_error", "attacker_value"),
            "boolean": ("evidence.privacy.prompt_content", True),
            "integer": ("evidence.privacy.minimum_cohort_size", 11),
            "float": (
                "evidence.analysis.baseline.usage.active_user_rate",
                self.attested["evidence"]["analysis"]["baseline"]["usage"][
                    "active_user_rate"
                ]
                + 1.0,
            ),
            "string": ("evidence.status", "attacker_status"),
            "list": ("evidence.analysis.cohort_ids", ["attacker"]),
            "object": ("evidence.analysis", {"attacker": True}),
            "enum": ("evidence.status", "unknown_enum"),
            "precision": (
                "evidence.analysis.coverage.baseline.paired_ratio",
                self.attested["evidence"]["analysis"]["coverage"]["baseline"][
                    "paired_ratio"
                ]
                + 0.00001,
            ),
            "bounds": ("evidence.privacy.minimum_cohort_size", -1),
            "extra": ("evidence", {**self.attested["evidence"], "attacker": True}),
            "duplicate_like": (
                "evidence.analysis.cohort_ids",
                [self.attested["evidence"]["analysis"]["cohort_ids"][0]] * 2,
            ),
            "authority_relabel": ("evidence.customer_context.authoritative", True),
            "source_relabel": (
                "evidence.authoritative_claims[0].source",
                "customer_provided",
            ),
            "version_relabel": (
                "evidence.authoritative_claims[0].registry_version",
                "999",
            ),
        }
        failures = []
        for name, (path, replacement) in cases.items():
            with self.subTest(operator=name):
                first = _mutated(self.attested, path, replacement)
                second = _mutated(self.attested, path, replacement)
                self.assertEqual(first, second)
                if ledger.verify_pack_integrity(first)["overall_valid"]:
                    failures.append(name)

        missing = copy.deepcopy(self.attested)
        _delete(missing, "evidence.status")
        self.assertFalse(ledger.verify_pack_integrity(_rehash(missing))["overall_valid"])
        self.assertEqual([], failures, f"mutation classes accepted: {failures}")

    def test_every_named_invariant_has_a_focused_exercise(self) -> None:
        exercises = {
            "analysis_canonical_derivation": (
                "evidence.analysis.baseline.usage.active_users",
                999,
                False,
            ),
            "canonical_digest_binding": ("pack_digest", "0" * 64, False),
            "closed_world_template_exactness": (
                "evidence.authoritative_claims[0].text",
                "forged",
                False,
            ),
            "customer_context_exact_projection": (
                "evidence.customer_context.records[0].value",
                "forged",
                True,
            ),
            "customer_plan_exact_projection": (
                "evidence.structured_plan.initiative_id",
                "forged",
                False,
            ),
            "financial_canonical_derivation": (
                "evidence.financial_values.aud.amount",
                1.0,
                False,
            ),
            "manifest_observation_count_binding": (
                "evidence.input_manifest.usage_aggregates.rows",
                1,
                False,
            ),
            "pack_identity_derivation": ("run_id", "0" * 16, False),
            "reviewer_record_binding": ("attestations[0].decision", "accept", True),
            "source_root_shape_and_bounds": (
                "evidence.input_manifest.usage_aggregates.size_bytes",
                1,
                False,
            ),
        }
        registered = {rule["derivation_rule_id"] for rule in self.registry}
        missing = sorted(registered - exercises.keys())
        stale = sorted(exercises.keys() - registered)
        self.assertEqual([], missing, f"missing invariant exercises: {missing}")
        self.assertEqual([], stale, f"stale invariant exercises: {stale}")
        for rule_id, (path, replacement, expected_valid) in exercises.items():
            with self.subTest(rule_id=rule_id):
                forged = _mutated(self.attested, path, replacement)
                self.assertEqual(
                    expected_valid,
                    ledger.verify_pack_integrity(forged)["overall_valid"],
                    rule_id,
                )

    def test_manifest_counts_and_smallest_cohort_bind_observations_and_exposure(self) -> None:
        paths = (
            "evidence.input_manifest.usage_aggregates.rows",
            "evidence.input_manifest.cycle_time_aggregates.rows",
            "evidence.analysis.coverage.baseline.usage_observations",
            "evidence.analysis.coverage.review.cycle_time_observations",
        )
        for path in paths:
            with self.subTest(path=path):
                value = _get(self.attested, path)
                forged = _mutated(self.attested, path, value + 1)
                self.assertFalse(ledger.verify_pack_integrity(forged)["overall_valid"])

        evidence = self.attested["evidence"]
        roots = evidence["observation_roots"]
        manifest = evidence["input_manifest"]
        coverage = evidence["analysis"]["coverage"]
        self.assertEqual(len(roots["usage"]), manifest["usage_aggregates"]["rows"])
        self.assertEqual(
            len(roots["cycle_time"]), manifest["cycle_time_aggregates"]["rows"]
        )
        self.assertEqual(
            len(roots["usage"]),
            coverage["baseline"]["usage_observations"]
            + coverage["review"]["usage_observations"],
        )
        smallest = min(row["cohort_size"] for row in roots["usage"])
        for window in ("baseline", "review"):
            observations = coverage[window]["usage_observations"]
            boundary = observations * smallest
            self.assertGreaterEqual(
                evidence["analysis"][window]["usage"]["cohort_exposures"], boundary
            )
            forged = _mutated(
                self.attested,
                f"evidence.analysis.{window}.usage.cohort_exposures",
                boundary - 1,
            )
            self.assertFalse(ledger.verify_pack_integrity(forged)["overall_valid"])

    def test_declared_customer_and_source_root_authenticity_boundaries(self) -> None:
        baseline = self.generated
        plan = json.loads(
            (ROOT / "data" / "baseline_plan.json").read_text(encoding="utf-8")
        )
        plan["known_confounders"][0]["description"] += " Customer restatement."
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            contextual = ledger.build_evidence_pack(
                ROOT / "data" / "usage_aggregates.csv",
                ROOT / "data" / "cycle_time_aggregates.csv",
                plan_path,
            )
            usage_path = root / "usage.csv"
            usage_path.write_bytes(
                (ROOT / "data" / "usage_aggregates.csv").read_bytes() + b"\r\n"
            )
            source_rewritten = ledger.build_evidence_pack(
                usage_path,
                ROOT / "data" / "cycle_time_aggregates.csv",
                ROOT / "data" / "baseline_plan.json",
            )

        authoritative = (
            "privacy",
            "retention",
            "analysis",
            "financial_values",
            "authoritative_claims",
            "limitations",
            "narrative",
            "review_policy",
        )
        for field in authoritative:
            self.assertEqual(
                baseline["evidence"][field], contextual["evidence"][field], field
            )
            self.assertEqual(
                baseline["evidence"][field], source_rewritten["evidence"][field], field
            )
        context = contextual["evidence"]["customer_context"]
        self.assertEqual("customer_provided", context["source"])
        self.assertEqual("unverified", context["verification_status"])
        self.assertIs(False, context["authoritative"])
        self.assertNotEqual(baseline["pack_digest"], contextual["pack_digest"])

        authority = source_rewritten["evidence"]["authority_contract"]
        self.assertEqual(
            "requires_original_inputs_or_signatures",
            authority["external_authenticity_scope"],
        )
        self.assertIs(False, authority["coherent_source_rewrite_detection"])
        self.assertTrue(ledger.verify_pack_integrity(source_rewritten)["overall_valid"])
        self.assertNotEqual(
            baseline["evidence"]["input_manifest"]["usage_aggregates"]["sha256"],
            source_rewritten["evidence"]["input_manifest"]["usage_aggregates"]["sha256"],
        )


if __name__ == "__main__":
    unittest.main()
