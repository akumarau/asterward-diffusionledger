# Asterward Diffusion Ledger

![Asterward Diffusion Ledger: evidence before enterprise AI expansion](assets/diffusionledger-cover.png)

**Evidence a finance reviewer can attest and an auditor can verify alone.**

Enterprises can see AI activity. Few can show a finance reviewer what that
activity changed. Asterward Diffusion Ledger turns approved aggregate exports
into an evidence pack about AI usage and one operational outcome. A finance
reviewer records a decision against that exact pack. Anyone who holds the pack
can then verify it independently, with one file and no access to the team
that produced it.

Background article: [Your AI dashboard shows activity. Your CFO wants evidence.](https://www.linkedin.com/pulse/your-ai-dashboard-shows-activity-cfo-wants-evidence-anupam-kumar-ia0xe/)
New articles arrive monthly in [The Evidence Ledger](https://www.linkedin.com/newsletters/7536721100077158400/), my LinkedIn newsletter.

> **Status:** reference implementation, release 0.5.0. Tested thoroughly and
> validated on calibrated synthetic enterprise data. Production pilots with
> design partners are the next stage. See [validation status](#validation-status).
> Demonstrations on request: contact@asterward.com.au

## Attest and verify

| Step | Who | What happens | What it produces |
|---|---|---|---|
| 1. Build | Analyst | `diffusionledger analyse` reads aggregate usage, aggregate outcomes and a review plan. Privacy gates run before any calculation. | `evidence_pack.json` and a matching Markdown pack. |
| 2. Attest | Finance reviewer | `diffusionledger attest` records a role, a decision, a date and a reason code. | A reviewer record bound to the pack digest. |
| 3. Verify | Auditor or any third party | `diffusionledger-verify` recomputes the analysis, the grade, the wording and the digests from the aggregate observations inside the pack. | PASS or FAIL for each check, and the reviewer records found. |

### Finance attestation

A reviewer record holds `reviewer_role`, a pseudonymous `reviewer_reference`,
`decision`, `review_date`, `reason_code` and the evidence digest it was made
against. Roles are `finance_reviewer`, `business_owner` and
`privacy_reviewer`. Decisions are `accept`, `revise` and `reject`.

* Attestation is refused unless the pack verifies first.
* Any change to the pack after attestation fails verification.
* The reviewer keeps the decision. No model and no calculation can change it.
* A reviewer record is a digest bound integrity record. It is not a legal
  signature and does not endorse customer supplied text.

### Independent verification

The verifier ships as one file, `diffusionledger-verify-0.5.0.pyz`. It needs
Python 3.11 or newer and nothing else. It reads files only. It never calls a
model, starts a process or opens a network connection, and a test enforces
that.

```powershell
python -I .\diffusionledger-verify-0.5.0.pyz .\evidence_pack.attested.json
```

The report starts with the verifier version, its registry and the pack file
SHA-256, then lists each check:

```text
Pack schema: PASS
Evidence digest: PASS
Attestation digest: PASS
Run identifier: PASS
Field rule registry: PASS
Original input usage_aggregates: not supplied
Original input cycle_time_aggregates: not supplied
Original input baseline_plan: not supplied
Reviewer records: 1
  finance_reviewer revise on 2026-09-01 (quality_evidence_required)

Overall integrity: PASS
```

Add `--usage`, `--cycle-time` and `--plan` with the original files to confirm
the pack was built from those exact bytes. A pack built with a quality input
also lists `quality_aggregates`, matched with `--quality`. Exit code 0 means every check
passed. Exit code 5 means a check failed or the pack could not be read.

A pass shows the pack is complete, internally consistent and unchanged, and
that every system value recomputes from the observations it carries. A pass
does not show that the aggregate inputs are true. That needs the original
inputs or an external signature. Changing a grade and rehashing the pack still
fails, because the grade is recomputed.

Build the verifier with `python tools/build_verifier.py`. The build is byte
for byte reproducible, so its SHA-256 can be published and compared.

### Independence

Cost data is context, never a benefit input. A pack is built from usage,
outcomes and the review plan only. It reports no savings and no return on
investment. See the [independence and standards note](docs/INDEPENDENCE_AND_STANDARDS.md),
which also maps the pack to Australia's Guidance for AI Adoption.

### What a finance reader sees

[A one page sample for a CFO](docs/samples/cfo_evidence_pack_sample.html)
shows the grade, what the evidence supports saying, what it does not, the
finance sign-off and the independent check. `tools/build_cfo_sample.py`
builds it from a synthetic scenario with the real pipeline, so every figure
on it comes from an attested and verified evidence pack.

### Try it with the bundled synthetic data

```powershell
python .\diffusionledger.py analyse --usage .\data\usage_aggregates.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json --output .\output
python .\diffusionledger.py attest --pack .\output\evidence_pack.json --reviewer-role finance_reviewer --reviewer-reference FIN_REVIEWER_01 --decision revise --review-date 2026-09-01 --reason-code quality_evidence_required --output .\output\evidence_pack.attested.json
python .\tools\build_verifier.py
python -I .\dist\diffusionledger-verify-0.5.0.pyz .\output\evidence_pack.attested.json --usage .\data\usage_aggregates.csv --cycle-time .\data\cycle_time_aggregates.csv --plan .\data\baseline_plan.json
```

The package is an independently installable Python library and command line
tool, with a guided offline Windows demonstration. No LLM or AI assistant
installation is required for deterministic evidence. See
[installation](docs/INSTALLATION.md) and [module handover](docs/MODULES.md).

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
| Compare | Calculate baseline and review usage and cycle time indicators for adopter cohorts. Describe comparison cohorts and the quality exception rate beside them when the plan declares them. | Transparent descriptive changes using declared measurement periods. |
| Associate | Compare aggregate usage rates with median cycle time. | A correlation and directional consistency result. |
| Grade | Apply customer supplied coverage and sufficiency thresholds, the declared quality tolerance and any declared comparison cohorts. | High, Moderate, Low, or Insufficient prototype confidence. |
| Contract | Separate validated codes and metrics from customer-provided context. | A closed-world evidence contract with explicit authority metadata. |
| Render | Produce matching Markdown and JSON evidence packs. | Reviewable evidence with provenance hashes and limitations. |
| Attest | Bind reviewer decisions against the evidence pack digest. | A digest bound integrity record. |
| Verify | Validate the complete evidence schema and semantic invariants, then recalculate evidence and attestation digests independently. | A clear integrity pass or failure. |

Deterministic calculations remain authoritative throughout every processing stage.

## Validation status

| Area | Status | Evidence |
|---|---|---|
| Deterministic pipeline, privacy floor, evidence contract, integrity verification and the standalone verifier | Tested thoroughly | 272 automated tests, all passing. See [test results](#test-results). |
| Behaviour under realistic noise, missing data and null effects | Validated on calibrated synthetic enterprise data | Fourteen seeded scenarios and 7,000 robustness runs. See below. |
| Aggregate handoff from Asterward Relay | Validated on approved synthetic fixtures | [Aggregate handoff](docs/AGGREGATE_HANDOFF.md). |
| Vendor neutral intake: producer registry, usage metrics report adapter and usage dashboard export adapter | Validated on synthetic exports shaped like the published formats. Not yet run on a real export. `inspect-export` reports the structure of a real export without its values, so the shape can be checked first. | [Intake adapters](docs/INTAKE_ADAPTERS.md). |
| Production data | Next stage | Production pilots with design partners. |
| Pricing and packaging | Next stage | Set with design partners. |

Every number in this README comes from synthetic data and traces to a file in
this repository. Nothing here is a measured result from an organisation.

## Synthetic enterprise validation

`tools/synthetic_enterprise.py` builds fourteen scenarios from one fixed seed.
Each scenario has eight baseline weeks and eight review weeks. Eleven have six
adopter cohorts of 14 to 38 people. Three have only three adopter cohorts. Two
scenarios add three comparison cohorts with no rollout. Three carry an
aggregate quality input. The real command line
pipeline analyses every scenario.

### Scenario results

Source: `data/scenarios/results.json`.

| Scenario | What the data contains | Result | Cycle time change | Directional consistency |
|---|---|---|---|---|
| `value_shown` | Usage rises. Cycle time falls after a flat baseline. | Moderate | -9.11% | 0.9792 |
| `no_effect` | Usage rises. Cycle time does not move. | Low | +0.65% | 0.4583 |
| `pre_existing_trend` | Cycle time was already falling and keeps the same pace. | Low. Baseline trend not exceeded. | -11.05% | 0.9583 |
| `step_then_flat` | Cycle time steps down at rollout and then holds level. | Moderate | -12.08% | 1.0 |
| `fading_step` | Cycle time steps down at rollout, then climbs back to its starting level. | Low. Review trend flat or unfavourable. | -7.6% | 0.8542 |
| `mixed_cohort_levels` | Cohorts start between 30 and 70 hours. Every cohort improves. | Moderate | -15.38% | 1.0 |
| `sparse_evidence` | 42% of review observations are missing and volumes are thin. | Insufficient. Comparative metrics suppressed. | Not reported | Not reported |
| `undersized_cohort` | One cohort holds nine people. | Refused with exit code 2. No evidence pack written. | Not reported | Not reported |
| `quality_held_with_comparison` | The `value_shown` adopter rows. Rework rate 8.83% then 7.83%. Comparison cohorts change by -0.33%. | High | -9.11% | 0.9792 |
| `quality_worsened` | The `value_shown` adopter rows. Rework rate 9.73% then 15.2%, beyond the 3 point tolerance. | Low. Quality worsened. | -9.11% | 0.9792 |
| `comparison_shares_improvement` | The `value_shown` adopter rows. Rework rate holds. Comparison cohorts change by -12.87% with no rise in usage. | Moderate. High withheld. | -9.11% | 0.9792 |
| `few_adopter_cohorts` | Only three cohorts adopt. Usage rises. Cycle time falls after a flat baseline. | Moderate | -9.71% | 1.0 |
| `few_cohorts_prior_trend` | Only three cohorts adopt. Cycle time was already falling and keeps the same pace. | Low. Baseline trend not exceeded. | -11.17% | 1.0 |
| `few_cohorts_no_effect` | Only three cohorts adopt. Usage rises. Cycle time does not move. | Low | -1.05% | 0.5417 |

Every evidence pack produced above passes `verify`.

### Robustness across 500 seeds

One seed can flatter a method. Each scenario was therefore repeated over 500
independent seeds. Source: `data/scenarios/robustness.json`.

| Scenario | Expected outcome | Runs matching | Other outcomes |
|---|---|---|---|
| `value_shown` | Moderate | 498 of 500 (99.6%) | Low in 2 |
| `no_effect` | Low | 500 of 500 | None |
| `pre_existing_trend` | Low | 481 of 500 (96.2%) | Moderate in 19 |
| `step_then_flat` | Moderate | 484 of 500 (96.8%) | Low in 16 |
| `fading_step` | Low | 500 of 500 | None |
| `mixed_cohort_levels` | Moderate | 500 of 500 | None |
| `sparse_evidence` | Insufficient | 500 of 500 | None |
| `undersized_cohort` | Refused | 500 of 500 | None |
| `quality_held_with_comparison` | High | 498 of 500 (99.6%) | Low in 2 |
| `quality_worsened` | Low | 500 of 500 | None |
| `comparison_shares_improvement` | Moderate | 497 of 500 (99.4%) | Low in 3. High in none. |
| `few_adopter_cohorts` | Moderate | 469 of 500 (93.8%) | Low in 31 |
| `few_cohorts_prior_trend` | Low | 494 of 500 (98.8%) | Moderate in 6 |
| `few_cohorts_no_effect` | Low | 497 of 500 (99.4%) | Moderate in 3 |

### Findings

1. The privacy floor and the sufficiency gate held in every run. No undersized
   cohort produced an evidence pack. No sparse dataset produced a comparison.
2. A null effect with six adopter cohorts was never graded above Low. With
   three cohorts it was graded Low in 497 of 500 runs. In the other 3, chance
   alone produced a favourable looking result and the grade was Moderate.
3. A built in 13% effect at full adoption was graded Moderate in 99.6% of runs
   with six adopter cohorts. Weekly noise pushed the other 0.4% to Low.
4. A continuing prior trend with no added effect reached Moderate in 19 of
   500 runs with six cohorts (3.8%) and in 6 of 500 with three cohorts
   (1.2%). Together that is 25 of 1,000 runs, the 2.5% rate the tolerance is
   designed for. The six cohort count alone is above that rate and inside
   what 500 runs can produce by chance.
5. **Limitation resolved in 0.3.0.** Release 0.2.0 compared every review
   observation with one pooled baseline median. With cohorts starting between
   30 and 70 hours, every cohort improved and the result still graded Low in
   500 of 500 runs. Field registry `2.3.0` compares each cohort with its own
   baseline median. `mixed_cohort_levels` then graded Moderate in 453 of 500
   runs. The other 47 graded Low for the reason finding 10 fixes, and the
   scenario now grades Moderate in every run. See
   [directional consistency](#directional-consistency).
6. **Limitation resolved in 0.3.0.** A clear step down followed by a level
   review window graded Low in 257 of 500 runs under release 0.2.0, because
   any review slope at or above zero counted as unfavourable. Field registry
   `2.3.0` accepts a flat review slope when review results sit below the
   projected baseline trend and are not climbing back. `step_then_flat` now
   grades Moderate in 484 of 500 runs. `fading_step`, where the gain is lost
   by the end of review, still grades Low in every run. See
   [review trend rule](#review-trend-rule).
7. With a quality input that held and comparison cohorts that did not move,
   the same adopter rows that grade Moderate in `value_shown` graded High in
   498 of 500 runs. The other 2 are the runs where `value_shown` itself
   grades Low.
8. A quality exception rate that rose from about 8% to about 15% graded Low
   in every run, although cycle time fell by the same amount.
9. When comparison cohorts improved as much as adopters with no rise in
   usage, no run reached High. 497 of 500 stayed Moderate. In 1 further run
   the sampled quality rate rose past the tolerance by chance and the grade
   fell to Low.
10. **Limitation resolved in 0.5.0.** With only three adopter cohorts, a real
    13% effect graded Low in 110 of 500 runs under release 0.4.0. The trend
    fields used the raw median across cohorts for each week. With few
    cohorts that median carries the cohorts' different starting levels as
    noise, so a flat baseline often looked like a falling one that the
    review then had to beat. Field registry `2.5.0` reads each cohort
    relative to its own baseline before taking the weekly median.
    `few_adopter_cohorts` now grades Moderate in 469 of 500 runs. The guard
    against a real prior trend did not weaken: `few_cohorts_prior_trend`
    reached Moderate in 12 of 500 runs before the change and in 6 after.
    `few_cohorts_no_effect` reached Moderate in 4 before and in 3 after.
    See [trend basis](#trend-basis).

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

### Review trend rule

A favourable result can arrive as a step: cycle time drops when the rollout
starts and then holds. The review slope is then about zero, and noise makes it
slightly positive in about half of all samples.

| Field in `analysis.association` | Meaning |
|---|---|
| `review_cycle_time_slope_hours_per_period` | Least squares slope of the review period values. See [trend basis](#trend-basis). |
| `review_cycle_time_slope_tolerance_hours_per_period` | One sided 97.5% Student t quantile times the standard error of that slope. Null with fewer than three review periods. |
| `review_cycle_time_trend_rising` | True only when the slope is above the tolerance. With no tolerance, any positive slope counts as rising. |

Reason code `confidence.review_trend_unfavourable` caps the grade at Low when
the review slope is at or above zero, unless both of these hold:

* `review_beyond_baseline_trend` is true, so review results sit below the
  projected baseline trend by more than its tolerance.
* `review_cycle_time_trend_rising` is false, so review results are not
  climbing back by more than noise.

A negative review slope is treated as before. The template text is unchanged.

### Directional consistency

`directional_consistency` is the share of review observations that fall below
the baseline median of their own cohort. Each cohort is its own reference, so
cohorts that start from different levels do not distort the share. A review
observation equal to its cohort baseline is not favourable. A review
observation whose cohort has no baseline observation cannot be shown to be
favourable and counts as not favourable.

The overall cycle time change still pools cohorts. The trend fields do not.

### Trend basis

The slope, projection and tolerance fields in `analysis.association` fit a
line through one value per period. That value is built in three steps:

1. Each cohort observation is divided by that cohort's mean baseline cycle
   time. Every cohort is then centred on 1, whatever level it started from.
2. The period value is the median of those ratios across cohorts. One unusual
   cohort week cannot move a median.
3. The value is multiplied by the pooled baseline median, so the fields stay
   in hours.

A cohort with no baseline observation has no level of its own and is left
out of the trend fields. It still counts in every other figure.

When all cohorts start from the same level, this gives the same values as a
raw median. It matters when cohorts differ or are few.

Two alternatives were tried and rejected. A mean across cohorts detected more
real effects, but one unusual week in one of three cohorts could then hide a
real prior trend. Dividing by each cohort's baseline median, not its mean,
let a continuing prior trend through more often than the tolerance is
designed for. Those trials were development runs and are not committed, so
no figure from them is quoted here.

### Quality evidence

A plan may declare one aggregate quality measure, `rework_rate` or
`defect_rate`, with `maximum_exception_rate_increase`. The quality file then
becomes a required input. It has one row per period and cohort:
`period,cohort_id,cohort_size,assessed_items,exception_items`. It keeps the
cohort floor of ten and accepts rows only for the cohorts under review.

| Field in `analysis.quality` | Meaning |
|---|---|
| `baseline_exception_rate`, `review_exception_rate` | Exception items divided by assessed items, pooled over the window. |
| `exception_rate_change_percentage_points` | Review rate minus baseline rate, in points. |
| `sufficient` | True when each window meets the plan's coverage ratio and item threshold. |
| `within_tolerance` | True when the rate rose by no more than the declared tolerance. Null when evidence is not sufficient. |

Quality is a guardrail on the outcome. It is never counted as a benefit.

| Quality evidence | Effect on the grade |
|---|---|
| Not declared | Unchanged. The grade cannot exceed Moderate. |
| Declared, not sufficient | The grade cannot exceed Moderate. |
| Worsened beyond the tolerance | Low. |
| Held | A Moderate grade becomes High, unless a moderate confounder is still open or a declared comparison withholds it. |

The quality measure and its definition are the customer's. The pack records
that as a limitation.

### Comparison cohort

A plan may declare `cohort_roles` with `adopter` and `comparison` cohorts.
Every cohort in the data must then have a role. The headline analysis covers
adopter cohorts only. `analysis.comparison` describes the comparison cohorts
over the same periods.

| Field in `analysis.comparison` | Meaning |
|---|---|
| `cycle_time_percent` | Change in the comparison cohorts' median cycle time. |
| `difference_in_change_percentage_points` | Adopter change minus comparison change. |
| `review_active_user_rate` | Usage in the comparison cohorts during review. |
| `sufficient` | True when both windows meet the plan's item threshold. |
| `adopter_improvement_exceeds_twice_comparison` | True when adopters improved and the comparison cohorts moved less than half as far. |

The comparison is descriptive. Cohorts are declared by the customer, not
assigned at random, and the pack says so in a limitation. The claim ceiling
stays "descriptive association only" at every grade, including High.

A comparison can withhold High. It never raises a grade and never lowers
one. The half share is a fixed design assumption, chosen so that week to week
noise cannot satisfy it.

### Calibration

Published studies set the plausible range of two parameters only. No study
data is reproduced. Source: `data/scenarios/manifest.json`.

| Parameter | Value | Basis |
|---|---|---|
| Favourable effect | 13% lower median cycle time at full review adoption | Brynjolfsson, Li and Raymond (2025), Quarterly Journal of Economics 140(2), report 15% more issues resolved per hour. Converted as 1 - 1/1.15. Cui et al., Management Science, report 26% more completed tasks. The lower figure is used. |
| Null effect | 0% expected change | METR (2025) measured experienced developers 19% slower with AI tools. Zero sits inside the published range. |
| Adoption curve | About 25% active at baseline, rising from 55% to 70% in review | Design assumption. No external source. |
| Step adoption curve | About 25% active at baseline, about 70% from the first review week. Used by `step_then_flat` and `fading_step`. | Design assumption. No external source. |
| Fading effect | 13% effect in the first review week, falling evenly to 0% by the last. Used by `fading_step`. | Design assumption. No external source. |
| Mixed cohort levels | Typical cohort medians of 30, 38, 46, 54, 62 and 70 hours. Used by `mixed_cohort_levels`. Other scenarios keep cohorts within 44 to 49 hours. | Design assumption. No external source. |
| Quality exception rate | 8% of assessed items. `quality_worsened` rises to 15% in review. Declared tolerance is 3 points. Each item is drawn independently. | Design assumption. No external source. |
| Comparison cohorts | Three further cohorts of 29, 24 and 19 people stay at about 25% active through review. In `comparison_shares_improvement` their cycle time falls by the same 13%. | Design assumption. No external source. |
| Shared adopter evidence | The three quality scenarios reuse the adopter rows of `value_shown`, so only the quality input and the comparison cohorts differ. | Design assumption. No external source. |
| Few adopter cohorts | The first three cohorts only, with 38, 31 and 26 people. Used by `few_adopter_cohorts`, `few_cohorts_prior_trend` and `few_cohorts_no_effect`. | Design assumption. No external source. |
| Weekly noise | 3% standard deviation on cohort median cycle time | Design assumption. No external source. |
| Cohort sizes and volumes | 14 to 38 people, about 1.3 completed items per person per week | Design assumption. No external source. |

The cited studies measured task productivity in other settings. They do not
measure cycle time in these scenarios.

### What this validation establishes

* The pipeline applies its privacy, sufficiency and grading rules as designed
  under noise and missing data.
* The pipeline reports a null effect as Low in every run with six adopter
  cohorts and in 99.4% of runs with three. It reports thin evidence as
  Insufficient.
* High is reached only with quality evidence that held. Worsened quality
  grades Low. A comparison that shares the improvement withholds High.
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

Run on 10 December 2026 with Python 3.14 on macOS:
`python -m unittest discover -s tests`.

| Result | Count |
|---|---|
| Tests run | 272 |
| Passed | 272 |
| Failed | 0 |

## Repository contents

| Path | Purpose |
|---|---|
| `diffusionledger.py` | Compatibility script/import facade. |
| `diffusionledger_core` | Reusable deterministic modules, optional adapters and installed resources. |
| `data` | Contains synthetic aggregate usage and cycle time inputs. `data/quality_comparison` adds a quality input and a comparison cohort. |
| `data/scenarios` | Seeded synthetic enterprise scenarios, results and robustness counts. |
| `golden` | Contains the expected evidence pack output for the demonstration data and for `data/quality_comparison`. |
| `assets` | Contains the generated project cover image. |
| `tests` | Contains golden, privacy, retention, and claim tests. |
| `tools` | Contains the bounded narrator example, the synthetic enterprise generator, the standalone verifier builder, the CFO sample builder and the self-contained release builder. |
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
* High confidence requires a declared quality measure whose exception rate
  held within the declared tolerance, and no open moderate confounder. A
  declared comparison cohort must also support it.
* The quality measure, its definition and the cohort roles are customer
  declarations. The system checks their arithmetic, not their truth.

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
exactly from the finite `2.1` template registry. Each authoritative record binds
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
field-rule registry `2.5.0`. The registry contains 267 path rules, including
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

## Follow the work

- **Read the article:** [Your AI dashboard shows activity. Your CFO wants evidence.](https://www.linkedin.com/pulse/your-ai-dashboard-shows-activity-cfo-wants-evidence-anupam-kumar-ia0xe/)
- **Get the next one:** [The Evidence Ledger](https://www.linkedin.com/newsletters/7536721100077158400/), my monthly LinkedIn newsletter. Each edition links the code behind it.
- **Useful?** Star this repo, or [follow me on GitHub](https://github.com/akumarau).
- **Questions or corrections:** [open an issue](https://github.com/akumarau/asterward-diffusionledger/issues/new).

## Licence

Copyright (c) 2026 Anupam Kumar, trading as Asterward. All rights reserved.
You may read and evaluate this repository. Any other use needs written
permission. See [LICENSE](LICENSE).
