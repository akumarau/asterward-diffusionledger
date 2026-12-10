# Asterward Diffusion Ledger changelog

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
