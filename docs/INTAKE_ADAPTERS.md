# Intake adapters

Asterward Diffusion Ledger reads one usage shape: five columns, one row per
week and cohort. An intake adapter converts a vendor's usage export into that
shape, so the evidence does not depend on which assistant an organisation
bought or on Asterward Relay being installed.

Two adapters ship in this release. A producer id names the shape of an
export, not the company that makes it. Both adapters were written against
published vendor documentation as read on 10 December 2026 and are tested on
synthetic exports only. Neither has been run on a real export. Check the
[open points](#open-points) against a real file before relying on either.

| Producer id | Reads | Level of the export | Cohort size comes from |
|---|---|---|---|
| `usage-metrics-report` | Daily usage metrics reports for an organisation or enterprise, as JSON. | Aggregate. | The intake map. The report carries no seat count. |
| `usage-dashboard-export` | A weekly usage dashboard export, as CSV. | One row per de-identified person per week. | A count of licensed people per group in the export. |

[Vendor formats](#vendor-formats-these-adapters-follow) explains how these
shapes relate to published vendor formats.

## What an adapter may and may not do

- It writes only `period`, `cohort_id`, `cohort_size`, `active_users` and
  `usage_events`. The output then passes the same privacy and data checks as
  any other usage file.
- It never infers a population from activity. A missing population is a
  refusal, not a default.
- It never adjusts a count to make a row pass. Inconsistent counts are a
  refusal that names the cohort and week.
- It never fills a missing week. An incomplete week is left out and listed in
  the conversion report.
- It writes a conversion report that states how each column was derived. The
  report holds no person keys.

Usage is still only the exposure side of the evidence. Cycle time and the
baseline plan come from the organisation, as before.

## Commands

Convert an export, then analyse as usual:

```powershell
diffusionledger convert-usage --producer usage-metrics-report --export .\organization-28-day.json --map .\intake_map.json --output .\usage.csv --report .\intake_report.json
diffusionledger analyse --usage .\usage.csv --cycle-time .\cycle_time.csv --plan .\plan.json --output .\output
```

Repeat `--export` to combine several files. Exit code 2 is a privacy refusal
and 3 is a data refusal. Nothing is written on a refusal.

Try it with the bundled synthetic exports:

```powershell
python tools\synthetic_intake.py generate
diffusionledger convert-usage --producer usage-dashboard-export --export .\data\intake\usage_dashboard_export\dashboard_export_by_week.csv --map .\data\intake\usage_dashboard_export\intake_map.json --output .\output\usage.csv
```

Both synthetic exports convert to the bundled synthetic usage aggregate byte
for byte. `tests/test_intake.py` holds that as a test.

## Check a real export before converting it

The adapters have run on synthetic exports only. `inspect-export` shows
whether a real export has the shape they expect, without showing any of its
content. Run it on the machine that holds the export.

```powershell
diffusionledger inspect-export --export .\real-export.csv
diffusionledger inspect-export --export .\real-export.json --output .\structure.json
```

The report holds:

- The layout: size, encoding, line endings, delimiter, row and column counts.
- Each column name or JSON path.
- The kinds of value found under each: whole number, decimal, text, a named
  date format, email address, GUID or empty, with a count of each.
- For dates: whether month or day comes first, how many distinct dates there
  are, their spacing and the weekdays they fall on.
- The number of distinct values and the shortest and longest text length.
- A fit list for the matching adapter, marked `ok`, `note` or `problem`.

The report never holds a cell value, a JSON value, a date, a number taken
from the data or a person key. Its only figures are counts.
`tests/test_export_inspector.py` plants recognisable values in synthetic
exports and asserts that none reaches the report.

A name is printed only when it looks like a plain column or field name:

- A name that holds an email address, a GUID or a long number, or uses
  unusual characters, is withheld and its position is kept.
- If any cell of the first row of a delimited file reads as a number, date,
  email address or GUID, or repeats lower down its column, the first row is
  treated as data and every column name is withheld.
- A JSON field name that reads as data is folded into `{*}`. So is every
  field name of an object with more than 40 of them, because such an object
  is usually keyed by data.

The inspector cannot tell that a short plain word is a person or team name
used as a column or field name. If an export is pivoted or keyed by names,
add `--withhold-names` to leave every name out. Read a report before sharing
it. The report is a working aid. It is not an evidence input and no evidence
pack refers to it.

Exit code 3 means the file could not be read as delimited text, JSON or
NDJSON. Nothing is written then, and the message never quotes the file.

## Handoff bundles from an adapter

The [aggregate handoff](AGGREGATE_HANDOFF.md) now accepts any producer the
installed fixture catalog registers. This package registers
`asterward-relay`, `usage-metrics-report` and `usage-dashboard-export`.

The handoff contract remains synthetic only and bound to approved fixtures.
So `export-handoff` publishes a bundle only for the approved synthetic
samples, `usage-metrics-report-sample.v1` and
`usage-dashboard-export-sample.v1`:

```powershell
diffusionledger export-handoff --producer usage-metrics-report --fixture usage-metrics-report-sample.v1 --usage .\usage.csv --cycle-time .\cycle_time.csv --plan .\plan.json --output .\handoff
diffusionledger analyse-handoff --bundle .\handoff --output .\evidence
```

An adapter bundle has three artifacts and no cost context. Customer
aggregates go through `convert-usage` and `analyse`, not through a bundle.
Opening the bundle path to customer data is a separate governance decision.

## Usage metrics report adapter

**Accepted files.** The `organization-1-day`, `organization-28-day`,
`enterprise-1-day` and `enterprise-28-day` reports, as a JSON document, a JSON
array or one JSON object per line. A 28 day report is read through its
`day_totals` list.

**Refused files.** Anything with a top level `user_id`, `user_login`, `login`,
`assignee` or `seats` field. That covers the per-user reports, the user to
team mapping, the seat list and the activity report. This is a privacy
refusal.

| Usage column | Source |
|---|---|
| `period` | ISO week of `day`. A week is used only when all seven daily records are present. |
| `cohort_id` | The intake map entry for the record's `organization_id`, or `enterprise_id` when there is no organisation. |
| `cohort_size` | The intake map. Take it from a seat count held for the same weeks. |
| `active_users` | `weekly_active_users` on the Sunday record, which is the distinct count over the seven days ending that day. |
| `usage_events` | Sum over the week of `user_initiated_interaction_count`, or of the `event_field` the intake map names. |

Intake map:

```json
{
  "schema_version": "intake_map.v1",
  "producer": "usage-metrics-report",
  "event_field": "user_initiated_interaction_count",
  "cohorts": [
    {"scope": "organization", "entity_id": "9001", "cohort_id": "case_ops_alpha", "cohort_size": 24}
  ]
}
```

`event_field` is optional. It may be `user_initiated_interaction_count`,
`code_generation_activity_count` or `code_acceptance_activity_count`.

**Limits.**

- A cohort is a whole organisation or enterprise. The vendor publishes no
  aggregate team report, so team cohorts are out of scope for this adapter.
- A person in several organisations is counted in each. Do not add
  organisation cohorts together as if they were disjoint.
- An export entity the map does not declare is a refusal. So is an active
  user count above the declared cohort size.

## Usage dashboard export adapter

**This adapter reads person-level rows.** The vendor offers no aggregate
export, so the adapter aggregates in memory and keeps nothing else. It is the
only place in the package that reads a row about one person. Run it where the
export already lives, and pass on only the usage file it writes.

**Accepted files.** The weekly de-identified export, one row per `PersonId`
per week, dated on the Sunday that starts the week.

**Refused files.** An export with an identifying column such as
`UserPrincipalName` or `Email`, or with a person key that looks like an email
address or a name. Any column the intake map does not declare whose name ends
in `Id` is treated as an identifier and refused too. This is a privacy
refusal. The daily export is refused as a data error, because its rows are
not dated on a Sunday.

| Usage column | Source |
|---|---|
| `period` | ISO week of the Monday after `MetricDate`. See the week note below. |
| `cohort_id` | The intake map entry for the row's group value. Unmapped groups are not exported. |
| `cohort_size` | People in the group with the declared `enabled_days` column above zero that week. |
| `active_users` | Those people with the declared `actions` column above zero that week. |
| `usage_events` | Sum of the declared `actions` column over those people that week. |

Intake map:

```json
{
  "schema_version": "intake_map.v1",
  "producer": "usage-dashboard-export",
  "group_column": "Organization",
  "columns": {
    "actions": "Total assistant actions taken",
    "enabled_days": "Total assistant enabled days"
  },
  "cohorts": [
    {"group": "Case Operations Alpha", "cohort_id": "case_ops_alpha"}
  ]
}
```

`columns` must name the export's headers for `actions` and `enabled_days`.
The adapter assumes no metric header, because the header carries the
vendor's product name. `columns` may also rename `person` and `date`, which
default to `PersonId` and `MetricDate`. The bundled synthetic export uses the
neutral headers shown above.

**Limits.**

- **Week.** The export week runs Sunday to Saturday. The ledger uses ISO
  weeks, Monday to Sunday. Each export week is reported under the ISO week of
  the following Monday, so six of its seven days fall in the named week. Align
  cycle time weeks the same way, or state the one day offset in the plan.
- **Floor.** A mapped group with fewer than ten licensed people in any week
  is a privacy refusal for the whole conversion. The vendor's own minimum
  group size is not documented as applying to the export, so the adapter
  enforces the ledger's floor itself.
- **Unlicensed activity.** Rows with zero enabled days are left out of every
  count and reported as a number.

## Open points

Check these against a real export before a pilot. `inspect-export` answers
most of them without exposing values.

| Point | What the documentation says | What the adapter does |
|---|---|---|
| Report file layout | Described as NDJSON. The published example shows a JSON array. | Accepts both. |
| Report `weekly_active_users` | A trailing seven day distinct count. Some surface specific weekly fields use a different window. | Uses only `weekly_active_users`. |
| Report active user definition | `daily_active_users` can include users seen only through server telemetry. | An active count above the event count is refused, not adjusted. |
| Dashboard header strings | Shown in a screenshot, not listed as text. | Assumes no metric header. The intake map declares them. |
| Dashboard `MetricDate` | Example dates fall on Sundays. The raw date format is not stated. | Accepts `YYYY-MM-DD` and `M/D/YYYY`, and requires a Sunday. |
| Dashboard export status | Public preview. | No dependency on preview-only columns. |

## Vendor formats these adapters follow

Each adapter follows one vendor's published export format, as read on
10 December 2026. This repository does not name the vendors. Nothing in the
code, the producer ids, the tests or the synthetic data depends on a vendor
name.

For the dashboard export, the metric headers carry the vendor's product
name. Copy the two headers from your own export into `columns` in the intake
map.

## Adding a producer

1. Write an adapter in `diffusionledger_core/intake.py` and add it to `ADAPTERS`.
2. Add synthetic exports to `tools/synthetic_intake.py` and regenerate.
3. Register the producer and its approved sample fixture in
   `diffusionledger_core/resources/fixture_catalog.json`.
4. Leave `handoff_protocol.py` alone. It reads the registry from the catalog.
