"""Structure-only export inspector. Synthetic data only.

The central requirement is negative: no value from an export may reach the
report. Most tests here plant recognisable values and assert they are absent.
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from diffusionledger_core.cli import main as cli_main
from diffusionledger_core.contracts import DataValidationError, MAX_AGGREGATE_INPUT_BYTES
from diffusionledger_core.export_inspector import (
    EXPORT_STRUCTURE_SCHEMA,
    MAX_OBJECT_KEYS,
    inspect_export,
    render_structure_report,
)

ROOT = Path(__file__).resolve().parents[1]
INTAKE = ROOT / "data" / "intake"
DASHBOARD = INTAKE / "usage_dashboard_export" / "dashboard_export_by_week.csv"
REPORTS = (
    INTAKE / "usage_metrics_report" / "organization-28-day_2026-07-26.json",
    INTAKE / "usage_metrics_report" / "organization-1-day_combined.ndjson",
)

# Planted values. None of them may appear in any report.
PLANTED = (
    "zq-key-48151623", "pat.planted@example.org", "Quillfeather Planted Team",
    "7f3c2a10-9b4e-4d1a-8c55-0a1b2c3d4e5f", "918273", "5550.125", "13/02/2031",
    "2031-03-09", "2031-03-09T08:15:00Z", "77%", "4,815,162",
)


def _both(data: bytes, **options) -> str:
    report = inspect_export(data, **options)
    return render_structure_report(report) + json.dumps(report, sort_keys=True)


def _csv(header: str, *rows: str) -> bytes:
    return ("\n".join((header, *rows)) + "\n").encode("utf-8")


def _statuses(report: dict, producer: str) -> list[tuple[str, str]]:
    check = next(item for item in report["adapter_checks"] if item["producer"] == producer)
    return [(finding["status"], finding["text"]) for finding in check["findings"]]


def _problems(report: dict, producer: str) -> list[str]:
    return [text for status, text in _statuses(report, producer) if status == "problem"]


class NoValuesTests(unittest.TestCase):
    def test_planted_csv_values_never_reach_the_report(self) -> None:
        header = "PersonKey,Contact,Team,Reference,Count,Amount,Seen,Day,Stamp,Share,Total"
        row = ",".join(f'"{value}"' for value in PLANTED)
        output = _both(_csv(header, row, row.replace("zq-key-48151623", "zq-key-48151624")))
        for value in (*PLANTED, "zq-key-48151624"):
            with self.subTest(value=value):
                self.assertNotIn(value, output)
        for name in header.split(","):
            self.assertIn(name, output)

    def test_planted_json_values_never_reach_the_report(self) -> None:
        records = [
            {"login_text": PLANTED[0], "contact": PLANTED[1], "team": PLANTED[2], "ref": PLANTED[3],
             "count": 918273, "amount": 5550.125, "day": PLANTED[7], "stamp": PLANTED[8],
             "nested": {"inner": [PLANTED[2], 918273]}}
            for _ in range(3)
        ]
        for data in (json.dumps(records), "\n".join(json.dumps(record) for record in records)):
            output = _both(data.encode("utf-8"))
            for value in PLANTED[:4] + ("918273", "5550.125", PLANTED[7], PLANTED[8]):
                with self.subTest(value=value):
                    self.assertNotIn(value, output)
            self.assertIn("$[].nested.inner[]" if data.startswith("[") else "$.nested.inner[]", output)

    def test_no_value_of_the_synthetic_exports_reaches_the_report(self) -> None:
        import csv

        rows = list(csv.DictReader(io.StringIO(DASHBOARD.read_text(encoding="utf-8"))))
        output = _both(DASHBOARD.read_bytes())
        values = {row[column] for row in rows for column in ("PersonId", "MetricDate", "Organization", "FunctionType")}
        self.assertGreater(len(values), 40)
        for value in values:
            self.assertNotIn(value, output)
        for path in REPORTS:
            output = _both(path.read_bytes())
            for day in ("2026-06-", "2026-07-"):
                self.assertNotIn(day, output)

    def test_the_report_states_that_it_holds_no_values(self) -> None:
        report = inspect_export(DASHBOARD.read_bytes())
        self.assertIs(report["holds_values"], False)
        self.assertEqual(EXPORT_STRUCTURE_SCHEMA, report["schema_version"])
        self.assertIn("It holds no values.", render_structure_report(report))

    def test_the_same_bytes_give_the_same_report(self) -> None:
        first = json.dumps(inspect_export(DASHBOARD.read_bytes()), sort_keys=True)
        self.assertEqual(first, json.dumps(inspect_export(DASHBOARD.read_bytes()), sort_keys=True))


class NameWithholdingTests(unittest.TestCase):
    def test_column_names_that_look_like_data_are_withheld(self) -> None:
        cases = {
            "Owner pat.planted@example.org": "looks like an email address",
            "Tenant 7f3c2a10-9b4e-4d1a-8c55-0a1b2c3d4e5f": "looks like a GUID",
            "staff 4815162342": "holds a long number",
            "Quillfeather's \"team\"": "is not a plain column or field name",
            "x" * 65: "is not a plain column or field name",
        }
        for name, reason in cases.items():
            with self.subTest(name=name):
                quoted = '"' + name.replace('"', '""') + '"'
                report = inspect_export(_csv(f"Team,{quoted}", "alpha,1", "beta,2"))
                field = report["fields"][1]
                self.assertIsNone(field["name"])
                self.assertEqual(reason, field["name_withheld"])
                self.assertEqual(2, field["position"])
                self.assertNotIn(name, _both(_csv(f"Team,{quoted}", "alpha,1", "beta,2")))

    def test_a_column_name_that_is_itself_a_value_withholds_every_name(self) -> None:
        for name in ("2031-03-09", "918273", "77%", "pat.planted@example.org", "7f3c2a10-9b4e-4d1a-8c55-0a1b2c3d4e5f"):
            with self.subTest(name=name):
                data = _csv(f"Team,{name}", "alpha,1", "beta,2")
                report = inspect_export(data)
                self.assertTrue(report["csv"]["first_row_looks_like_data"])
                self.assertEqual(
                    ["the first row looks like data"] * 2, [field["name_withheld"] for field in report["fields"]]
                )
                self.assertNotIn(name, _both(data))
                self.assertEqual(
                    [("note", "Column names were withheld, so the fit was not checked.")],
                    _statuses(report, "usage-dashboard-export"),
                )

    def test_json_field_names_that_are_dates_or_numbers_are_folded(self) -> None:
        data = json.dumps({"2031-03-09": 1, "918273": 2, "plain": 3}).encode("utf-8")
        report = inspect_export(data)
        self.assertEqual(["$", "$.plain", "$.{*}"], [field["path"] for field in report["fields"]])
        self.assertNotIn("2031-03-09", _both(data))

    def test_a_blank_column_name_is_withheld(self) -> None:
        report = inspect_export(_csv("Team,", "alpha,1", "beta,2"))
        self.assertEqual("blank", report["fields"][1]["name_withheld"])

    def test_a_first_row_of_data_withholds_every_name(self) -> None:
        data = _csv("zq-key-48151623,Quillfeather Planted Team,3", "zq-key-48151624,Quillfeather Planted Team,4")
        report = inspect_export(data)
        self.assertTrue(report["csv"]["first_row_looks_like_data"])
        self.assertEqual({None}, {field["name"] for field in report["fields"]})
        output = _both(data)
        self.assertNotIn("zq-key", output)
        self.assertNotIn("Quillfeather", output)
        self.assertIn("The first row looks like data", output)

    def test_a_repeated_text_value_marks_the_first_row_as_data(self) -> None:
        data = _csv("Quillfeather Planted Team,keyone", "Quillfeather Planted Team,keytwo")
        self.assertTrue(inspect_export(data)["csv"]["first_row_looks_like_data"])
        self.assertNotIn("Quillfeather", _both(data))

    def test_names_can_be_withheld_on_request(self) -> None:
        output = _both(DASHBOARD.read_bytes(), withhold_names=True)
        for name in ("PersonId", "MetricDate", "Organization", "Total assistant"):
            self.assertNotIn(name, output)
        self.assertIn("names withheld on request", output)
        report = inspect_export(REPORTS[0].read_bytes(), withhold_names=True)
        self.assertNotIn("day_totals", json.dumps(report))
        self.assertNotIn("weekly_active_users", json.dumps(report))
        self.assertEqual(
            [("note", "Field names were withheld, so the fit was not checked.")],
            _statuses(report, "usage-metrics-report"),
        )

    def test_json_field_names_that_look_like_data_are_folded(self) -> None:
        document = {"people": {"pat.planted@example.org": {"count": 1}, "918273": {"count": 2}, "plain": {"count": 3}}}
        report = inspect_export(json.dumps(document).encode("utf-8"))
        paths = {field["path"]: field for field in report["fields"]}
        self.assertEqual(2, paths["$.people"]["field_names_withheld"])
        self.assertIn("$.people.{*}.count", paths)
        self.assertIn("$.people.plain.count", paths)
        self.assertEqual({"whole number": 2}, paths["$.people.{*}.count"]["kinds"])
        output = _both(json.dumps(document).encode("utf-8"))
        self.assertNotIn("pat.planted", output)
        self.assertNotIn("918273", output)

    def test_an_object_with_many_field_names_is_folded_whole(self) -> None:
        people = {f"quillname{chr(97 + index // 26)}{chr(97 + index % 26)}": {"count": index}
                  for index in range(MAX_OBJECT_KEYS + 1)}
        data = json.dumps({"by_person": people}).encode("utf-8")
        report = inspect_export(data)
        paths = {field["path"]: field for field in report["fields"]}
        self.assertEqual(MAX_OBJECT_KEYS + 1, paths["$.by_person"]["field_names_withheld"])
        self.assertEqual({"$", "$.by_person", "$.by_person.{*}", "$.by_person.{*}.count"}, set(paths))
        self.assertNotIn("quillname", _both(data))

    def test_an_object_at_the_limit_keeps_its_field_names(self) -> None:
        fields = {f"field_{chr(97 + index // 26)}{chr(97 + index % 26)}": index for index in range(MAX_OBJECT_KEYS)}
        report = inspect_export(json.dumps(fields).encode("utf-8"))
        self.assertEqual(MAX_OBJECT_KEYS + 1, len(report["fields"]))
        self.assertNotIn("field_names_withheld", report["fields"][0])


class KindAndDateTests(unittest.TestCase):
    def _kinds(self, *values: str) -> dict:
        return inspect_export(_csv("Team,Value", *(f'alpha,"{value}"' for value in values)))["fields"][1]

    def test_value_kinds(self) -> None:
        cases = {
            "12": "whole number", "-3": "whole number", "1,234,567": "whole number with thousands separators",
            "3.5": "decimal number", "3,5": "number with a decimal comma", "42%": "percentage",
            "TRUE": "true or false", "2031-03-09": "date YYYY-MM-DD", "2031/03/09": "date YYYY/MM/DD",
            "2031-W10": "week YYYY-Www", "2031-03": "month YYYY-MM", "9 Mar 2031": "date D Mon YYYY",
            "March 9, 2031": "date Month D, YYYY", "3/9/2031": "date N/N/YYYY", "9.3.2031": "date N.N.YYYY",
            "3/9/2031 8:15 AM": "date and time N/N/YYYY h:mm",
            "2031-03-09T08:15:00Z": "date and time YYYY-MM-DDThh:mm:ssZ",
            "2031-03-09 08:15:00.123+10:00": "date and time YYYY-MM-DD hh:mm:ss.fff+hh:mm",
            "pat.planted@example.org": "email address", "7f3c2a10-9b4e-4d1a-8c55-0a1b2c3d4e5f": "GUID",
            "2031-02-30": "text", "13/13/2031": "text", "plain words": "text", "": "empty",
        }
        for value, kind in cases.items():
            with self.subTest(value=value):
                self.assertEqual({kind: 1}, self._kinds(value)["kinds"])

    def test_month_first_dates_are_recognised(self) -> None:
        dates = self._kinds("5/31/2026", "6/7/2026", "6/14/2026")["dates"]
        self.assertEqual(
            {"order": "month first", "distinct_dates": 3, "weekdays": ["Sunday"], "spacing": "every 7 days"}, dates
        )

    def test_day_first_dates_are_recognised(self) -> None:
        dates = self._kinds("31/5/2026", "7/6/2026")["dates"]
        self.assertEqual("day first", dates["order"])
        self.assertEqual(["Sunday"], dates["weekdays"])

    def test_an_undecidable_order_reports_both_readings(self) -> None:
        dates = self._kinds("6/7/2026", "7/6/2026")["dates"]
        self.assertEqual("cannot be told: no part goes above 12", dates["order"])
        self.assertEqual(2, dates["if_month_first"]["distinct_dates"])
        self.assertEqual(2, dates["if_day_first"]["distinct_dates"])

    def test_mixed_orders_are_reported(self) -> None:
        self.assertEqual("mixed: both parts go above 12", self._kinds("5/31/2026", "31/5/2026")["dates"]["order"])

    def test_date_spacing(self) -> None:
        self.assertEqual("consecutive days", self._kinds("2031-03-09", "2031-03-10")["dates"]["spacing"])
        self.assertEqual("irregular", self._kinds("2031-03-09", "2031-03-10", "2031-03-14")["dates"]["spacing"])
        self.assertEqual("one date only", self._kinds("2031-03-09", "2031-03-09")["dates"]["spacing"])

    def test_notes_describe_values_without_showing_them(self) -> None:
        field = self._kinds("pat.planted@example.org", "Quillfeather Planted Team", "-4")
        self.assertEqual(
            ["Values look like email addresses.", "Some text values contain spaces.",
             "Every filled value is different.", "Some numbers are below zero."],
            field["notes"],
        )
        self.assertEqual({"shortest": 23, "longest": 25}, field["text_length"])

    def test_json_numbers_in_quotes_are_told_apart(self) -> None:
        records = [{"count": 3, "quoted": "3", "flag": True, "quoted_flag": "true", "none": None}]
        paths = {field["path"]: field["kinds"] for field in inspect_export(json.dumps(records).encode())["fields"]}
        self.assertEqual({"whole number": 1}, paths["$[].count"])
        self.assertEqual({"whole number in quotes": 1}, paths["$[].quoted"])
        self.assertEqual({"true or false": 1}, paths["$[].flag"])
        self.assertEqual({"true or false in quotes": 1}, paths["$[].quoted_flag"])
        self.assertEqual({"null": 1}, paths["$[].none"])


class LayoutTests(unittest.TestCase):
    def test_delimiters_and_line_endings(self) -> None:
        for mark, name in ((",", "comma"), (";", "semicolon"), ("\t", "tab"), ("|", "pipe")):
            with self.subTest(delimiter=name):
                data = f"Team{mark}Count\r\nalpha{mark}1\r\nbeta{mark}2\r\n".encode("utf-8")
                report = inspect_export(data)
                self.assertEqual(name, report["csv"]["delimiter"])
                self.assertEqual("CRLF", report["file"]["line_endings"])
                self.assertEqual(2, report["csv"]["columns"])
                self.assertEqual(2, report["csv"]["data_rows"])

    def test_encodings(self) -> None:
        text = "Team,Count\nalpha,1\n"
        self.assertEqual("UTF-8", inspect_export(text.encode("utf-8"))["file"]["encoding"])
        self.assertEqual(
            "UTF-8 with a byte order mark", inspect_export(text.encode("utf-8-sig"))["file"]["encoding"]
        )
        report = inspect_export(text.encode("utf-16"))
        self.assertEqual("UTF-16", report["file"]["encoding"])
        self.assertIn("The file is UTF-16. The adapter reads UTF-8 only.", _problems(report, "usage-dashboard-export"))

    def test_ragged_rows_and_repeated_names_are_counted(self) -> None:
        report = inspect_export(_csv("Team,Team,Count", "alpha,alpha,1", "beta,2"))
        self.assertEqual(1, report["csv"]["rows_with_another_field_count"])
        self.assertEqual(1, report["csv"]["repeated_column_names"])

    def test_json_layouts(self) -> None:
        self.assertEqual("JSON object", inspect_export(REPORTS[0].read_bytes())["file"]["layout"])
        self.assertEqual(
            "NDJSON, one JSON document per line", inspect_export(REPORTS[1].read_bytes())["file"]["layout"]
        )
        self.assertEqual("JSON array", inspect_export(b'[{"day": "2031-03-09"}]')["file"]["layout"])

    def test_unreadable_exports_are_refused_without_echoing_content(self) -> None:
        cases = {
            "workbook": b"PK\x03\x04 zq-key-48151623",
            "empty": b"  \n",
            "not text": b"Team,Count\n\xff\xfe\xfa zq-key-48151623\n"[::-1],
            "broken JSON": b'{"login_text": "zq-key-48151623", ',
            "too large": b"x" * (MAX_AGGREGATE_INPUT_BYTES + 1),
        }
        for label, data in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(DataValidationError) as caught:
                    inspect_export(data)
                self.assertNotIn("zq-key", str(caught.exception))

    def test_an_unexpected_error_cannot_quote_the_export(self) -> None:
        from unittest import mock

        with mock.patch(
            "diffusionledger_core.export_inspector._decode", side_effect=ValueError("zq-key-48151623")
        ):
            with self.assertRaises(DataValidationError) as caught:
                inspect_export(b"Team,Count\nalpha,1\n")
        self.assertEqual("the export could not be inspected.", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)

    def test_deep_nesting_is_bounded(self) -> None:
        document: object = "zq-key-48151623"
        for _ in range(60):
            document = {"inner": document}
        output = _both(json.dumps(document).encode("utf-8"))
        self.assertNotIn("zq-key", output)


class AdapterFitTests(unittest.TestCase):
    def test_the_synthetic_exports_fit_their_adapters(self) -> None:
        dashboard = inspect_export(DASHBOARD.read_bytes())
        self.assertEqual([], _problems(dashboard, "usage-dashboard-export"))
        self.assertIn(
            ("ok", "Every date is a Sunday, as the weekly export requires."),
            _statuses(dashboard, "usage-dashboard-export"),
        )
        self.assertEqual([], _statuses(dashboard, "usage-metrics-report"))
        for path in REPORTS:
            report = inspect_export(path.read_bytes())
            self.assertEqual([], _problems(report, "usage-metrics-report"))
            self.assertEqual([], _statuses(report, "usage-dashboard-export"))

    def test_dashboard_candidates_are_named(self) -> None:
        texts = [text for _, text in _statuses(inspect_export(DASHBOARD.read_bytes()), "usage-dashboard-export")]
        self.assertIn(
            'Whole number columns that could be declared as actions or enabled_days: '
            '"Total assistant actions taken", "Total assistant active days", "Total assistant enabled days".',
            texts,
        )
        self.assertIn('Text columns that could be declared as the group: "FunctionType", "Organization".', texts)

    def test_dashboard_problems_are_reported(self) -> None:
        rows = [f"key{index:02d},{day},Team A,{index}" for index in range(4) for day in ("6/1/2026", "6/8/2026")]
        cases = {
            "Not every date is a Sunday. Only the weekly export is supported.":
                _csv("PersonId,MetricDate,Organization,Actions", *rows),
            'Identifying columns: "Display Name", "UPN". The adapter refuses this export.':
                _csv("PersonId,MetricDate,UPN,Display Name", "key01,5/31/2026,a,b", "key02,5/31/2026,c,d"),
            'Column "PersonId" holds email addresses. Only the de-identified export is accepted.':
                _csv("PersonId,MetricDate,Actions", "pat.planted@example.org,5/31/2026,1"),
            "The person column holds values with spaces. The adapter treats those as identifiable.":
                _csv("PersonId,MetricDate,Actions", "Pat Planted,5/31/2026,1"),
            "The date column is day first. The adapter reads M/D/YYYY.":
                _csv("PersonId,MetricDate,Actions", "key01,31/5/2026,1"),
            "The date column is not always YYYY-MM-DD or M/D/YYYY.":
                _csv("PersonId,MetricDate,Actions", "key01,31 May 2026,1"),
            "No column holds only whole numbers at or above zero.":
                _csv("PersonId,MetricDate,Actions", "key01,5/31/2026,-1"),
        }
        for problem, data in cases.items():
            with self.subTest(problem=problem):
                self.assertIn(problem, _problems(inspect_export(data), "usage-dashboard-export"))

    def test_dashboard_notes_cover_missing_defaults_and_id_columns(self) -> None:
        report = inspect_export(_csv("Key,Week,TenantId,Actions", "key01,5/31/2026,t,1", "key02,5/31/2026,t,2"))
        notes = [text for status, text in _statuses(report, "usage-dashboard-export") if status == "note"]
        self.assertIn('No column named "PersonId". Declare the person column in the intake map.', notes)
        self.assertIn('No column named "MetricDate". Declare the date column in the intake map.', notes)
        self.assertIn(
            'Columns ending in id: "TenantId". The adapter refuses each one the intake map does not declare.', notes
        )

    def test_metrics_report_problems_are_reported(self) -> None:
        record = {"day": "2031-03-09", "daily_active_users": 4, "weekly_active_users": 6,
                  "organization_id": "9001", "user_initiated_interaction_count": 9}
        cases = {
            "Field weekly_active_users is missing. The adapter needs it.":
                {key: value for key, value in record.items() if key != "weekly_active_users"},
            "No organization_id or enterprise_id field. The adapter needs one to tell cohorts apart.":
                {key: value for key, value in record.items() if key != "organization_id"},
            "None of the supported event fields is present.":
                {key: value for key, value in record.items() if key != "user_initiated_interaction_count"},
            'Per-user fields present: "user_login". The adapter refuses per-user exports.':
                {**record, "user_login": "zq-key-48151623"},
            "Field day is not always a YYYY-MM-DD date.": {**record, "day": "3/9/2031"},
            "Field weekly_active_users is not always a whole number.": {**record, "weekly_active_users": "6"},
        }
        for problem, document in cases.items():
            with self.subTest(problem=problem):
                report = inspect_export(json.dumps([document]).encode("utf-8"))
                self.assertIn(problem, _problems(report, "usage-metrics-report"))
        self.assertEqual([], _problems(inspect_export(json.dumps([record]).encode()), "usage-metrics-report"))


class CommandTests(unittest.TestCase):
    def _run(self, *arguments: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli_main(["inspect-export", *arguments])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_the_command_prints_the_report_and_writes_json(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "structure.json"
            code, stdout, stderr = self._run("--export", str(DASHBOARD), "--output", str(target))
            self.assertEqual((0, ""), (code, stderr))
            self.assertIn(render_structure_report(inspect_export(DASHBOARD.read_bytes())), stdout)
            self.assertEqual(inspect_export(DASHBOARD.read_bytes()), json.loads(target.read_text(encoding="utf-8")))

    def test_the_command_can_withhold_names(self) -> None:
        code, stdout, _ = self._run("--export", str(DASHBOARD), "--withhold-names")
        self.assertEqual(0, code)
        self.assertNotIn("PersonId", stdout)

    def test_a_refusal_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "export.json"
            source.write_bytes(b'{"login_text": "zq-key-48151623", ')
            target = Path(folder) / "structure.json"
            code, stdout, stderr = self._run("--export", str(source), "--output", str(target))
            self.assertEqual(3, code)
            self.assertEqual("", stdout)
            self.assertNotIn("zq-key", stderr)
            self.assertFalse(target.exists())
            code, _, stderr = self._run("--export", str(Path(folder) / "absent.csv"))
            self.assertEqual(3, code)
            self.assertIn("file was not found", stderr)


if __name__ == "__main__":
    unittest.main()
