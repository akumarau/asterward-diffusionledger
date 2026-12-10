"""Producer registry and vendor export adapter requirements. Synthetic data only."""

import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from diffusionledger_core.cli import main as cli_main
from diffusionledger_core.contracts import DataValidationError, PrivacyViolation
from diffusionledger_core.evidence import build_evidence_pack_from_snapshots
from diffusionledger_core.handoff import analyse_handoff, export_adapter_handoff
from diffusionledger_core.handoff_protocol import (
    HandoffError,
    build_manifest,
    producer_registry,
    publish_bundle,
    read_bundle,
)
from diffusionledger_core.intake import ADAPTER_VERSION, ADAPTERS, convert_usage_export
from diffusionledger_core.resources import resource_bytes, resource_json

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "data" / "intake" / "usage_metrics_report"
DASHBOARD = ROOT / "data" / "intake" / "usage_dashboard_export"
RELAY_V1_CATALOG = {
    "schema_version": "fixture_catalog.v1",
    "fixtures": [{
        "id": "service-request-drafting.v1", "producer_version": "0.1.0",
        "artifacts": {
            "usage": "402d65ba4add7bd9e9419b1edefc76ca08de312f4833b2d5c3fbdea21a1878ed",
            "cycle_time": "aaf5f0645000e8e561e3f6bf0d98db9006e13c330e1deb405497ab061bf01155",
            "plan": "d1a6e0b623b37e168b79f607673fd797a85b0c30d836e1fad463b85d8c7784fe",
            "cost_context": "707c36ce6ef18bfa8ba1146a2c85a694e26da43bb627139b2e9d5031fc7630a7",
        },
    }],
}


def core_snapshots():
    return {
        "usage": resource_bytes("cohort_usage.csv"), "cycle_time": resource_bytes("cycle_time.csv"),
        "plan": resource_bytes("baseline_plan.json"),
    }


def relay_snapshots():
    return {**core_snapshots(), "cost_context": resource_bytes("cost_summary.json")}


def report_exports():
    return [path.read_bytes() for path in sorted(REPORT.iterdir()) if path.name != "intake_map.json"]


def report_map(**changes):
    document = json.loads((REPORT / "intake_map.json").read_bytes())
    document.update(changes)
    return json.dumps(document).encode()


def dashboard_export():
    return (DASHBOARD / "dashboard_export_by_week.csv").read_bytes()


def dashboard_map():
    return (DASHBOARD / "intake_map.json").read_bytes()


def day_record(day, organization="9001", weekly=8, interactions=5, **extra):
    return {
        "day": day, "organization_id": organization, "daily_active_users": 3,
        "weekly_active_users": weekly, "user_initiated_interaction_count": interactions,
        "code_generation_activity_count": 9, "code_acceptance_activity_count": 4, **extra,
    }


def week_of_records(**extra):
    return [day_record(f"2026-06-{day:02d}", **extra) for day in range(1, 8)]


def ndjson(records):
    return "".join(json.dumps(record) + "\n" for record in records).encode()


