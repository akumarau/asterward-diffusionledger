# Asterward Diffusion Ledger

![Asterward Diffusion Ledger: evidence before enterprise AI expansion](assets/diffusionledger-cover.png)

**Evidence before enterprise AI expansion.**

Enterprises can see AI activity. Few can show a finance reviewer what that
activity changed. Asterward Diffusion Ledger turns approved aggregate exports into a
reviewable evidence pack. It refuses unsafe data, avoids causal claims and
leaves every decision with a human reviewer.

Background article: [Your AI dashboard shows activity. Your CFO wants evidence.](https://www.linkedin.com/pulse/your-ai-dashboard-shows-activity-cfo-wants-evidence-anupam-kumar-ia0xe/)

> **Status:** reference implementation, release 0.1.0. Tested thoroughly and
> validated on calibrated synthetic enterprise data. Production pilots with
> design partners are the next stage. See [validation status](#validation-status).
> Demonstrations on request: contact@asterward.com.au

Asterward Diffusion Ledger ships an independently installable Python library and
command line package, with a guided offline Windows demonstration.
No LLM or AI assistant installation is required for deterministic evidence.
See [installation](docs/INSTALLATION.md) and [module handover](docs/MODULES.md).

## Problem

Enterprises can observe AI activity without proving operational value.

Decision makers still need transparent, reviewable, privacy preserving evidence.

This release compares aggregate usage with aggregate cycle time outcomes.

It reports descriptive association through a closed, versioned template registry.
Customer-provided English is retained only as unverified context and is never a
system conclusion.

## Standalone package design

The modular reference implementation is documented in the
[package design](docs/PACKAGE_DESIGN.md), including editable component and
execution diagrams. The [aggregate handoff](docs/AGGREGATE_HANDOFF.md) defines
the synthetic aggregate handoff with Asterward Relay.

The original commands and public API remain available through a compatibility
facade. Evidence schema 2.0, privacy, finite authority and human review rules
remain unchanged. Wheels, source archives and guided demo ZIPs are built in
`dist`.

## Approach

| Stage | Agent action | Produced evidence |
|---|---|---|
| Validate | Check exact schemas, cohort sizes, retention, and prohibited fields. | A privacy decision with explicit failure reasons. |
| Compare | Calculate baseline and review usage and cycle time indicators. | Transparent descriptive changes using declared measurement periods. |
| Associate | Compare aggregate usage rates with median cycle time. | A correlation and directional consistency result. |
| Grade | Apply customer supplied coverage and sufficiency thresholds. | Moderate, Low, or Insufficient prototype confidence. |
| Contract | Separate validated codes and metrics from customer-provided context. | A closed-world evidence contract with explicit authority metadata. |
| Render | Produce matching Markdown and JSON evidence packs. | Reviewable evidence with provenance hashes and limitations. |
| Attest | Bind reviewer decisions against the evidence pack digest. | A digest bound integrity record. |
| Verify | Validate the complete evidence schema and semantic invariants, then recalculate evidence and attestation digests independently. | A clear integrity pass or failure. |

Deterministic calculations remain authoritative throughout every processing stage.

## Validation status

| Area | Status | Evidence |
|---|---|---|
| Deterministic pipeline, privacy floor, evidence contract and integrity verification | Tested thoroughly | 115 automated tests, all passing. See [test results](#test-results). |
| Behaviour under realistic noise, missing data and null effects | Validated on calibrated synthetic enterprise data | Five seeded scenarios and 2,500 robustness runs. See below. |
| Aggregate handoff from Asterward Relay | Validated on approved synthetic fixtures | [Aggregate handoff](docs/AGGREGATE_HANDOFF.md). |
| Production data | Next stage | Production pilots with design partners. |
| Pricing and packaging | Next stage | Set with design partners. |

Every number in this README comes from synthetic data and traces to a file in
this repository. Nothing here is a measured result from an organisation.

## Synthetic enterprise validation

`tools/synthetic_enterprise.py` builds five scenarios from one fixed seed. Each
scenario has six cohorts of 14 to 38 people, eight baseline weeks and eight
review weeks. The real command line pipeline analyses every scenario.

### Scenario results

Source: `data/scenarios/results.json`.

| Scenario | What the data contains | Result | Cycle time change | Directional consistency |
|---|---|---|---|---|
| `value_shown` | Usage rises. Cycle time falls after a flat baseline. | Moderate | -9.11% | 0.9583 |
| `no_effect` | Usage rises. Cycle time does not move. | Low | +0.65% | 0.4583 |
| `pre_existing_trend` | Cycle time was already falling and keeps the same pace. | Low. Baseline trend not exceeded. | -11.05% | 1.0 |
| `sparse_evidence` | 42% of review observations are missing and volumes are thin. | Insufficient. Comparative metrics suppressed. | Not reported | Not reported |
| `undersized_cohort` | One cohort holds nine people. | Refused with exit code 2. No evidence pack written. | Not reported | Not reported |

Every evidence pack produced above passes `verify`.

### Robustness across 500 seeds

One seed can flatter a method. Each scenario was therefore repeated over 500
independent seeds. Source: `data/scenarios/robustness.json`.

| Scenario | Expected outcome | Runs matching | Other outcomes |
|---|---|---|---|
| `value_shown` | Moderate | 486 of 500 (97.2%) | Low in 14 |
| `no_effect` | Low | 500 of 500 | None |
| `pre_existing_trend` | Low | 489 of 500 (97.8%) | Moderate in 11 |
| `sparse_evidence` | Insufficient | 500 of 500 | None |
| `undersized_cohort` | Refused | 500 of 500 | None |

### Findings

1. The privacy floor and the sufficiency gate held in every run. No undersized
   cohort produced an evidence pack. No sparse dataset produced a comparison.
2. A null effect was never graded above Low.
3. A built in 13% effect at full adoption was graded Moderate in 97.2% of runs.
   Weekly noise pushed the other 2.8% to Low.
4. A continuing prior trend with no added effect was graded Low in 97.8% of
   runs. It reached Moderate in 2.2%, within the 2.5% rate the tolerance is
   designed for.
5. **Known limitation.** Directional consistency compares each review
   observation with one pooled baseline median. Cohorts with very different
   starting levels can distort it. The scenarios keep cohort levels within 44
   to 49 hours.

### Baseline trend projection

When cycle time was already improving before the review window, the pipeline
carries the baseline trend forward and asks whether review results fall below
it by more than baseline noise can explain.

| Field in `analysis.association` | Meaning |
|---|---|
| `projected_review_cycle_time_hours` | Baseline trend projected onto the observed review periods, averaged. |
| `review_deviation_from_projection_hours` | Observed review average minus the projection. Negative is favourable. |
| `projection_tolerance_hours` | One sided 97.5% Student t quantile times the standard error of the projection. |
| `review_beyond_baseline_trend` | True only when the deviation is below the negative tolerance. |

A prior favourable trend that review results do not exceed caps the grade at
Low with reason code `confidence.baseline_trend_not_exceeded`. The test needs
at least three baseline periods. With fewer, a prior trend cannot be exceeded.
The result stays descriptive and makes no causal claim.

### Calibration

Published studies set the plausible range of two parameters only. No study
data is reproduced. Source: `data/scenarios/manifest.json`.

| Parameter | Value | Basis |
|---|---|---|
| Favourable effect | 13% lower median cycle time at full review adoption | Brynjolfsson, Li and Raymond (2025), Quarterly Journal of Economics 140(2), report 15% more issues resolved per hour. Converted as 1 - 1/1.15. Cui et al., Management Science, report 26% more completed tasks. The lower figure is used. |
| Null effect | 0% expected change | METR (2025) measured experienced developers 19% slower with AI tools. Zero sits inside the published range. |
| Adoption curve | About 25% active at baseline, rising from 55% to 70% in review | Design assumption. No external source. |
| Weekly noise | 3% standard deviation on cohort median cycle time | Design assumption. No external source. |
| Cohort sizes and volumes | 14 to 38 people, about 1.3 completed items per person per week | Design assumption. No external source. |

The cited studies measured task productivity in other settings. They do not
measure cycle time in these scenarios.

### What this validation establishes

* The pipeline applies its privacy, sufficiency and grading rules as designed
  under noise and missing data.
* The pipeline reports a null effect as Low and thin evidence as Insufficient.
* Results reproduce exactly from the seed.

### What it does not establish

* Any effect of AI usage in a real organisation.
* That real exports will meet the cohort floor and coverage thresholds.
* That the design assumptions match a given workplace.

### Reproduce

```powershell
python .\tools\synthetic_enterprise.py generate
python .\tools\synthetic_enterprise.py run
python .\tools\synthetic_enterprise.py sweep
python -m unittest tests.test_synthetic_scenarios -v
```

### Test results

Run on 10 December 2026 with Python 3.13 on Linux:
`python -m unittest discover -s tests`.

| Result | Count |
|---|---|
| Tests run | 115 |
| Passed | 115 |
| Failed | 0 |

## Repository contents

| Path | Purpose |
|---|---|
| `diffusionledger.py` | Compatibility script/import facade. |
| `diffusionledger_core` | Reusable deterministic modules, optional adapters and installed resources. |
| `data` | Contains synthetic aggregate usage and cycle time inputs. |
| `data/scenarios` | Seeded synthetic enterprise scenarios, results and robustness counts. |
| `golden` | Contains the expected evidence pack output. |
| `assets` | Contains the generated project cover image. |
| `tests` | Contains golden, privacy, retention, and claim tests. |
| `tools` | Contains the bounded narrator example, the synthetic enterprise generator and the self-contained release builder. |
| `AGENTS.md` | Defines data, evidence, model, and browser governance. |

## Assumptions

* Cycle time uses median hours, where lower values remain favourable.
* Customers define periods, thresholds, intervention dates, confounder status
  codes, and optional context.
* Ratio thresholds use at most four decimal places, matching the canonical
  four-decimal evidence ratios used for exact semantic verification.
* Confounder severity is one of `minor`, `moderate`, or `major`.
* Customers supply financial amounts and any exchange-rate inputs; conversions performed by the agent are labelled as derived.
* Synthetic values demonstrate processing, not verified financial benefits.
* Optional models select eligible template IDs only and never supply wording.
* Reviewer records remain review evidence, not legal digital signatures.
* Production data access, pricing and packaging are the next stage. See
  [validation status](#validation-status).
* No supplied quality measure caps confidence at moderate.
* High confidence requires validated quality and comparison evidence.

## Setup

Python 3.11 or newer is recommended for local execution.

No external packages, services, browsers, or secrets are required.

Run all tests before starting the local demonstration.

```powershell
python --version
python -m unittest discover -s tests -v
```

## Five minute demonstration

Run these commands from the repository root using PowerShell.

| Minute | Action | Command | Demonstration point |
|---|---|---|---|
| 0 to 1 | Show aggregate files and declared measurement thresholds first. | `Get-Content .\data\usage_aggregates.csv; Get-Content .\data\cycle_time_aggregates.csv; Get-Content .\data\baseline_plan.json` | No person records or prompt content enter processing. |
| 1 to 2 | Run the bounded evidence agent locally using Python. | `python .\diffusionledger.py analyse --usage .\data\usage_aggregates.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json --output .\output` | Privacy gates execute before calculations and narrative rendering. |
| 2 to 3 | Open the generated finance review evidence pack immediately. | `Get-Content .\output\evidence_pack.md` | Usage rose while cycle time fell, without causal claims. |
| 3 to 4 | Run the visible privacy refusal against undersized cohorts. | `Remove-Item .\output\refused -Recurse -Force -ErrorAction SilentlyContinue; python .\diffusionledger.py analyse --usage .\data\refusal\usage_undersized.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json --output .\output\refused; $LASTEXITCODE; Test-Path .\output\refused` | A cohort containing nine people stops the entire run. |
| 4 to 5 | Record and verify one finance reviewer decision. | `python .\diffusionledger.py attest --pack .\output\evidence_pack.json --reviewer-role finance_reviewer --reviewer-reference FIN_REVIEWER_01 --decision revise --review-date 2026-09-01 --reason-code quality_evidence_required --output .\output\evidence_pack.attested.json; python .\diffusionledger.py verify --pack .\output\evidence_pack.attested.json` | Human reviewers retain authority over every reported value. |

## Optional model narration

Model narration remains optional. A model receives eligible sentence IDs and
their deterministic renderings, and may return only a list of those IDs.

Pass one approved local command through the explicit option.

```powershell
python .\diffusionledger.py analyse --usage .\data\usage_aggregates.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json --output .\output --narrative-command "python .\tools\mock_narrator.py"
```

The command must invoke a local Python script through the active Python
interpreter. The script reads bounded summary JSON and selects approved sentence
identifiers.

The agent renders only deterministic, preapproved narrative sentences.
The response must be exactly `{"sentence_ids":[...]}` with a non-empty,
bounded, duplicate-free list of eligible string IDs. Malformed, extra,
non-string, oversized, or unapproved values produce the deterministic fallback
and a stable governed error code; response content is never retained.

Omit the option whenever deterministic narration is preferred.

Narrator processes run without a shell, with a minimal environment, bounded
standard input/output/error, a 45-second timeout, and a temporary working
directory. This is boundary hardening, not a sandbox: a narrator script is
trusted local code and retains the invoking user's filesystem and network
permissions. Review narrator code before enabling it.

## Privacy floor

* Every cohort must contain at least ten people.
* Prompt content and person identifiers cause immediate refusal.
* Person level cross vendor joins remain unsupported entirely.
* Individual scoring never appears within inputs or outputs.
* Raw staging retention cannot exceed ninety days ever.
* The demonstration retains no raw staging copies locally.
* Cohort minimums never eliminate repeated period differencing risks.

## Evidence contract and interpretation

Plan and evidence-pack schema version `2.0` is a clean contract boundary.
Version `1.0` plans are rejected with a governed migration error; they are not
silently reinterpreted. Migration requires explicitly changing the version and
reviewing every customer text field under the version `2.0` source model.

Authoritative conclusions, confidence explanations, recommended actions,
limitations, trend interpretations, and narrative sentences are rendered
exactly from the finite `2.0` template registry. Each authoritative record binds
its template ID, exact rendered text, registry version, and
`system_template` source. Verification recomputes eligibility and exact text,
not merely hashes.

All customer labels, descriptions, questions, role names, financial bases, and
exchange-rate source descriptions are stored only under `customer_context`.
Every record is marked `customer_provided`, `unverified`, and non-authoritative.
This context is privacy scanned, but it cannot affect calculations, grades,
template eligibility, claim selection, or authoritative wording. Customer
financial numbers retain source metadata; any currency conversion is explicitly
system-derived.
Markdown renders each context value as an ASCII JSON string literal inside
inline code, escaping line separators and Markdown or HTML controls so it cannot
create or imitate an authoritative section.

Reviewer attestation binds the complete structured pack digest. It does not
endorse customer assertions and is not a legal signature.

The contract does **not** attempt universal semantic or causal detection over
arbitrary English. Customer English may discuss causality because it is outside
the system-authored claim channel. Acceptance terminates when every
authoritative string is an exact eligible registry rendering and verification
rejects arbitrary text, relabelled context, ineligible templates, or changed
structured values even after attacker-controlled rehashing. Universal NLP
paraphrase detection is explicitly outside review scope.
The authority metadata states this scope exactly as
`authority_contract.universal_arbitrary_english_detection=false`.

### Finite field invariant matrix

Contract `2.0` carries only the version and SHA-256 digest of immutable
field-rule registry `2.2.0`. The registry contains 222 path rules, including
array element patterns and reviewer attestations. Its executable validator
enforces required, optional, and explicit conditional presence; exact values;
JSON types; cardinality and uniqueness; enums; inclusive or exclusive numeric
bounds; canonical precision; and named local shapes. Registry construction
first rejects malformed, unsupported, or type-incompatible rule metadata,
preventing declared executable dimensions from being silently ignored. Pack
validation then executes the ten named cross-field invariant families used by
generation and verification.

| Authority class | Source of truth | Verification |
|---|---|---|
| `source_root` | Original input bytes and parsed row roots | Shape/bounds and internal relationships; authenticity needs the originals or signatures. |
| `customer_context` | Validated customer plan | Exact projection and containment; customer assertions remain unverified. |
| `system_derived` | Named canonical derivations | Recomputed or relationship-validated from declared roots. |
| `system_template` | Closed code registry | Exact eligible identifier, source label, version, and rendering. |
| `digest/integrity` | Canonical JSON or exact input bytes | Detects accidental/partial tampering, not a coherent attacker regeneration. |
| `reviewer_record` | External reviewer decision | Digest-bound record, not a legal signature or assertion endorsement. |

Manifest row counts are retained because they provide review value and are
exactly bound to the canonical usage and cycle-time observation roots and
reported observation counts. Those approved aggregate roots let verification
call the same canonical analysis derivation used by generation.
`smallest_observed_cohort` was removed as redundant: the canonical observation
roots retain every aggregate cohort size, so a reviewer can derive the minimum
directly. The privacy floor is enforced before calculation from those original
aggregate inputs and revalidated when the roots are verified.

Finite acceptance means every emitted path resolves to exactly one rule, no
unknown path passes, every named rule is exercised, and mutations of
system-owned fields fail even after rehashing. A coherent rewrite of customer
or source roots can remain internally consistent; external authenticity is out
of scope unless original inputs or signatures are supplied.

At least one currency amount must be customer-supplied. The other may also be
supplied (and checked against a supplied exchange rate), or may be the single
canonical conversion derived from that supplied amount and rate. Verification
rejects both-derived, circular, mislabeled, missing-root, inconsistent, and
non-canonically rounded finance records.

Missing quality evidence prevents high confidence grading here.

Exploratory correlation never affects the displayed confidence grade.

The agent reports preexisting trends before recommending continued trials.

When comparative metrics are suppressed, completed-item totals remain recorded
solely as authoritative sufficiency evidence so integrity verification can
recompute threshold status without substituting observation counts.

Generated outputs remain excluded from version control by default.

Golden files provide stable expected results for testing.

Aggregate CSV inputs are capped at 64 MiB each, plans at 2 MiB, and evidence
packs read for verification or attestation at 32 MiB. JSON and Markdown are
fully staged before atomic file replacement; failed runs remove stale or partial
success artifacts. JSON nesting is capped at 128 levels and integer literals at
256 digits across plans, evidence packs, and optional narrator responses.
Input provenance records only system-defined roles, exact-byte SHA-256 digests,
byte sizes, and row counts. Customer-controlled filenames are neither retained
nor authoritative, and verification rejects changed roles or manifest shapes.

## Validation commands

Run the complete standard library test suite locally.

```powershell
python -m unittest discover -s tests -v
```

Run the deterministic evidence generation command locally using Python.

```powershell
python .\diffusionledger.py analyse --usage .\data\usage_aggregates.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json --output .\output
```

## Licence

Copyright (c) 2026 Anupam Kumar, trading as Asterward. All rights reserved.
You may read and evaluate this repository. Any other use needs written
permission. See [LICENSE](LICENSE).
