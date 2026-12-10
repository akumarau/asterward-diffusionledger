# Asterward Diffusion Ledger changelog

## 0.5.0: Trend fields for few cohorts and an export inspector (2026-12-10)

### Changed

- Field registry is now `2.5.0`. It still has 267 path rules. No field is
  added, removed or renamed. Plan and pack schema stay `2.0`. Template
  registry stays `2.1`. Packs written under registry `2.4.0` no longer
  verify.
- The slope, projection and tolerance fields in `analysis.association` now
  read each cohort against its own baseline. Each cohort observation is
  divided by that cohort's mean baseline cycle time. The period value is the
  median of those ratios across cohorts, multiplied by the pooled baseline
  median so it stays in hours. Earlier registries used the raw median across
  cohorts, which carried the cohorts' different starting levels as noise.
- A cohort with no baseline observation is left out of the trend fields.
- Headline medians, percentage change and directional consistency do not
  change.
- The golden output is regenerated for this intentional contract change. Six
  trend values move slightly in each golden pack. Grades, reasons and wording
  do not change.

### Added

- Three synthetic scenarios with three adopter cohorts:
  `few_adopter_cohorts`, `few_cohorts_prior_trend` and
  `few_cohorts_no_effect`. There are now fourteen scenarios and 7,000
  robustness runs. The eleven earlier scenario inputs regenerate byte for
  byte.
- Command `inspect-export`. It reports the structure of a usage export:
  layout, column names or JSON paths, value kinds, date formats and counts,
  with a fit list for the matching intake adapter. No cell value, JSON value,
  date, number from the data or person key reaches the report. Names that
  read as data are withheld, and `--withhold-names` leaves out every name.
  See `docs/INTAKE_ADAPTERS.md`.

### Measured effect across 500 seeds

- Real effect with three adopter cohorts graded Moderate: 390 runs before,
  469 after.
- Continuing prior trend with three cohorts graded Moderate: 12 before, 6
  after.
- No effect with three cohorts graded Moderate: 4 before, 3 after.
- Continuing prior trend with six cohorts graded Moderate: 11 before, 19
  after. The two prior trend scenarios together give 25 of 1,000 runs, the
  2.5% rate the tolerance is designed for.
- `mixed_cohort_levels` graded Moderate: 453 before, 500 after.

### Fixed

- Three scenario tests added in 0.4.0 sat below the line that starts the
  test run, so they never ran. They run now and pass unchanged.
- All 272 tests pass.

## 0.4.0: Quality evidence, comparison cohort and a High grade (2026-12-10)

### Added

- Quality evidence. A plan may declare one aggregate quality measure,
  `rework_rate` or `defect_rate`, with a tolerance. `analyse --quality` then
  reads a quality file with the same cohort floor of ten.
- Comparison cohort. A plan may declare adopter and comparison cohorts. The
  pack describes the comparison cohorts beside the adopters. The result stays
  descriptive.
- A High grade. It needs quality that held within the declared tolerance, no
  open moderate confounder and, when a comparison is declared, adopters that
  improved more than twice as much as the comparison cohorts. A comparison
  can withhold High. It never raises or lowers a grade.
- Three synthetic scenarios for the new rules, and a second golden pack that
  exercises every new field rule.
- A one page sample evidence pack for a finance reader,
  `docs/samples/cfo_evidence_pack_sample.html`, built from a synthetic
  scenario by the real pipeline.

### Changed

- Field registry is now `2.4.0` with 267 path rules. Template registry is now
  `2.1`. Plan and pack schema stay `2.0`. Packs written under an earlier
  registry no longer verify.
- The golden output is regenerated. It gains null quality, comparison and
  cohort role fields. Its analysis values, grade and wording are unchanged.
- A plan without the new fields grades exactly as before.
- All 221 tests pass.

## 0.3.0: Standalone verifier, vendor neutral intake and two grading fixes (2026-12-10)

### Added

- A standalone verifier, `diffusionledger-verify`, that ships as one file. An
  auditor can run it alone. It reads files only and recomputes the analysis,
  the grade, the wording and the digests from the observations in the pack.
- An independence and standards note. Cost data is context, never a benefit
  input. The note maps the evidence pack to Australia's Guidance for AI
  Adoption.
- Vendor neutral intake. The aggregate handoff accepts any producer the
  installed fixture catalog registers. Two adapters convert a usage metrics
  report and a usage dashboard export into the usage aggregate. Both are
  tested on synthetic exports only. See `docs/INTAKE_ADAPTERS.md`.
- Three synthetic scenarios: `step_then_flat`, `fading_step` and
  `mixed_cohort_levels`.

### Changed

- Field registry is now `2.3.0` with 224 path rules.
- Review trend rule. A clear step down followed by a level review window no
  longer grades Low when review results sit below the projected baseline
  trend and are not climbing back.
- Directional consistency compares each cohort with its own baseline median,
  not with one pooled median.
- The README opens with finance attestation and independent verification.
- The golden output is regenerated for the new fields.

## 0.2.0: Synthetic enterprise validation and baseline trend projection (2026-12-10)

### Added

- Five seeded synthetic enterprise scenarios in `data/scenarios`, with a
  generator, a pipeline runner and a 500 seed robustness sweep in
  `tools/synthetic_enterprise.py`.
- Baseline trend projection. When cycle time was already improving, review
  results must fall below the projected baseline trend by more than a one
  sided 97.5% Student t tolerance.
- Four `analysis.association` fields that record the projection, the
  deviation, the tolerance and the verdict.
- README sections for validation status, scenario results, robustness,
  calibration and test results.

### Changed

- Field registry is now `2.2.0` with 222 path rules. Plan and pack schema stay
  `2.0`. Packs written under registry `2.1.1` no longer verify.
- Unix line endings are pinned for `data` and `golden`, so input digests match
  on every platform. The golden output is regenerated to match.
- All 115 tests pass.

## 0.1.0: First public release (2026-12)

### Added

- Deterministic evidence packs built from approved aggregate usage and cycle
  time exports.
- A privacy floor that refuses a run before any calculation. Cohorts must
  hold at least ten people. Prompt content and person identifiers are refused.
- Evidence schema `2.0` with a closed, versioned template registry for every
  authoritative sentence.
- Digest bound reviewer records, and independent verification of evidence and
  attestation digests.
- Optional model narration that can only select eligible sentence IDs. A
  deterministic fallback applies whenever model output is unavailable or
  malformed.
- A synthetic aggregate handoff contract shared with Asterward Relay.
- An installable Python package, a `diffusionledger` command, and a guided
  offline Windows demonstration.
- Synthetic fixtures, golden output and a standard library test suite.

### Notes

- All data in this repository is synthetic. It demonstrates processing, not
  verified financial benefit.
- `assets/diffusionledger-cover.png` shows the earlier DiffusionLedger name.
  Run `tools/generate_project_image.ps1` on Windows to regenerate it.
- One known test failure remains in `tests/test_golden.py`. The generated pack
  no longer matches the stored golden output. It will be resolved in a later
  release.
