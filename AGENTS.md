# Asterward Diffusion Ledger Agent Governance

## Agent purpose

Build finance review evidence from approved aggregate exports only.

Keep calculations deterministic, transparent, reproducible, and locally executable.

Never convert descriptive association into causal business impact.

## Data governance

Use synthetic or approved customer supplied aggregate exports only.

Never use employer or client internal data within demonstrations or tests.

Never store secrets, tokens, or credentials within source files.

Keep customer source files outside version control and generated outputs.

## Mandatory privacy floor

Every cohort must contain at least ten people.

Prompt content or person identifiers require immediate processing refusal.

Person level cross vendor joins remain unsupported by design.

Individual rankings and performance scoring must never appear anywhere.

Raw staging retention must never exceed ninety calendar days.

Stop processing before calculations whenever privacy validation fails.

Never create partial or success shaped evidence after refusal.

## Evidence rules

Use customer declared baselines, review windows, and sufficiency thresholds.

Report descriptive changes, coverage, association, confounders, and limitations
only through eligible, versioned system templates.

Every authoritative string must bind an enumerated template ID, its exact
rendering, registry version, and `system_template` source. Verification must
recompute eligibility and exact text; a self-consistent hash is insufficient.

Store arbitrary customer labels and descriptions only in the structurally
separate `customer_context` channel. Mark them `customer_provided`,
`unverified`, and non-authoritative. Privacy scan them, but never use them in
calculations, grades, template eligibility, claim selection, or authoritative
wording.

Render customer context in Markdown only as containment-safe ASCII JSON string
literals in inline code. Escape line separators and Markdown or HTML controls.

Input manifests must retain only system-defined input roles, exact-byte SHA-256
digests, byte sizes, and row counts. Never retain customer-controlled filenames.

Customer supplied financial values and exchange inputs must retain source
metadata. Mark system-derived conversions separately.

Finance and business reviewers retain every approval decision.

Reviewer records bind the complete pack but do not endorse customer-provided
assertions and are not legal digital signatures.

Describe reviewer records as digest bound integrity records only.

## Model governance

Model narration must remain optional for every successful run.

Models may receive approved summary JSON, never source exports.

Models cannot change calculations, grades, thresholds, or reviewer decisions.

Models may select eligible sentence identifiers only and may not introduce text.

Accept only the exact narrator response object with one `sentence_ids` field and
a bounded, non-empty, duplicate-free list of eligible string IDs. Any other
shape must use the deterministic fallback and a stable governed error code.

Use deterministic narrative whenever model output becomes unavailable.

Require explicit model command options for every narrated run.

## Required validation

Run all standard library tests before presenting changed behaviour.

Update golden outputs only after intentional evidence contract changes.

Keep the undersized cohort privacy test permanently enabled.

Keep integrity tampering tests permanently enabled before releases.

## Contract boundary and review termination

Schema `2.0` is a clean boundary. Reject legacy free-text plans with a precise
governed error; never silently reinterpret them.

The system makes no claim to detect all causal or semantic assertions in
arbitrary English. Customer English is unverified context outside the
system-authored semantic channel. Review is complete when every authoritative
string is exactly derivable from the finite registry and structured evidence,
and verify/attest reject changed text, source metadata, eligibility, or
separation invariants even after rehashing. Universal NLP paraphrase detection
is not an acceptance criterion.
The authority metadata must state this scope exactly as
`authority_contract.universal_arbitrary_english_detection=false`.

## Field invariant architecture

The immutable, code-owned field-rule registry is the complete contract matrix.
Generated packs carry only its exact version and digest. Every emitted
container, leaf, variable-array element, and attestation path must resolve to
exactly one rule declaring authority, type, cardinality, constraints, source,
invariant ID, mutation expectation, and authenticity requirements.

Generation and verification must share canonical derivation helpers. Unknown
paths, missing required fields, authority relabelling, and mutations of
system-derived, template, or integrity relationships must fail after rehashing.
Manifest usage and cycle row counts equal the corresponding canonical
observation totals. Do not emit a smallest-cohort summary unless canonical
per-observation exposure facts are retained and the value is derived from them.

Internal consistency and digest integrity do not prove source authenticity.
A coherent attacker rewrite of customer/source roots may pass internal checks.
Authenticity requires original inputs or external signatures. Reviewer
acceptance terminates when emitted-path coverage is exact, every invariant ID
is exercised, declared authority mutation behavior holds, and no unknown path
passes.

## Web fetching and browser tools

**Load-bearing rule. Do not remove, weaken, or override without explicit approval from the repo owner.**

Priority: High. Rationale: browser automation is the top token cost in agent workflows. Category selection beats tool tuning.

### Selection hierarchy (strict, no skipping)

1. **Native API first.** Reddit, GitHub, StackExchange, RSS. If the source offers one, use it. No browser, no scraper.
2. **Lightweight extractor second.** Firecrawl, Jina Reader (r.jina.ai), or Crawl4AI for read-only content. Returns markdown at low token cost.
3. **Real browser last.** Only when JavaScript rendering or an authenticated session is genuinely required.

### Playwright rules (when unavoidable)

- MUST use snapshot mode (accessibility tree). NEVER vision mode. NEVER screenshots for content extraction.
- MUST fetch one page per task. Do not chain full page reads without a stated reason.
- MUST cache every fetch. On repeat visits, diff against the cached copy and act only on changes.

### Adding new tools

Before adding any browser or scraping MCP tool, the PR must state why levels 1 to 3 above are insufficient. Without that justification, the PR is rejected.

### Change control

Edits to this section require repo owner review. Do not consolidate, summarise, or delete during routine AGENTS.md maintenance.
