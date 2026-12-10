"""Build the one page CFO sample evidence pack from real pipeline output.

Usage (from the repository root)::

    python tools/build_cfo_sample.py

The page is written to ``docs/samples/cfo_evidence_pack_sample.html``. Every
figure on it is read from an evidence pack that this script builds, attests
and verifies with the real pipeline, using the synthetic scenario
``data/scenarios/quality_held_with_comparison``. Nothing is typed in by hand,
and the output is deterministic.
"""

from __future__ import annotations

import html
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diffusionledger_core import verifier  # noqa: E402
from diffusionledger_core.api import (  # noqa: E402
    attest_pack,
    build_evidence_pack,
)
from diffusionledger_core.templates import _render_template  # noqa: E402

SCENARIO = ROOT / "data" / "scenarios" / "quality_held_with_comparison"
OUTPUT = ROOT / "docs" / "samples" / "cfo_evidence_pack_sample.html"
REVIEW = {
    "reviewer_role": "finance_reviewer",
    "reviewer_reference": "FIN_REVIEWER_01",
    "decision": "accept",
    "review_date": "2026-09-01",
    "reason_code": "accepted_as_presented",
}

STYLE = """
  @page { size: A4; margin: 10mm; }
  * { box-sizing: border-box; }
  body { font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; color: #14202b;
         margin: 0 auto; max-width: 190mm; padding: 5mm 0; font-size: 8.9pt; line-height: 1.32; }
  .sample { background: #14202b; color: #fff; font-size: 8pt; letter-spacing: .08em;
            text-transform: uppercase; padding: 3px 8px; display: inline-block; }
  h1 { font-size: 16pt; margin: 5px 0 2px; }
  .sub { color: #4a5a68; margin: 0 0 8px; }
  h2 { font-size: 9pt; text-transform: uppercase; letter-spacing: .06em; color: #4a5a68;
       margin: 0 0 4px; border-bottom: 1px solid #c9d2da; padding-bottom: 2px; }
  .verdict { display: grid; grid-template-columns: 34mm 1fr; gap: 10px; border: 1.5px solid #14202b;
             padding: 6px 10px; margin-bottom: 7px; align-items: center; }
  .grade { text-align: center; border-right: 1px solid #c9d2da; padding-right: 10px; }
  .grade b { display: block; font-size: 20pt; color: #0b6b4f; line-height: 1.1; }
  .grade span { font-size: 7.6pt; color: #4a5a68; text-transform: uppercase; letter-spacing: .06em; }
  .verdict p { margin: 0 0 3px; }
  .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; margin-bottom: 7px; }
  .tile { border: 1px solid #c9d2da; padding: 6px 8px; }
  .tile .label { font-size: 7.6pt; color: #4a5a68; text-transform: uppercase; letter-spacing: .05em; }
  .tile .value { font-size: 13.5pt; font-weight: 600; margin: 2px 0 1px; white-space: nowrap; }
  .tile .note { font-size: 8pt; color: #4a5a68; }
  .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 6px; }
  ul { margin: 0; padding-left: 14px; }
  li { margin-bottom: 1.5px; }
  .yes li::marker { color: #0b6b4f; }
  .no li::marker { color: #a8321f; }
  table { width: 100%; border-collapse: collapse; font-size: 8.8pt; }
  td { padding: 1.5px 0; vertical-align: top; }
  td:first-child { color: #4a5a68; width: 37%; padding-right: 6px; }
  code { font-family: Consolas, 'SF Mono', monospace; font-size: 8pt; word-break: break-all; }
  .limits { columns: 2; column-gap: 26px; }
  .limits li { break-inside: avoid; }
  .foot { border-top: 1px solid #c9d2da; margin-top: 6px; padding-top: 4px; font-size: 7.6pt; color: #4a5a68; }
  @media print { body { padding: 0; } }
"""


def _percent(rate: float) -> str:
    return f"{rate * 100:.1f}%"


def _signed(value: float) -> str:
    return f"{value:+.2f}%"


