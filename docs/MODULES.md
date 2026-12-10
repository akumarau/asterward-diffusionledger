# Asterward Diffusion Ledger implementation handover

Implementation: 0.5.0. Python namespace: `diffusionledger_core`.

The former single implementation is separated into domain modules.
`diffusionledger.py` remains a compatibility script/import facade.
Public operations and the original evidence contract stay supported.

## Authority and dependency direction

Contracts, bounded JSON, periods and input/privacy validation feed deterministic
analysis. Shared derivations, finance rules, templates and the immutable registry
compose and verify the evidence. Rendering/storage and CLI adapters sit outside
those rules.

Registry execution calls named semantic checks, while integrity also executes
the registry. One explicit deferred import in `verify_pack_integrity` avoids
an import cycle without duplicating an invariant. DL-PKG-07 protects this seam.

`model_adapter.py` and `handoff_protocol.py` are byte identical vendored copies
in both products. Propagate changes and run both suites. No runtime imports
the optimizer or anything in a personal utility/skill directory.

The editable [component](diagrams/package-architecture.excalidraw),
[execution](diagrams/package-execution.excalidraw) and
[handoff](diagrams/aggregate-handoff.excalidraw) diagrams are supplied.

## Modules and interfaces

| Module | Responsibility and interface | Protected boundary |
| --- | --- | --- |
| `contracts` | Existing limits, enums, authority metadata and governed exception classes. | No provider or application dependency. Schema 2.0 constants remain unchanged. |
| `jsonio` | Exact bounded snapshots, duplicate/nonfinite/integer/nesting checks and canonical digests. | The bytes parsed are the bytes hashed. No customer filenames in manifests. |
| `periods` | Canonical ISO week/date and chronological period validation. | No competing period interpretation in generation and verification. |
| `privacy` | Prohibited keys/values, sensitive text and structural privacy scanning. | Prompt content or individual identifiers refuse before calculation. |
| `inputs` | `load_usage_rows`, `load_cycle_time_rows`, `load_quality_rows`, exact aggregate parsers. | Cohorts at least ten, precise columns, counts and row uniqueness. |
| `plan` | `load_plan` and canonical schema 2.0 parsing. | Explicit baselines/thresholds, classification and retention. No implicit legacy migration. |
| `analysis` | `analyse_evidence` plus shared coverage, trend, quality, comparison and confidence derivations. | Descriptive evidence only. Correlation cannot grant high confidence. High needs held quality evidence. A comparison can withhold High and never raises or lowers a grade. |
| `finance` | Customer source amounts and canonical conversions/validation. | Preserve source metadata. No circular or both-derived values. |
| `templates` | Eligible finite wording, customer context projection and coded statements. | Arbitrary text cannot become system authority. |
| `derivations` | Run IDs, manifests, status, observation and analysis recomputation helpers. | Generation and verification share exact derivations. |
| `field_registry` | Code owned field rules and registry validation; `get_field_rule_registry`, path resolution/coverage. | Registry 2.5.0, exact emitted path coverage and immutable metadata. The quality observation root is the one optional path. |
| `field_rules` | `validate_pack_against_registry`, controlled coverage mutations. | Required presence, exact types/bounds/precision and named cross field invariants. |
| `validation` | Shared precise object, number, date and safe identifier predicates. | One definition per primitive invariant. |
| `schema_checks` | Structured field and evidence root checks used by integrity. | Derived/source/context separation and exact eligibility. |
| `evidence` | `build_evidence_pack` and `build_evidence_pack_from_snapshots`. | Shared composition, privacy before analysis, unchanged schema 2.0. |
| `narration` | `build_narrative`; existing command boundary and optional adapter. | IDs only, bounded streams/time, visible deterministic fallback, no raw exports. Process and adapter code load only when a narrator runs. |
| `integrity` | `verify_pack_integrity` recomputes owned relationships and digests. | Rehashing alone cannot authorize changed system fields. Not source authenticity. |
| `verifier` | `diffusionledger-verify`: `verify_pack_file`, `render_report`, original input matching. Built into one file by `tools/build_verifier.py`. | Reads files only. Imports no process, network, model, input parsing or generation code. |
| `review` | `attest_pack` binds a deliberate human decision to the pack. | Not a legal signature or endorsement of customer text. |
| `rendering` | `render_markdown` projects exact authoritative text and contained customer JSON. | No new calculations or claims in presentation. |
| `storage` | `write_evidence_pack` and staged known artifact replacement. | Failed operations clear stale/partial success outputs. No broad directory deletion. |
| `resources` | Allowlisted synthetic installed resource reads. | No source checkout, customer export or personal tools required. |
| `handoff_protocol` | Validate the shared aggregate contract/catalog and immutable snapshots. `producer_registry` reads the approved producers from the catalog. | Roles fixed per registered producer, exact bytes, privacy/count/size bounds and no path aliases. |
| `handoff` | `analyse_handoff` consumes those snapshots and emits a separate cost sidecar when the producer supplies one. `export_adapter_handoff` publishes an adapter's approved synthetic sample. | Cost context does not affect confidence, financial roots or authoritative evidence. |
| `intake` | `convert_usage_export` and `parse_intake_map`: vendor export adapters that write the five column usage aggregate. See [intake adapters](INTAKE_ADAPTERS.md). | Population is declared or counted from licensed rows, never inferred from activity. Per-user and identifiable exports are privacy refusals. Vendor field names stay in this module. |
| `export_inspector` | `inspect_export` and `render_structure_report`: the structure of a real export as names, value kinds, date formats and counts. See [intake adapters](INTAKE_ADAPTERS.md). | No value, date, number from the data or person key reaches the report. Names that read as data are withheld. Not an evidence input. |
| `model_adapter` | Explicit command/HTTPS model transport. | No fixed model, tool authority, redirect of credentials or automatic retry. |
| `demo` | `run_demo` executes valid evidence, privacy refusal and a synthetic review. | This declared demo decision is not an actual reviewer approval. |
| `cli` | `analyse`, `attest`, `verify`, `analyse-handoff`, `convert-usage`, `inspect-export`, `export-handoff`, `demo`. | Visible governed errors and explicit model input consent. |
| `api` | Documented public exports and bounded legacy attribute lookup. | Private monkeypatches belong to owning modules, not the facade. |
| `causal` | Preserved bounded legacy lexical helpers. | Compatibility only. Never claim universal causal detection over arbitrary English. |

