# Independence and standards note

This note states what Asterward Diffusion Ledger keeps separate, and shows
where an evidence pack can support an organisation that follows Australia's
Guidance for AI Adoption. It makes no conformance claim.

## Independence

### Cost data is context, never a benefit input

An evidence pack is built from three inputs only: aggregate usage, aggregate
outcomes and the customer's review plan. Cost data from any AI spend or
routing tool is not one of them.

| Rule | Where it is enforced |
|---|---|
| The confidence grade is a function of usage rows, outcome rows and the plan. | `analysis.analyse_evidence` takes exactly those three arguments. |
| Cost context from a handoff is written to a separate `cost_context.json`. It is not inside the evidence object and is not covered by the pack digest. | `handoff.analyse_handoff`. Test `test_bridge_02_handoff_matches_normal_snapshots_and_cost_is_separate`. |
| A handoff pack is identical to the pack built from the same three inputs without any cost data. | The same test compares both packs. |
| Financial values in a pack come from the customer's plan and keep their source metadata. A cost estimate from another tool cannot replace them. | `finance` module and [aggregate handoff](AGGREGATE_HANDOFF.md), acceptance item BRIDGE-07. |
| Cost context must carry the limitation codes `not_ledger_finance_input` and `not_causal_evidence`. | `handoff_protocol`. |
| Verification recomputes every system value from the aggregate observations inside the pack. No cost value is read. | `integrity.verify_pack_integrity`. |

The pack does not calculate savings, return on investment or a benefit in
currency. It reports a descriptive change in an outcome measure next to a
descriptive change in usage, with a bounded confidence grade.

### The evidence tool is separate from the spend tool

Asterward Relay accounts for and routes AI usage. Asterward Diffusion Ledger
produces outcome evidence. They are two products.

* Neither package imports or installs the other.
* The only connection is the `aggregate_handoff.v1` contract, which is a
  directory of files with a manifest. The contract is published in
  [aggregate handoff](AGGREGATE_HANDOFF.md).
* Any tool that can write the three aggregate inputs can feed the Ledger. The
  Ledger does not need Relay.

### Verification does not depend on the producer

Anyone holding an evidence pack can check it without the organisation that
produced it and without the rest of this package.

* `diffusionledger-verify` is a standalone verifier. It is one file, needs
  only Python, reads files only, and never calls a model, starts a process or
  opens a network connection. See [installation](INSTALLATION.md).
* It recomputes the analysis, grade, template wording and digests from the
  aggregate observations in the pack.
* Given the original input files, it confirms the pack was built from those
  exact bytes.

### What a pack and a pass do not establish

* A pass shows the pack is complete, internally consistent and unchanged. It
  does not show the aggregate inputs are true. A coherent rewrite of the
  inputs and the pack together can pass. Authenticity needs the original
  inputs or an external signature.
* A reviewer record binds a role, a decision, a date and a reason code to the
  pack digest. It is not a legal signature and does not endorse customer
  supplied text.
* Evidence is descriptive association. It is not a causal finding.
* A pack is not an audit report or an assurance opinion. An organisation that
  needs assurance should engage an assurance practitioner, who can use the
  pack and the verifier as inputs.

## Crosswalk to Australia's Guidance for AI Adoption

### The guidance

The Guidance for AI Adoption is published by Australia's National Artificial
Intelligence Centre, dated October 2025. It has two versions, "foundations"
and "implementation guidance", built on the same six essential practices. The
Voluntary AI Safety Standard page now states that the standard is no longer in
use and has been replaced by this guidance.

The guidance is about governing the AI systems an organisation builds or
uses. The Ledger does not govern an AI system. It measures outcomes around AI
use. The crosswalk therefore shows where a pack can serve as a record inside
an organisation's own practice. It does not show that using the Ledger meets
any practice.

We found no practice dedicated to measuring realised benefits. The closest
items are 2.1.5, 4.1.1, 5.2.2 and 5.2.4, listed below.

### Crosswalk

Practice and item headings are quoted from the implementation guidance.

| Essential practice | Guidance items | What an evidence pack contributes | What it does not cover |
|---|---|---|---|
| 1. Decide who is accountable | 1.1 Accountable people. 5.1.5 on documented authorisation from the accountable person. | Reviewer records bind a reviewer role, decision, date and reason code to the pack digest. Finance and business reviewers hold every approval decision. The plan names owner roles as customer context. | It does not assign accountability. Owner roles are customer supplied and unverified. |
| 2. Understand impacts and plan accordingly | 2.1.5 on documenting potential benefits and harms for each system. | A descriptive record of how one outcome measure changed for one workflow, with declared interventions and confounders. | No stakeholder engagement, harm assessment or redress process. |
| 3. Measure and manage risks | Practice 3 as a whole. | Declared confounders with severity and status, coded limitations and a bounded confidence grade. A privacy refusal stops the run before any calculation. | It is not an AI risk assessment and holds no incident record. |
| 4. Share essential information | 4.1 Maintain an AI register. 4.2 AI system transparency and explainability. | A register entry can reference a pack by run identifier and digest as its record of observed outcomes against the stated purpose. Every authoritative sentence comes from a closed template registry. The pack states whether optional model narration was used. | It is not an AI register and does not describe an AI system's design or limits. |
| 5. Test and monitor | 5.1.3 on documenting tests and outcomes for audits. 5.2 Monitor system performance, including 5.2.2 and 5.2.4. 5.3 Conduct additional testing proportionate to risk, including 5.3.2 and 5.3.3. 5.4 Implement robust data and cybersecurity measures. | An outcome measure compared across declared baseline and review periods with declared thresholds. A plan may add one aggregate quality measure with a declared tolerance, and declared comparison cohorts described beside the adopter cohorts. The result is reproducible and digest bound. The standalone verifier supports an independent review. Inputs are aggregate only, every cohort holds at least ten people, prompt content and person identifiers cause refusal, and raw retention cannot exceed ninety days. | It does not test the AI system itself for accuracy, safety or security. |
| 6. Maintain human control | 6.1 Maintain human oversight and control. | A person records each review decision. Model narration is optional and can only select from approved sentence identifiers. A model cannot change a calculation, a grade, a threshold or a reviewer decision. | It does not provide operational oversight or intervention for a deployed AI system. |

### Sources

Checked on 10 December 2026.

* Guidance for AI adoption: foundations.
  <https://www.ai.gov.au/staying-safe-and-responsible/essential-ai-practices/guidance-ai-adoption-foundations>
* Guidance for AI adoption: implementation guidance.
  <https://www.ai.gov.au/staying-safe-and-responsible/essential-ai-practices/guidance-ai-adoption-implementation-guidance>
* Voluntary AI Safety Standard, status statement.
  <https://www.industry.gov.au/publications/voluntary-ai-safety-standard>

This note cites no other standard and claims conformance with none. Check the
sources again before relying on an item number, because the guidance pages are
updated in place.
