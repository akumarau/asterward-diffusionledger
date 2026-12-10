# Aggregate handoff specification

Contract: `aggregate_handoff.v1`. Design version: 1.1.0.
Status: implemented for approved synthetic fixtures in package release 0.1.0.
Design version 1.1.0 adds the producer registry. Bundles written under 1.0.0 are unchanged and still valid.
The independent producer and consumer use identical vendored protocol code.
See [installation](INSTALLATION.md) and [module handover](MODULES.md).

This specification is bundled identically in both repositories. Asterward Diffusion Ledger
owns the consumer contract. The optimizer implements its producer profile.
Neither installed package depends on a checkout of the other repository.

## Purpose and exclusions

Connect a real optimizer output to a real Asterward Diffusion Ledger analysis while keeping
their responsibilities separate. The first integration uses approved synthetic
fixtures only.

It does not export an individual retrospective audit, infer employee counts,
join people across services, calculate ROI or make a causal attribution.
Production aggregation is a later data governance decision.

![Proposed aggregate handoff and independent outcome evidence](diagrams/aggregate-handoff.svg)

[Editable handoff diagram](diagrams/aggregate-handoff.excalidraw)

## Independent evidence channels

| Channel | Origin | Permitted use |
| --- | --- | --- |
| Cohort usage | Explicit synthetic population and period facts processed by the optimizer. | Existing Asterward Diffusion Ledger aggregate usage input. |
| Cost context | Optimizer accounting over synthetic usage and a declared billing basis. | Separate contextual report. Not a confidence or benefit input. |
| Outcome evidence | Independently supplied synthetic cycle time aggregates. | Existing Asterward Diffusion Ledger outcome input. |
| Review plan | Explicit synthetic baseline, periods, thresholds and declared finance values. | Existing schema 2.0 plan. |

Sessions, prompts, turns, tokens and events are not people. A producer must not
derive `cohort_size` or `active_users` from those counts. Missing population
evidence stops export. It must not substitute ten as a convenient default.

The existing optimizer fixture has four task events. It is not enough to
establish cohort membership or outcome evidence. Add a separate approved
aggregate demo fixture rather than reinterpret those events.

## Producer registry

A consumer accepts a bundle only from a producer its own installed fixture
catalog registers. The registry is data in that catalog, not a name written
into the protocol code, so a package can approve further producers without
changing the shared codec.

| Catalog version | Registered producers | Fixture record fields |
| --- | --- | --- |
| `fixture_catalog.v1` | Only the default producer `asterward-relay`, with all four artifact roles. | `id`, `producer_version`, `artifacts`. |
| `fixture_catalog.v2` | Every entry of `producers`. Each entry has exactly `id` and `roles`. | `id`, `producer_id`, `producer_version`, `artifacts`. |

A producer identifier is 1 to 64 lower case letters, digits and hyphens. It
names a product or an export format. It is never a hostname, a tenant or a
person. Identifiers are unique within a catalog.

Every producer profile supplies the `usage`, `cycle_time` and `plan` roles.
The `cost_context` role is optional and belongs only to a producer that has an
accounting channel of its own. A profile cannot add any other role.

A fixture belongs to exactly one producer and one producer version. A producer
cannot publish or present another producer's fixture, even when every artifact
byte is the same.

Registration does not widen what may be sent. Every producer is held to the
same synthetic classification, approved fixture bytes, cohort floor and
aggregate columns. A producer that converts another system's export must not
derive `cohort_size` or `active_users` from activity counts, and must stop
when the export is at person level.

## Bundle layout

The bundle is a directory with a fixed set of system assigned filenames.
No archive extraction is required in the first implementation.

| Logical role | System assigned filename | Meaning |
| --- | --- | --- |
| Manifest | `handoff_manifest.json` | Version, classification, producer and artifact integrity records. |
| `usage` | `cohort_usage.csv` | Exact existing ledger usage columns. |
| `cycle_time` | `cycle_time.csv` | Independently supplied outcome columns. |
| `plan` | `baseline_plan.json` | Existing plan schema 2.0. |
| `cost_context` | `cost_summary.json` | Bounded, non authoritative optimizer accounting context. Present only when the producer profile declares this role. |

The directory holds the manifest and exactly the files of the roles the
producer profile declares. A cost context file from a producer whose profile
has no such role is an unexpected entry.

Reject missing or unexpected entries, symbolic links and alternate filenames.
The manifest contains logical roles, never customer controlled file paths.
Resolve each role from the code owned filename map.

## Manifest fields

