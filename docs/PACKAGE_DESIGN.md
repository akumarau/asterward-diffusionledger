# Standalone Asterward Diffusion Ledger package design

Design version: 1.0.0. Date: 2026-10-08.

Status: implemented reference release 0.4.0. See [module handover](MODULES.md) for the
actual extracted boundaries and [installation](INSTALLATION.md) for artifacts.
Evidence contract and model authority are unchanged.

## Product outcome

A developer can install a reusable evidence library and command line tool.
A presenter can run a guided synthetic trial without a model or credentials.
A business or finance reviewer can inspect the result, its limits, and a
digest bound review record.

Asterward Diffusion Ledger answers whether declared aggregate evidence supports a bounded
review decision. It does not prove that AI caused an outcome, estimate personal
productivity, authenticate original source data or produce legal signatures.

## Approved direction

The product remains independent of the optimizer and of every model provider.
It receives an optional aggregate handoff through an explicit input boundary.
The initial distribution is a Python package with a guided Windows launcher.
Publication is private and still requires the separate content and Git gates.

## Architecture diagrams

![Proposed Asterward Diffusion Ledger components and authority boundaries](diagrams/package-architecture.svg)

[Editable component diagram](diagrams/package-architecture.excalidraw)

![Proposed Asterward Diffusion Ledger execution and refusal paths](diagrams/package-execution.svg)

[Editable execution diagram](diagrams/package-execution.excalidraw)

The diagrams describe the implemented modular prototype. The original script
is now a compatibility facade over the package.

## Behavior that must survive extraction

The original implementation had 8,262 lines and overlapping definitions.
Extraction preserved the final active bindings, shared derivations and registry
initializers. Do not restore an earlier shadowed definition from history by name.

Preserve plan and pack schema `2.0`, template registry `2.1` and field registry
`2.4.0`. Do not bump an evidence version merely because files move.

Generation and verification must share canonical derivation helpers. Replacing
exact checks with a digest check or free text model review is not a refactor.
All privacy, retention, template, finance source and field invariant rules in
[agent governance](../AGENTS.md) remain mandatory.

The [current synthetic plan](../data/baseline_plan.json) uses weekly periods
and explicitly synthetic financial planning values. These are scenario inputs,
not measured benefits or optimizer expenditure.

## Module contracts

Distribution name: `diffusionledger`.
Internal namespace: `diffusionledger_core`.
The distinct namespace avoids a collision with the existing
`diffusionledger.py` compatibility entry point.

| Module | Responsibility and public boundary | Authority and dependencies |
| --- | --- | --- |
| `contracts` | Versioned evidence types, status codes and canonical encodings. | No provider, renderer or CLI dependency. |
| `errors` | Existing governed exception categories and safe messages. | Preserve command exit behavior and refusal distinctions. |
| `inputs` | Exact byte snapshots, size bounds, CSV/JSON decoding and provenance roles. | No caller filenames enter the evidence manifest. |
| `privacy` | Cohort floor, prohibited fields, retention and accepted aggregate shapes. | Must pass before calculations or model invocation. |
| `plan` | Validate declared periods, thresholds, status codes, finance sources and context. | Reject legacy plans explicitly. Do not infer missing baselines. |
| `analysis` | Shared period, coverage, trend and association calculations. | Deterministic functions over validated roots. |
| `confidence` | Eligibility and bounded confidence from declared evidence thresholds. | Correlation alone never upgrades the displayed grade. |
| `templates` | Finite authoritative wording and exact eligible identifiers. | Code owned registry. Customer text cannot extend it. |
| `field_rules` | Immutable field registry, path coverage and cross field invariants. | Generation and verification call the same definitions. |
| `narration` | Optional selection of eligible sentence IDs. | No numeric, policy, grade or free text authority. |
| `evidence` | Compose the pack using canonical helpers and verify its emitted shape. | Orchestrates domain functions, not transport or presentation. |
| `integrity` | Recompute pack relationships, eligible text and integrity digests. | Must not trust a self consistent hash as sufficient validation. |
| `review` | Bind an explicit human decision to the complete evidence digest. | Models cannot supply reviewer approval. |
| `rendering` | Matching JSON and Markdown with contained customer context. | No new claims, calculations or interpretation. |
| `storage` | Stage both outputs and replace known output files safely. | No partial or stale success artifacts after refusal. |
| `handoff` | Validate the aggregate bundle and provide explicit existing input roles. | Does not weaken plan, privacy or evidence validation. |
| `cli` | Command parsing and application calls. | Thin adapter preserving current commands and error categories. |
| `demo` | Select bundled synthetic scenarios and call the public API. | Same core as the command line tool, not a prerecorded result. |

The core dependency direction is inputs and rules, then analysis and evidence,
then rendering and application adapters. Never import the CLI from a domain
module. Avoid a shared utility module that accumulates unrelated responsibilities.

## Public API and compatibility

Keep the existing public operations: `build_evidence_pack`,
`verify_pack_integrity`, `attest_pack`, `render_markdown` and `main`.
Use explicit reexports for the documented compatibility surface.

The existing script command form must continue to work from a source checkout.
The installed console entry is `diffusionledger`.
A flat internal package beside the compatibility script permits both paths
without modifying the user's import path.

Existing tests import and patch the monolithic module. A reexport alone does
not preserve a patched function's original global namespace. Inventory those
seams and update internal tests to patch the owning module or an explicit
injected adapter. Preserve every behavioral assertion. Never use reduced test
coverage as evidence of a successful extraction.

Private helpers are not automatically a new public SDK. Document the intended
public surface and keep internal compatibility changes explicit.