class ProducerRegistryTests(unittest.TestCase):
    def test_version_one_catalog_registers_only_the_default_producer(self):
        self.assertEqual(
            {"asterward-relay": ("usage", "cycle_time", "plan", "cost_context")},
            producer_registry(RELAY_V1_CATALOG),
        )
        manifest = build_manifest(relay_snapshots(), "service-request-drafting.v1", "0.1.0", RELAY_V1_CATALOG)
        self.assertEqual({"id": "asterward-relay", "version": "0.1.0"}, manifest["producer"])

    def test_relay_manifest_is_identical_under_both_catalog_versions(self):
        installed = resource_json("fixture_catalog.json")
        self.assertEqual("fixture_catalog.v2", installed["schema_version"])
        self.assertEqual(
            build_manifest(relay_snapshots(), "service-request-drafting.v1", "0.1.0", RELAY_V1_CATALOG),
            build_manifest(relay_snapshots(), "service-request-drafting.v1", "0.1.0", installed),
        )

    def test_installed_catalog_registers_every_adapter_without_a_cost_role(self):
        registry = producer_registry(resource_json("fixture_catalog.json"))
        self.assertEqual({"asterward-relay", *ADAPTERS}, set(registry))
        for producer in ADAPTERS:
            self.assertEqual(("usage", "cycle_time", "plan"), registry[producer])

    def test_unregistered_producer_is_refused_on_build_and_read(self):
        catalog = resource_json("fixture_catalog.json")
        with self.assertRaises(HandoffError) as raised:
            build_manifest(core_snapshots(), "usage-metrics-report-sample.v1", ADAPTER_VERSION, catalog, "another-vendor")
        self.assertEqual("producer_invalid", raised.exception.code)
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle"
            export_adapter_handoff("usage-metrics-report", "usage-metrics-report-sample.v1", **core_snapshots(), directory=bundle)
            with self.assertRaises(HandoffError) as raised:
                read_bundle(bundle, RELAY_V1_CATALOG)
            self.assertEqual("producer_invalid", raised.exception.code)

    def test_producer_cannot_claim_another_producers_fixture_or_version(self):
        catalog = resource_json("fixture_catalog.json")
        for producer, version in (("usage-dashboard-export", ADAPTER_VERSION), ("usage-metrics-report", "9.9.9")):
            with self.subTest(producer=producer, version=version), self.assertRaises(HandoffError) as raised:
                build_manifest(core_snapshots(), "usage-metrics-report-sample.v1", version, catalog, producer)
            self.assertEqual("producer_invalid", raised.exception.code)
        with self.assertRaises(HandoffError) as raised:
            build_manifest(core_snapshots(), "service-request-drafting.v1", "0.1.0", catalog)
        self.assertEqual("role_invalid", raised.exception.code)

    def test_bundle_must_hold_exactly_the_roles_of_its_producer(self):
        catalog = resource_json("fixture_catalog.json")
        with self.assertRaises(HandoffError) as raised:
            build_manifest(relay_snapshots(), "usage-metrics-report-sample.v1", ADAPTER_VERSION, catalog, "usage-metrics-report")
        self.assertEqual("role_invalid", raised.exception.code)
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle"
            export_adapter_handoff("usage-metrics-report", "usage-metrics-report-sample.v1", **core_snapshots(), directory=bundle)
            (bundle / "cost_summary.json").write_bytes(resource_bytes("cost_summary.json"))
            with self.assertRaises(HandoffError) as raised:
                read_bundle(bundle, catalog)
            self.assertEqual("role_invalid", raised.exception.code)

    def test_changed_adapter_bytes_fail_even_after_outer_rehash(self):
        catalog = resource_json("fixture_catalog.json")
        changed = core_snapshots()
        changed["usage"] = changed["usage"].replace(b",24,8,24", b",24,9,24", 1)
        with self.assertRaises(HandoffError) as raised:
            build_manifest(changed, "usage-metrics-report-sample.v1", ADAPTER_VERSION, catalog, "usage-metrics-report")
        self.assertEqual("fixture_unapproved", raised.exception.code)

    def test_malformed_registry_is_refused(self):
        installed = resource_json("fixture_catalog.json")
        mutations = (
            lambda c: c["producers"].append(copy.deepcopy(c["producers"][0])),
            lambda c: c["producers"][1].update(roles=["usage", "plan"]),
            lambda c: c["producers"][1].update(roles=["usage", "cycle_time", "plan", "invoice"]),
            lambda c: c["producers"][1].update(id="Not A Producer"),
            lambda c: c["producers"][1].update(extra=True),
            lambda c: c.update(producers=[]),
            lambda c: c["fixtures"][1].update(producer_id="unregistered"),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                catalog = copy.deepcopy(installed)
                mutate(catalog)
                with self.assertRaises(HandoffError):
                    build_manifest(core_snapshots(), "usage-metrics-report-sample.v1", ADAPTER_VERSION, catalog, "usage-metrics-report")


class AdapterHandoffTests(unittest.TestCase):
    def test_bridge_11_adapter_bundle_gives_the_same_pack_as_the_normal_path(self):
        expected = build_evidence_pack_from_snapshots(
            resource_bytes("cohort_usage.csv"), resource_bytes("cycle_time.csv"), resource_bytes("baseline_plan.json"), None,
        )
        conversions = {
            "usage-metrics-report": convert_usage_export("usage-metrics-report", report_exports(), report_map())[0],
            "usage-dashboard-export": convert_usage_export("usage-dashboard-export", [dashboard_export()], dashboard_map())[0],
        }
        for producer, usage in conversions.items():
            with self.subTest(producer=producer), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                export_adapter_handoff(
                    producer, f"{producer}-sample.v1", usage,
                    resource_bytes("cycle_time.csv"), resource_bytes("baseline_plan.json"), root / "bundle",
                )
                result = analyse_handoff(root / "bundle", root / "output")
                self.assertEqual(expected, result["pack"])
                self.assertEqual({"id": producer, "version": ADAPTER_VERSION}, result["producer"])
                self.assertIsNone(result["cost_context"])
                self.assertFalse(result["cost_context_authoritative"])
                self.assertFalse((root / "output" / "cost_context.json").exists())
                self.assertNotIn(producer, json.dumps(result["pack"]))

    def test_relay_bundle_still_carries_its_cost_context(self):
        catalog = resource_json("fixture_catalog.json")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = build_manifest(relay_snapshots(), "service-request-drafting.v1", "0.1.0", catalog)
            publish_bundle(root / "bundle", relay_snapshots(), manifest, catalog)
            result = analyse_handoff(root / "bundle", root / "output")
            self.assertEqual("asterward-relay", result["producer"]["id"])
            self.assertEqual(16, len(result["cost_context"]["rows"]))
            self.assertTrue((root / "output" / "cost_context.json").is_file())

    def test_command_line_converts_exports_and_refuses_a_per_user_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            arguments = ["convert-usage", "--producer", "usage-metrics-report", "--map", str(REPORT / "intake_map.json"),
                         "--output", str(root / "usage.csv"), "--report", str(root / "report.json")]
            for path in sorted(REPORT.iterdir()):
                if path.name != "intake_map.json":
                    arguments += ["--export", str(path)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(0, cli_main(arguments))
            self.assertEqual(resource_bytes("cohort_usage.csv"), (root / "usage.csv").read_bytes())
            report = json.loads((root / "report.json").read_text())
            self.assertEqual("intake_report.v1", report["schema_version"])
            per_user = root / "users.ndjson"
            per_user.write_bytes(ndjson([day_record("2026-06-01", user_id=7, user_login="synthetic")]))
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(2, cli_main([
                    "convert-usage", "--producer", "usage-metrics-report", "--export", str(per_user),
                    "--map", str(REPORT / "intake_map.json"), "--output", str(root / "refused.csv"),
                ]))
            self.assertFalse((root / "refused.csv").exists())

    def test_synthetic_exports_are_current_with_their_generator(self):
        completed = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "synthetic_intake.py"), "check"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)