| Field | Required meaning |
| --- | --- |
| `schema_version` | Exact string `aggregate_handoff.v1`. |
| `data_classification` | Exact string `synthetic` in this first profile. |
| `fixture_id` | Identifier in the installed, approved fixture catalog. |
| `producer` | Exactly `id` and `version`. ID is an identifier in the consumer's [producer registry](#producer-registry); version is a bounded package version string. No hostname or username. |
| `artifacts` | Exactly the roles of the producer profile: `usage`, `cycle_time` and `plan`, plus `cost_context` when the profile declares it. |
| Artifact `sha256` | SHA-256 of exact artifact bytes. |
| Artifact `size_bytes` | Exact nonnegative byte count, within role bounds. |
| Artifact `rows` | Required for CSV roles; exact parsed row count. Absent otherwise. |
| `bundle_digest` | SHA-256 of canonical manifest JSON excluding this field. |

Canonical manifest JSON uses UTF-8, sorted object keys, compact separators,
ASCII escaping and no NaN or infinity. Duplicate object keys fail parsing.
The manifest digest is an internal consistency record, not a signature.

A `synthetic` label alone does not establish provenance. Check the fixture ID
and artifacts against the approved fixture catalog and generator version.
New externally calibrated fixtures require a reviewed catalog update.

Proposed fixed bounds for this profile are:

| Artifact or value | Bound |
| --- | --- |
| Manifest | 64 KiB. |
| Each aggregate CSV | 64 MiB, preserving the existing ledger input ceiling. |
| Plan JSON | 2 MiB, preserving the existing ledger input ceiling. |
| Cost context JSON | 1 MiB and at most 1,024 aggregate rows. |
| JSON nesting and integer literals | Existing ledger bounds of 128 levels and 256 digits. |
| Producer version | At most 64 ASCII characters and present in the approved fixture metadata. |

Reject an oversized artifact before parsing it. Do not silently increase a
limit, truncate rows or use a more permissive parser on the handoff path.

## Input semantics

Usage columns are `period`, `cohort_id`, `cohort_size`, `active_users` and
`usage_events`. Outcome columns are `period`, `cohort_id`, `cohort_size`,
`median_cycle_time_hours` and `completed_items`.

Use the existing ledger definitions, types and supported period formats,
including its weekly demonstration format. Do not add a competing date parser.
Duplicate period/cohort pairs fail. Cohort IDs are synthetic group identifiers,
not employee identifiers or cross vendor identity keys.

Every cohort must meet the floor of ten. Counts must be internally consistent.
Do not coerce fractional counts, negative values or impossible active user
counts into valid values.

Do not fill missing outcome periods with zero, repeat observations or impute
improvement. The declared plan and existing coverage rules determine whether a
comparison is sufficient. Expose mismatches and missing observations explicitly.

Keep financial values and exchange sources in the declared plan. The optimizer
must not replace them with estimated spend or label a derived amount as a
customer supplied value.

## Cost context

The implemented cost context schema is `optimizer_cost_context.v1`.
It has `data_classification`, `billing_basis`, `coverage`, `rows` and
`limitations` fields in addition to its version.

| Field group | Required behavior |
| --- | --- |
| Classification | Synthetic only in this profile. |
| Billing basis | Versioned source and currency/unit definition. No universal model pricing assumptions. |
| Coverage | `complete`, `partial` or `unknown`, with bounded enumerated reasons. |
| Rows | Aggregate period/cohort accounting only. No session, turn, person or prompt keys. |
| Monetary values | Fixed scale integer amounts or null, with explicit unit and measured/estimated status. |
| Unknown scope | Null values and explicit missing fields. Do not replace with zero. |
| Limitations | Enumerated codes rendered through approved product text. No arbitrary claims. |

Do not subtract two incomplete totals and present the result as savings.
Synthetic comparisons must be labelled synthetic. No production savings claim
is permitted from this fixture.

The ledger can validate and display this sidecar separately. It does not add it
to the existing authoritative evidence pack, calculate benefits from it or
change a confidence grade. A future inclusion needs a new reviewed contract.

The first profile uses the following exact nested fields. Reject extra fields.

| Object | Fields and constraints |
| --- | --- |
| `billing_basis` | `id`, `version`, `currency`, `units_per_currency`, `price_kind`. The ID/version bind the approved synthetic pricebook. Currency is `USD`, units per currency are `1000000`, and price kind is `synthetic`. |
| `coverage` | `status` and unique `reason_codes`. Reasons are `missing_usage`, `missing_price` or `scope_incomplete`. Complete coverage has no missing reasons. |
| Each row | `period`, `cohort_id`, `cost_units`, `cost_status`. Exactly one row per accepted usage period/cohort key. |
| `cost_units` | Null, or an integer from zero through `9223372036854775807`, in the declared fixed unit. |
| `cost_status` | `unknown` for null, otherwise `synthetic_estimate`. No billed or measured status is permitted in this demo profile. |
| `limitations` | The required unique codes `synthetic_not_observed`, `not_billing_invoice`, `not_causal_evidence` and `not_ledger_finance_input`. |