## Model independence

Successful analysis never requires a model. A configured narrator receives
only eligible sentence identifiers and their approved renderings.

The accepted response remains exactly one `sentence_ids` field containing a
bounded, nonempty list of unique eligible strings. Extra fields, arbitrary
text, invalid identifiers and malformed values are rejected.

Retain deterministic fallback with `model_rejected_or_unavailable` and the
governed error code. Surface this status in the command output and demo.
Do not present fallback text as a successful model response.

The existing trusted Python command boundary remains explicit. Preserve its
bounded streams, minimal environment, temporary working directory and timeout.
It is not a sandbox. It retains the user's permissions. A future direct provider
adapter must preserve the same summary and selection contracts.

| Compatibility level | What may be claimed |
| --- | --- |
| Deterministic mode | Works without a model after clean installation and outcome checks. |
| Protocol conformance | A fake or reference adapter obeys the input/output contract. |
| Named provider support | The actual provider adapter has current API and live run evidence. |
| Other models | Potentially adaptable. No compatibility or equal quality claim yet. |

Never forward source CSVs, customer context, finance reviewer details or
unapproved data to a provider merely because the adapter is configured.

## Required invariants

| ID | Invariant and acceptance evidence |
| --- | --- |
| DL-PKG-01 | Every cohort has at least ten people. Invalid privacy input stops before calculations and narration. |
| DL-PKG-02 | Reject prompt content and person identifiers. No person level joins, individual rankings or performance scores. |
| DL-PKG-03 | Retention never exceeds ninety days. Demo fixtures retain no raw staging copies. |
| DL-PKG-04 | Every authoritative string is an exact eligible registry rendering. |
| DL-PKG-05 | Customer English stays non authoritative and cannot influence calculations, grades or template eligibility. |
| DL-PKG-06 | Every emitted field resolves to exactly one immutable field rule. Unknown paths fail. |
| DL-PKG-07 | Generation and verification share canonical derivations from retained aggregate roots. |
| DL-PKG-08 | Changed system values, template text or authority labels fail even after rehashing. |
| DL-PKG-09 | Finance values retain declared source metadata. Derived currency values cannot become customer supplied roots. |
| DL-PKG-10 | Human review remains explicit. Attestation is integrity evidence, not a legal signature or source authenticity proof. |
| DL-PKG-11 | Model absence or invalid selection cannot alter numeric results, confidence or reviewer decisions. |
| DL-PKG-12 | Failure leaves no partial or stale success pack. Cleanup targets only known artifact names. |
| DL-PKG-13 | Clean installation outside the checkout includes every needed resource. |
| DL-PKG-14 | The bridge preserves the existing evidence schema and all preceding invariants. |

Universal causal detection in arbitrary English is not an acceptance criterion.
The explicit authority contract must retain that limit. A coherent rewrite
of customer/source roots may pass internal consistency checks; detecting it
requires original inputs or external signatures.

## Aggregate integration

See [the aggregate handoff contract](AGGREGATE_HANDOFF.md).
The optimizer can supply a normalized synthetic usage artifact. Independent
outcome aggregates and a declared plan remain required.

Cost summaries are a separate, clearly labelled context artifact in the first
bridge. They do not silently extend the evidence pack or change a confidence
grade. Never overwrite financial planning values with optimizer cost estimates.

The combined presenter can show cost context beside the verified outcome pack.
That is a real data handoff, not an ROI calculation or causal proof.

## Packaging and installation

Use a standard build manifest, wheel and source distribution.
Keep the deterministic runtime in the standard library. Target Python 3.11
or newer and verify Windows first. Do not claim other platform support before
their checks pass.

Place synthetic fixtures and immutable resources inside the installed package.
Resource reads must work from a clean directory with no repository checkout.
The reusable library must not import another skill or personal utility folder.

The guided Windows launcher checks prerequisites, creates an isolated
environment and installs the reviewed wheel set. Do not change execution
policy, download dependencies silently or overwrite an existing environment.
Keep a documented command line path when launcher execution is restricted.

The current `analyse`, `attest` and `verify` commands remain.
The added `demo` and `analyse-handoff` commands run the real package core and
use bundled synthetic resources. Cost context remains a separate artifact.

Preserve current exit categories and visible governed errors. Do not catch an
unexpected failure and return an empty or success shaped evidence pack.

## Extraction sequence

1. Record current golden outputs, final symbol bindings and the complete passing
   baseline. Preserve the original tests and identify their patch seams.
2. Add packaging around the current behavior before broad source movement.
3. Extract contracts, exceptions, immutable registries and canonical helpers.
4. Extract input/privacy and deterministic analysis in bounded changes.
5. Extract narration, rendering, integrity and review without changing policy.
6. Add thin installed entry points, bundled fixtures and the synthetic handoff.
7. Recheck legacy commands and public imports from a clean installation.

Keep a compatibility facade while consumers migrate. Do not retain duplicate
implementations of the same invariant in both the facade and core.
Do not update the golden pack unless an independently approved contract change
requires it.

## Documentation and completion

Each module needs a purpose, typed public interface, dependencies, invariants,
failure behavior and a small example. Public APIs need useful docstrings.
Comments should reference a non obvious requirement such as `DL-PKG-08`.

Run the full standard library suite before presenting changed behavior.
Keep privacy refusal, integrity mutation, field matrix and golden cases.
Add installed wheel/resource checks and adapter conformance cases.

The executable demo must show a valid pack, an undersized cohort refusal, an
explicit review decision and verification. It must not substitute static UI
text for those operations.