class UsageMetricsAdapterTests(unittest.TestCase):
    def convert(self, records, **changes):
        return convert_usage_export("usage-metrics-report", [ndjson(records)], report_map(**changes))

    def test_sample_reports_reproduce_the_bundled_usage_aggregate(self):
        usage, report = convert_usage_export("usage-metrics-report", report_exports(), report_map())
        self.assertEqual(resource_bytes("cohort_usage.csv"), usage)
        self.assertEqual(16, report["rows_written"])
        self.assertEqual([], report["omitted_incomplete_weeks"])

    def test_weekly_actives_come_from_the_sunday_record_and_events_are_summed(self):
        records = week_of_records()
        records[6]["weekly_active_users"] = 12
        usage, _ = self.convert(records)
        self.assertEqual(b"2026-W23,case_ops_alpha,24,12,35", usage.splitlines()[1])

    def test_incomplete_week_is_omitted_and_reported_not_filled(self):
        usage, report = self.convert(week_of_records() + [day_record("2026-06-08"), day_record("2026-06-09")])
        self.assertEqual(2, len(usage.splitlines()))
        self.assertEqual(
            [{"cohort_id": "case_ops_alpha", "period": "2026-W24", "days_present": 2}],
            report["omitted_incomplete_weeks"],
        )
        with self.assertRaises(DataValidationError):
            self.convert([day_record("2026-06-08")])

    def test_per_user_exports_are_a_privacy_refusal(self):
        for field, value in (("user_id", 41), ("user_login", "synthetic"), ("login", "synthetic"), ("assignee", {})):
            with self.subTest(field=field), self.assertRaises(PrivacyViolation):
                self.convert(week_of_records(**{field: value}))
        with self.assertRaises(PrivacyViolation):
            convert_usage_export("usage-metrics-report", [json.dumps({"total_seats": 30, "seats": []}).encode()], report_map())

    def test_population_is_declared_never_assumed(self):
        with self.assertRaises(DataValidationError):
            self.convert(week_of_records(organization="4242"))
        with self.assertRaises(DataValidationError):
            self.convert(week_of_records(weekly=25))
        small = json.loads(report_map())
        small["cohorts"][0]["cohort_size"] = 9
        with self.assertRaises(PrivacyViolation):
            convert_usage_export("usage-metrics-report", [ndjson(week_of_records())], json.dumps(small).encode())

    def test_inconsistent_counts_are_refused_not_adjusted(self):
        with self.assertRaises(DataValidationError):
            self.convert(week_of_records(interactions=0))
        with self.assertRaises(DataValidationError):
            self.convert(week_of_records(weekly=20, interactions=1))
        conflicting = week_of_records() + [day_record("2026-06-03", interactions=99)]
        with self.assertRaises(DataValidationError):
            self.convert(conflicting)

    def test_event_field_is_limited_to_approved_activity_counts(self):
        usage, report = self.convert(week_of_records(), event_field="code_acceptance_activity_count")
        self.assertEqual(b"2026-W23,case_ops_alpha,24,8,28", usage.splitlines()[1])
        self.assertIn("code_acceptance_activity_count", report["definitions"]["usage_events"])
        with self.assertRaises(DataValidationError):
            self.convert(week_of_records(), event_field="loc_added_sum")

    def test_other_shapes_are_refused(self):
        for data in (b"", b"not json", b'{"report_day": "2026-06-01", "download_links": []}', b"[1, 2]"):
            with self.subTest(data=data), self.assertRaises(DataValidationError):
                convert_usage_export("usage-metrics-report", [data], report_map())
        with self.assertRaises(DataValidationError):
            convert_usage_export("usage-metrics-report", [ndjson(week_of_records())], dashboard_map())