## Public API example

```python
from pathlib import Path
from diffusionledger_core import build_evidence_pack, verify_pack_integrity

pack = build_evidence_pack(
    Path("usage.csv"), Path("outcomes.csv"), Path("plan.json"),
)
assert verify_pack_integrity(pack)["overall_valid"]
```

An importer uses `build_evidence_pack_from_snapshots` with validated bytes.
It must never verify a hash and reopen an unprotected source file afterward.

The compatibility facade keeps old public imports and source commands.
Internal tests previously patched shared globals in the large module.
Those patch targets now name the actual evidence/storage/CLI/narration/registry
owner. Every original behavioral assertion is preserved.

## Model contract and prompt record

Models remain optional. `SELECTION_INSTRUCTION` version 1 receives exactly
contract version, eligible sentence IDs, approved renderings and the selection
instruction. No customer context, source rows or reviewer record is sent.

The model returns exactly one `sentence_ids` field with a bounded, nonempty
unique list. The domain parser validates it independently of transport.
Aliases retained by the existing contract do not permit new wording.

A provider error or invalid selection maps to an existing governed narrator
code and a visible `model_rejected_or_unavailable` status. The registry and
golden evidence contract are not extended just to record transport detail.

The legacy explicit Python command still receives its original summary.
The generic command adapter instead receives `model_request.v1`.
Both use the same domain selection guard. Native structured output/tool calling
is not mandatory. Transport conformance is not live provider verification.

## Failures and interpretation

| CLI category | Exit |
| --- | --- |
| Privacy refusal | 2 |
| Input/schema/handoff/model configuration failure | 3 |
| Attestation failure | 4 |
| Integrity verification failure | 5 |

Argument parsing uses its standard exit behavior. A model narration failure
can still produce valid deterministic evidence; that model failure stays visible.
Never treat it as accepted model output.

Every authoritative field remains derivable from the finite registry.
Source authenticity requires original inputs or external signatures.
Customer English remains non authoritative context. Internal consistency does
not detect every coherent rewrite or establish causal business impact.

## Data and demonstration

The synthetic fixture preserves the existing service request trial, weekly
periods, customer supplied synthetic finance values and missing quality guardrail.
`data/quality_comparison` is the same trial with a rework rate input and one
comparison cohort, and grades High.
The display remains capped by available evidence. Cost context is an independent
synthetic estimate, never an observed benefit or ledger finance root.

The demo records an explicitly declared fictional review decision of `revise`,
then verifies it. Real finance/business approvals are not automated.
The nine person cohort refusal remains permanently covered.

## Maintenance and release

Run the full standard library suite before presenting changed behavior:

```powershell
python -B -m unittest discover -s tests -q
```

Keep golden JSON unchanged for structural refactors. A deliberate evidence
contract change requires an independent decision, versioning and new golden
expectations. Keep all original privacy, registry and rehashed mutation cases.

The extraction retained final active bindings where older definitions had been
shadowed. Do not reintroduce older implementations from history by name alone.

Wheel installation outside the checkout, bundled resource availability, actual
standalone and combined demos, and launcher execution are separate release
acceptance criteria. See [installation](INSTALLATION.md),
[architecture](PACKAGE_DESIGN.md) and [aggregate contract](AGGREGATE_HANDOFF.md).
