"""Generate synthetic usage exports for the intake adapters.

Every value is invented. The exports are shaped like the published formats and
carry the same weekly facts as the bundled synthetic usage aggregate, so each
adapter can be checked against a known answer.

Usage:
    python tools/synthetic_intake.py generate
    python tools/synthetic_intake.py check
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger_core.resources import resource_bytes  # noqa: E402

OUTPUT = ROOT / "data" / "intake"
COHORTS = {
    "case_ops_alpha": {"entity_id": "9001", "group": "Case Operations Alpha", "function": "Operations"},
    "case_ops_beta": {"entity_id": "9002", "group": "Case Operations Beta", "function": "Operations"},
}
ENTERPRISE_ID = "9000"


def _usage_rows() -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(resource_bytes("cohort_usage.csv").decode("utf-8"))))


def _monday(period: str) -> date:
    return date.fromisocalendar(int(period[:4]), int(period[6:]), 1)


def _split(total: int, parts: int) -> list[int]:
    base, extra = divmod(total, parts)
    return [base + (1 if index < extra else 0) for index in range(parts)]


def _json(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _report_day_records(cohort_id: str) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for row in _usage_rows():
        if row["cohort_id"] != cohort_id:
            continue
        active, events = int(row["active_users"]), int(row["usage_events"])
        weekday_events = _split(events, 5) + [0, 0]
        for offset in range(7):
            interactions = weekday_events[offset]
            records.append({
                "day": (_monday(row["period"]) + timedelta(days=offset)).isoformat(),
                "enterprise_id": ENTERPRISE_ID,
                "organization_id": COHORTS[cohort_id]["entity_id"],
                "daily_active_users": min(active, interactions),
                "weekly_active_users": active,
                "monthly_active_users": active,
                "user_initiated_interaction_count": interactions,
                "code_generation_activity_count": interactions * 3,
                "code_acceptance_activity_count": interactions,
            })
    return records


def _report_files() -> dict[str, str]:
    files: dict[str, str] = {}
    alpha = _report_day_records("case_ops_alpha")
    for index in range(0, len(alpha), 28):
        window = alpha[index:index + 28]
        files[f"usage_metrics_report/organization-28-day_{window[-1]['day']}.json"] = _json({
            "enterprise_id": ENTERPRISE_ID,
            "organization_id": COHORTS["case_ops_alpha"]["entity_id"],
            "report_start_day": window[0]["day"], "report_end_day": window[-1]["day"],
            "day_totals": window,
        })
    beta = _report_day_records("case_ops_beta")
    files["usage_metrics_report/organization-1-day_combined.ndjson"] = "".join(
        json.dumps(record, sort_keys=True) + "\n" for record in beta
    )
    files["usage_metrics_report/intake_map.json"] = _json({
        "schema_version": "intake_map.v1", "producer": "usage-metrics-report",
        "event_field": "user_initiated_interaction_count",
        "cohorts": [
            {"scope": "organization", "entity_id": value["entity_id"], "cohort_id": cohort_id,
             "cohort_size": int(next(row["cohort_size"] for row in _usage_rows() if row["cohort_id"] == cohort_id))}
            for cohort_id, value in COHORTS.items()
        ],
    })
    return files


def _dashboard_files() -> dict[str, str]:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow([
        "PersonId", "MetricDate", "Organization", "FunctionType",
        "Total assistant actions taken", "Total assistant active days", "Total assistant enabled days",
    ])
    for row in _usage_rows():
        cohort = COHORTS[row["cohort_id"]]
        size, active, events = int(row["cohort_size"]), int(row["active_users"]), int(row["usage_events"])
        week_start = _monday(row["period"]) - timedelta(days=1)
        actions = _split(events, active) + [0] * (size - active)
        for index in range(size):
            person = hashlib.sha256(f"synthetic-person:{row['cohort_id']}:{index}".encode()).hexdigest()[:12]
            writer.writerow([
                person, f"{week_start.month}/{week_start.day}/{week_start.year}",
                cohort["group"], cohort["function"], actions[index], min(5, actions[index]), 7,
            ])
    return {
        "usage_dashboard_export/dashboard_export_by_week.csv": stream.getvalue(),
        "usage_dashboard_export/intake_map.json": _json({
            "schema_version": "intake_map.v1", "producer": "usage-dashboard-export",
            "group_column": "Organization",
            "columns": {
                "actions": "Total assistant actions taken",
                "enabled_days": "Total assistant enabled days",
            },
            "cohorts": [{"group": value["group"], "cohort_id": cohort_id} for cohort_id, value in COHORTS.items()],
        }),
    }


def build_files() -> dict[str, str]:
    return {**_report_files(), **_dashboard_files()}


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    files = build_files()
    if command == "generate":
        for name, content in files.items():
            path = OUTPUT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
        print(f"Wrote {len(files)} synthetic intake files to {OUTPUT}")
        return 0
    if command == "check":
        stale = [name for name, content in files.items()
                 if not (OUTPUT / name).is_file() or (OUTPUT / name).read_bytes() != content.encode("utf-8")]
        print("Synthetic intake files are current." if not stale else "Stale: " + ", ".join(stale))
        return 1 if stale else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
