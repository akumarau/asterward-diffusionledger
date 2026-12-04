# Asterward Diffusion Ledger changelog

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