Complete coverage requires every row to have a known amount for the declared
fixture scope. Partial coverage requires both a known included subtotal and
an explicit missing reason. Unknown coverage has no known amounts and at
least one reason. A known subtotal must not be labelled a complete total.

An amount is present only when every required usage and pricing component of
that row is known. Otherwise the row amount is null. A known subtotal includes
only fully known rows, never an unlabeled partial estimate for an unknown row.

Sort rows using the existing period semantics and then cohort ID.
Canonical JSON is reproducible. The protocol and installed fixture catalog
validate these fields, bounds and exact artifact bytes.

## Producer algorithm

1. Load an explicit approved synthetic scenario. Never open real usage stores.
2. Validate the population facts, normalized usage and accounting basis.
3. Produce normalized usage and cost context from those inputs.
4. Accept the independent outcome fixture and declared plan without manufacturing
   either from the optimizer's cost result.
5. Validate every artifact of the producer profile against the handoff and existing ledger contracts.
6. Write into a new staging directory, compute exact hashes and validate the
   complete manifest.
7. Publish the complete directory only after all checks succeed.

Do not overwrite an arbitrary existing destination. Remove only known temporary
artifacts owned by the current operation. A refused export must leave no usable
partial bundle or old success indication.

## Consumer algorithm

1. Validate version, the registered producer, entry names, sizes, nesting
   bounds, duplicate keys, classification and approved fixture provenance
   before invoking the ledger.
2. Read bounded immutable byte snapshots of every artifact. Validate hashes and
   row counts against those exact snapshots.
3. Validate cost context separately when the producer profile includes it.
   Do not treat it as authoritative ledger text. Report its absence plainly
   for a profile without one. Do not create an empty or zero cost context.
4. Invoke the same ledger input/privacy/plan and evidence pipeline used by its
   normal command. The bytes analysed must be the bytes whose hashes passed.
5. Preserve the current input manifest roles and pack schema. Do not insert
   outer bundle metadata or cost context into the evidence object.
6. Display the cost context separately from the resulting evidence pack and its
   limitations. Require explicit human action for attestation.

The importer must not verify a file and then reopen a potentially changed file
for analysis without a protected snapshot. Reuse snapshot parsing helpers or
an explicitly controlled local snapshot boundary.

## Failure contract

| Error family | Visible result |
| --- | --- |
| Unsupported version or role | Refuse with the expected contract and role. |
| Unregistered producer, or a producer presenting another producer's fixture | Refuse import and export. Registration is the installed catalog's decision, not the manifest's. |
| Unapproved fixture or classification | Refuse export/import. A label is not permission. |
| Hash, size or row mismatch | Refuse before evidence generation. |
| Privacy violation | Preserve the ledger privacy refusal. No model request or pack. |
| Missing or insufficient observations | Preserve explicit coverage limitations and the ledger comparison ceiling. |
| Invalid cost context | Refuse the combined handoff rather than silently discard the cost channel. |
| Invalid model selection | Use governed deterministic narration with a visible status. |
| Changed evidence during review | Refuse attestation or verification. |

Retain explicit error categories. Do not hide a failed combined run behind two
independent successful screenshots.

## Acceptance matrix

| ID | Required demonstration |
| --- | --- |
| BRIDGE-01 | Export from an installed optimizer and consume with an independently installed ledger. |
| BRIDGE-02 | Compare the ledger result against the normal input path for identical bytes. |
| BRIDGE-03 | Preserve cohort privacy, bounded confidence and schema 2.0. |
| BRIDGE-04 | Reject a nine person cohort, missing outcome artifact and unknown schema version. |
| BRIDGE-05 | Reject modified artifact bytes, manifest roles and an unapproved fixture even after outer rehashing. |
| BRIDGE-06 | Detect a source change between verification and processing. |
| BRIDGE-07 | Keep financial planning values independent of optimizer cost context. |
| BRIDGE-08 | Show partial or unknown cost scope honestly. No fabricated savings or causal claim. |
| BRIDGE-09 | Reject session identifiers and prompt content in exported context. |
| BRIDGE-10 | Keep the mirrored specification and supported contract versions identical across release artifacts. |
| BRIDGE-11 | Consume a bundle from a second registered producer and obtain the same evidence pack as the normal input path for identical bytes. |
| BRIDGE-12 | Reject an unregistered producer, a producer presenting another producer's fixture, and a bundle whose files differ from its producer's roles. |

This is a joint contract, not a third shared runtime package. Introduce a shared
library only after duplicated implementation demonstrates a real maintenance
need and both packages can still install independently.