def build_pack() -> tuple[dict, dict]:
    """Build, attest and verify the sample pack. Return it with the report."""
    pack = build_evidence_pack(
        SCENARIO / "usage.csv",
        SCENARIO / "cycle_time.csv",
        SCENARIO / "plan.json",
        quality_path=SCENARIO / "quality.csv",
    )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "evidence_pack.json"
        path.write_text(json.dumps(pack), encoding="utf-8")
        attested = attest_pack(path, **REVIEW)
        attested_path = Path(directory) / "evidence_pack.attested.json"
        attested_path.write_text(json.dumps(attested), encoding="utf-8")
        report = verifier.verify_pack_file(
            attested_path,
            {
                "usage": SCENARIO / "usage.csv",
                "cycle_time": SCENARIO / "cycle_time.csv",
                "plan": SCENARIO / "plan.json",
                "quality": SCENARIO / "quality.csv",
            },
        )
    if not report["overall_valid"]:
        raise SystemExit("the sample pack did not verify.")
    return attested, report


def render(pack: dict, report: dict) -> str:
    esc = html.escape
    evidence = pack["evidence"]
    analysis = evidence["analysis"]
    confidence = analysis["confidence"]
    baseline, review = analysis["baseline"], analysis["review"]
    changes = analysis["changes"]
    quality = analysis["quality"]
    comparison = analysis["comparison"]
    plan = evidence["structured_plan"]
    record = pack["attestations"][0]
    finance = evidence["financial_values"]
    sizes = {
        row["cohort_id"]: row["cohort_size"]
        for row in evidence["observation_roots"]["usage"]
    }
    adopter_people = sum(sizes[cohort] for cohort in analysis["cohort_ids"])
    comparison_people = sum(sizes[cohort] for cohort in comparison["cohort_ids"])
    reasons = "".join(
        f"<li>{esc(_render_template(code, analysis))}</li>"
        for code in confidence["reason_codes"]
    )
    limitations = "".join(
        f"<li>{esc(item['text'])}</li>" for item in evidence["limitations"]
    )
    checks = report["checks"]
    passed = sum(1 for value in checks.values() if value)
    inputs = report["original_inputs"]
    matched = sum(1 for value in inputs.values() if value == "match")
    tolerance = plan["quality_guardrail_maximum_exception_rate_increase"] * 100
    measure = plan["quality_guardrail_measure"].replace("_", " ")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sample evidence pack for a CFO</title>
<style>{STYLE}</style>
</head>
<body>
<span class="sample">Sample. Synthetic data. Not a result from any organisation.</span>
<h1>AI assistant trial: evidence pack for finance review</h1>
<p class="sub">Service and claims request handling. {len(analysis['cohort_ids'])} adopter teams, {adopter_people} people.
{len(plan['baseline_periods'])} weeks before rollout compared with {len(plan['review_periods'])} weeks after
({esc(plan['baseline_periods'][0])} to {esc(plan['review_periods'][-1])}).</p>

<div class="verdict">
  <div class="grade"><span>Evidence confidence</span><b>{esc(confidence['grade'])}</b><span>of High, Moderate, Low, Insufficient</span></div>
  <div>
    <p><strong>{esc(evidence['authoritative_claims'][0]['text'])}</strong></p>
    <p><strong>Recommended action:</strong> {esc(_render_template(confidence['recommended_action_id'], analysis))}</p>
    <p><strong>Claim ceiling:</strong> {esc(_render_template(confidence['claim_ceiling_id'], analysis))}</p>
  </div>
</div>