class DashboardAdapterTests(unittest.TestCase):
    HEADER = "PersonId,MetricDate,Organization,Total assistant actions taken,Total assistant enabled days"

    def export(self, rows, header=None):
        return ((header or self.HEADER) + "\n" + "\n".join(rows) + "\n").encode()

    def people(self, count=12, date="2026-05-31", group="Case Operations Alpha", actions=2, enabled=7):
        return [f"p{index:03d},{date},{group},{actions},{enabled}" for index in range(count)]

    def convert(self, rows, header=None, intake_map=None):
        return convert_usage_export("usage-dashboard-export", [self.export(rows, header)], intake_map or dashboard_map())

    def test_sample_export_reproduces_the_bundled_usage_aggregate(self):
        usage, report = convert_usage_export("usage-dashboard-export", [dashboard_export()], dashboard_map())
        self.assertEqual(resource_bytes("cohort_usage.csv"), usage)
        self.assertEqual(0, report["person_rows_retained"])

    def test_report_and_output_hold_no_person_keys(self):
        usage, report = convert_usage_export("usage-dashboard-export", [dashboard_export()], dashboard_map())
        people = {line.split(",")[0] for line in dashboard_export().decode().splitlines()[1:]}
        text = usage.decode() + json.dumps(report)
        self.assertGreater(len(people), 40)
        for person in people:
            self.assertNotIn(person, text)

    def test_cohort_size_counts_licensed_people_and_week_maps_to_the_following_monday(self):
        rows = self.people(12) + ["p900,2026-05-31,Case Operations Alpha,5,0", "p901,2026-05-31,Elsewhere,5,7"]
        rows[0] = "p000,2026-05-31,Case Operations Alpha,0,7"
        usage, report = self.convert(rows)
        self.assertEqual(b"2026-W23,case_ops_alpha,12,11,22", usage.splitlines()[1])
        self.assertEqual(1, report["rows_without_enabled_days_excluded"])
        self.assertEqual(1, report["groups_not_mapped"])

    def test_iso_and_slash_dates_agree(self):
        self.assertEqual(self.convert(self.people(date="2026-05-31"))[0], self.convert(self.people(date="5/31/2026"))[0])

    def test_identifiable_exports_are_a_privacy_refusal(self):
        with self.assertRaises(PrivacyViolation):
            self.convert([row + ",x" for row in self.people()], self.HEADER + ",UserPrincipalName")
        with self.assertRaises(PrivacyViolation):
            self.convert([row + ",x" for row in self.people()], self.HEADER + ",Directory Object ID")
        rows = self.people()
        rows[3] = "someone@example.com,2026-05-31,Case Operations Alpha,2,7"
        with self.assertRaises(PrivacyViolation):
            self.convert(rows)

    def test_group_below_the_floor_is_a_privacy_refusal(self):
        with self.assertRaises(PrivacyViolation):
            self.convert(self.people(9))

    def test_daily_exports_repeats_and_bad_values_are_refused(self):
        with self.assertRaises(DataValidationError):
            self.convert(self.people(date="2026-06-01"))
        with self.assertRaises(DataValidationError):
            self.convert(self.people() + ["p000,2026-05-31,Case Operations Alpha,1,7"])
        with self.assertRaises(DataValidationError):
            self.convert(self.people(actions="2.5"))
        with self.assertRaises(DataValidationError):
            self.convert(self.people(), "PersonId,MetricDate,Organization,Total assistant actions taken")
        usage, _ = self.convert(self.people(actions=0))
        self.assertEqual(b"2026-W23,case_ops_alpha,12,0,0", usage.splitlines()[1])

    def test_metric_columns_are_declared_never_assumed(self):
        document = json.loads(dashboard_map())
        for change in ("drop_all", "drop_actions", "unknown_role"):
            changed = json.loads(json.dumps(document))
            if change == "drop_all":
                del changed["columns"]
            elif change == "drop_actions":
                del changed["columns"]["actions"]
            else:
                changed["columns"]["licence"] = "Licence"
            with self.subTest(change=change), self.assertRaises(DataValidationError):
                self.convert(self.people(), intake_map=json.dumps(changed).encode())

    def test_an_undeclared_identifier_column_is_a_privacy_refusal(self):
        with self.assertRaises(PrivacyViolation):
            self.convert([row + ",x" for row in self.people()], self.HEADER + ",Account Id")
        usage, _ = self.convert([row + ",x" for row in self.people()], self.HEADER + ",FunctionType")
        self.assertEqual(b"2026-W23,case_ops_alpha,12,12,24", usage.splitlines()[1])

    def test_column_names_can_be_declared_for_a_different_header(self):
        intake_map = json.dumps({
            "schema_version": "intake_map.v1", "producer": "usage-dashboard-export", "group_column": "FunctionType",
            "columns": {"actions": "Actions", "enabled_days": "Enabled"},
            "cohorts": [{"group": "Operations", "cohort_id": "operations"}],
        }).encode()
        rows = [f"p{index:03d},2026-05-31,Operations,3,7" for index in range(10)]
        usage, _ = self.convert(rows, "PersonId,MetricDate,FunctionType,Actions,Enabled", intake_map)
        self.assertEqual(b"2026-W23,operations,10,10,30", usage.splitlines()[1])


if __name__ == "__main__":
    unittest.main()