<div class="tiles">
  <div class="tile"><div class="label">People using the assistant weekly</div>
    <div class="value">{_percent(baseline['usage']['active_user_rate'])} &rarr; {_percent(review['usage']['active_user_rate'])}</div>
    <div class="note">{changes['active_user_rate_percentage_points']:+.1f} points</div></div>
  <div class="tile"><div class="label">Median cycle time</div>
    <div class="value">{baseline['cycle_time']['median_cohort_period_cycle_time_hours']} h &rarr; {review['cycle_time']['median_cohort_period_cycle_time_hours']} h</div>
    <div class="note">{_signed(changes['cycle_time_percent'])} over {review['cycle_time']['completed_items']:,} completed items</div></div>
  <div class="tile"><div class="label">Quality: {esc(measure)}</div>
    <div class="value">{_percent(quality['baseline_exception_rate'])} &rarr; {_percent(quality['review_exception_rate'])}</div>
    <div class="note">{quality['exception_rate_change_percentage_points']:+.1f} points. Tolerance {tolerance:.0f} points. Held.</div></div>
  <div class="tile"><div class="label">Comparison teams, no rollout</div>
    <div class="value">{_signed(comparison['cycle_time_percent'])}</div>
    <div class="note">{len(comparison['cohort_ids'])} teams, {comparison_people} people. Usage stayed at {_percent(comparison['review_active_user_rate'])}.</div></div>
</div>

<div class="cols">
  <div>
    <h2>What this supports saying</h2>
    <ul class="yes">
      <li>Usage rose and cycle time fell over the same period.</li>
      <li>Quality did not get worse while cycle time fell.</li>
      <li>Teams without the rollout did not see the same fall.</li>
      <li>The evidence is strong enough to take to an expansion review.</li>
    </ul>
  </div>
  <div>
    <h2>What it does not support saying</h2>
    <ul class="no">
      <li>That the assistant caused the fall in cycle time.</li>
      <li>Any saving, return on investment or dollar benefit.</li>
      <li>That comparison teams are a controlled experiment. They were chosen, not randomly assigned.</li>
      <li>Anything about an individual. The pack holds team totals only, with no team under {evidence['privacy']['minimum_cohort_size']} people.</li>
    </ul>
  </div>
</div>

<div class="cols">
  <div>
    <h2>Why the grade is {esc(confidence['grade'])}</h2>
    <ul>{reasons}</ul>
  </div>
  <div>
    <h2>Money</h2>
    <table>
      <tr><td>Planning value</td><td>AUD {finance['aud']['amount']:,.0f} (USD {finance['usd']['amount']:,.0f}), supplied by the business.</td></tr>
      <tr><td>Status</td><td>Context only. Not verified by the system. Not used in any calculation or in the grade.</td></tr>
      <tr><td>Benefit reported</td><td>None. The pack reports no savings figure.</td></tr>
    </table>
  </div>
</div>

<div class="cols">
  <div>
    <h2>Finance sign-off</h2>
    <table>
      <tr><td>Role</td><td>{esc(record['reviewer_role'].replace('_', ' '))} ({esc(record['reviewer_reference'])})</td></tr>
      <tr><td>Decision</td><td><strong>{esc(record['decision'])}</strong>, {esc(record['reason_code'].replace('_', ' '))}</td></tr>
      <tr><td>Date</td><td>{esc(record['review_date'])}</td></tr>
      <tr><td>Bound to</td><td>The pack digest below. Any later change to the pack fails verification.</td></tr>
    </table>
  </div>
  <div>
    <h2>Independent check</h2>
    <table>
      <tr><td>Result</td><td><strong>PASS</strong>. {passed} of {len(checks)} checks passed. {matched} of {len(inputs)} original input files matched.</td></tr>
      <tr><td>How</td><td>One file verifier, version {esc(report['verifier_version'])}. It recomputes every figure and the grade from the team totals inside the pack. No model, no network.</td></tr>
      <tr><td>Who can run it</td><td>An auditor, without access to the source systems.</td></tr>
    </table>
  </div>
</div>

<h2>Limits stated in the pack</h2>
<ul class="limits">{limitations}</ul>

<p class="foot">Run <code>{esc(pack['run_id'])}</code>. Pack digest <code>{esc(pack['pack_digest'])}</code>.
Field rule registry {esc(evidence['field_rule_registry']['version'])}. Pack schema {esc(pack['schema_version'])}.
Built by <code>tools/build_cfo_sample.py</code> from <code>data/scenarios/quality_held_with_comparison</code>.
A reviewer record is a digest bound integrity record, not a legal signature.</p>
</body>
</html>
"""


def main() -> int:
    pack, report = build_pack()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(pack, report), encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
