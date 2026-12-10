"""Rendering responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Sequence
from .contracts import (
    CONTRACT_VERSION,
)
from .templates import (
    _render_template,
)


def _markdown_escape(value: Any) -> str:
    literal = json.dumps(str(value), ensure_ascii=True)
    for control in "`#<>|*_[]":
        literal = literal.replace(control, f"\\u{ord(control):04x}")
    return f"`{literal}`"


def _money(currency: str, value: dict[str, Any]) -> str:
    return f"{currency.upper()} {value['amount']:,.2f}"


def render_markdown(pack: dict[str, Any]) -> str:
    evidence = pack["evidence"]
    analysis = evidence["analysis"]
    lines = [
        "# Asterward Diffusion Ledger Evidence Pack",
        "",
        f"**Contract:** `{CONTRACT_VERSION}`",
        f"**Run identifier:** `{pack['run_id']}`",
        f"**Pack digest:** `{pack['pack_digest']}`",
        f"**Status:** {evidence['status']}",
        "",
        "## Authoritative conclusion",
        "",
        evidence["authoritative_claims"][0]["text"],
        "",
        evidence["narrative"]["text"],
        "",
        f"**Confidence:** {analysis['confidence']['grade']}",
        f"**Recommended action:** {_render_template(analysis['confidence']['recommended_action_id'], analysis)}",
        "",
        "## Structured metrics",
        "",
        "```json",
        json.dumps(analysis, indent=2, sort_keys=True),
        "```",
        "",
        "## Customer-provided unverified context",
        "",
        "The following text is not a system conclusion, does not affect calculations, "
        "grades, template eligibility, or authoritative wording, and is not endorsed "
        "by reviewer attestation.",
        "Each value below is an ASCII JSON string literal rendered as inline code; "
        "escapes are literal and every value is customer_provided, unverified, and "
        "authoritative=false.",
        "",
    ]
    for item in evidence["customer_context"]["records"]:
        lines.append(f"* `{item['id']}`: {_markdown_escape(item['value'])}")
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"* {item['text']}" for item in evidence["limitations"])
    lines.extend(
        [
            "",
            "## Reviewer record",
            "",
            "Reviewer records bind the complete pack digest. They do not endorse "
            "customer-provided assertions and are not legal digital signatures.",
            "",
        ]
    )
    for record in pack.get("attestations", []):
        lines.append(
            f"* {record['reviewer_reference']}: {record['decision']} "
            f"({record['reason_code']}, {record['review_date']})"
        )
    return "\n".join(lines) + "\n"


def _html_escape_context_literal(value: Any) -> str:
    import html

    literal = json.dumps(str(value), ensure_ascii=True)
    for control in "`#<>|*_[]":
        literal = literal.replace(control, f"\\u{ord(control):04x}")
    return f"<code>{html.escape(literal)}</code>"


def render_html(
    pack: dict[str, Any],
    cost_context: dict[str, Any] | None = None,
) -> str:
    """Render a self-contained executive HTML review pack preserving schema 2.0 authority separation."""
    import html

    esc = html.escape
    evidence = pack["evidence"]
    analysis = evidence["analysis"]
    confidence = analysis["confidence"]
    claim = evidence["authoritative_claims"][0]
    narrative = evidence["narrative"]
    rec_action = _render_template(confidence["recommended_action_id"], analysis)
    grade = str(confidence["grade"])
    badge_color = {
        "High": "#047857",
        "Moderate": "#1d4ed8",
        "Low": "#b45309",
        "Insufficient": "#b91c1c",
    }.get(grade, "#374151")

    if analysis.get("comparative_metrics_suppressed"):
        metrics_html = (
            "<p class='notice'>Comparative window metrics are suppressed because "
            "configured sufficiency thresholds were not met.</p>"
        )
    else:
        b_usage = analysis["baseline"]["usage"]
        r_usage = analysis["review"]["usage"]
        b_cycle = analysis["baseline"]["cycle_time"]
        r_cycle = analysis["review"]["cycle_time"]
        changes = analysis["changes"]
        assoc = analysis["association"]
        metrics_html = (
            "<table>"
            "<thead><tr><th>Metric</th><th>Baseline Window</th><th>Review Window</th><th>Change / Association</th></tr></thead>"
            "<tbody>"
            f"<tr><td>Active User Rate</td><td>{esc(str(b_usage['active_user_rate']))}</td>"
            f"<td>{esc(str(r_usage['active_user_rate']))}</td>"
            f"<td>{esc(str(changes['active_user_rate_percent']))}% ({esc(str(changes['active_user_rate_percentage_points']))} pp)</td></tr>"
            f"<tr><td>Total Usage Events</td><td>{esc(str(b_usage['usage_events']))}</td>"
            f"<td>{esc(str(r_usage['usage_events']))}</td>"
            f"<td>Events per active user: {esc(str(b_usage['events_per_active_user']))} &rarr; {esc(str(r_usage['events_per_active_user']))}</td></tr>"
            f"<tr><td>Median Cycle Time (Hours)</td><td>{esc(str(b_cycle['median_cohort_period_cycle_time_hours']))}</td>"
            f"<td>{esc(str(r_cycle['median_cohort_period_cycle_time_hours']))}</td>"
            f"<td>{esc(str(changes['cycle_time_percent']))}%</td></tr>"
            f"<tr><td>Completed Items</td><td>{esc(str(b_cycle['completed_items']))}</td>"
            f"<td>{esc(str(r_cycle['completed_items']))}</td>"
            f"<td>r = {esc(str(assoc['exploratory_review_window_correlation']))}, directional consistency = {esc(str(assoc['directional_consistency']))}</td></tr>"
        )
        quality = analysis.get("quality")
        if quality is not None:
            measure = evidence["structured_plan"]["quality_guardrail_measure"]
            held = {True: "within tolerance", False: "beyond tolerance"}.get(
                quality["within_tolerance"], "not assessed"
            )
            metrics_html += (
                f"<tr><td>Quality Exception Rate (<code>{esc(str(measure))}</code>)</td>"
                f"<td>{esc(str(quality['baseline_exception_rate']))}</td>"
                f"<td>{esc(str(quality['review_exception_rate']))}</td>"
                f"<td>{esc(str(quality['exception_rate_change_percentage_points']))} pp, {esc(held)}</td></tr>"
            )
        comparison = analysis.get("comparison")
        if comparison is not None:
            metrics_html += (
                "<tr><td>Comparison Cohorts: Median Cycle Time (Hours)</td>"
                f"<td>{esc(str(comparison['baseline_median_cycle_time_hours']))}</td>"
                f"<td>{esc(str(comparison['review_median_cycle_time_hours']))}</td>"
                f"<td>{esc(str(comparison['cycle_time_percent']))}%, difference from adopters "
                f"{esc(str(comparison['difference_in_change_percentage_points']))} pp "
                "(descriptive, cohorts not randomly assigned)</td></tr>"
            )
        metrics_html += "</tbody></table>"

    cost_html = ""
    if isinstance(cost_context, dict):
        cov = cost_context.get("coverage", {})
        basis = cost_context.get("billing_basis", {})
        lims = ", ".join(str(x) for x in cost_context.get("limitations", []))
        rows_html = "".join(
            f"<tr><td>{esc(str(r.get('period')))}</td><td>{esc(str(r.get('cohort_id')))}</td>"
            f"<td>{esc(str(r.get('cost_units')))}</td><td>{esc(str(r.get('cost_status')))}</td></tr>"
            for r in cost_context.get("rows", [])
        )
        cost_html = (
            "<section class='card sidecar'>"
            "<h2>Contextual Optimizer Cost Sidecar (Non-Authoritative)</h2>"
            "<p class='notice'>Separate contextual accounting from Asterward Relay. "
            "Not a billing invoice, not causal evidence, and not a Asterward Diffusion Ledger finance input.</p>"
            f"<p><strong>Coverage:</strong> <code>{esc(str(cov.get('status')))}</code> | "
            f"<strong>Pricebook:</strong> <code>{esc(str(basis.get('id')))} ({esc(str(basis.get('price_kind')))})</code> | "
            f"<strong>Limitations:</strong> <code>{esc(lims)}</code></p>"
            "<table><thead><tr><th>Period</th><th>Cohort</th><th>Cost Units</th><th>Status</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table>"
            "</section>"
        )

    context_items = "".join(
        f"<li><code>{esc(str(item['id']))}</code> "
        f"(<code>source={esc(str(item['source']))}</code>, "
        f"<code>verification_status={esc(str(item['verification_status']))}</code>, "
        f"<code>authoritative={esc(str(item['authoritative']).lower())}</code>): "
        f"{_html_escape_context_literal(item['value'])}</li>"
        for item in evidence["customer_context"]["records"]
    )
    limitation_items = "".join(
        f"<li>{esc(str(item['text']))} <span class='meta'>[<code>{esc(str(item['template_id']))}</code>]</span></li>"
        for item in evidence["limitations"]
    )
    attest_rows = pack.get("attestations", [])
    if attest_rows:
        attest_items = "".join(
            f"<li><strong>{esc(str(rec['reviewer_reference']))}</strong> ({esc(str(rec['reviewer_role']))}): "
            f"<code>{esc(str(rec['decision']))}</code> &mdash; {esc(str(rec['reason_code']))} "
            f"on {esc(str(rec['review_date']))} "
            f"<span class='meta'>[evidence digest: <code>{esc(str(rec['evidence_digest'])[:16])}...</code>]</span></li>"
            for rec in attest_rows
        )
    else:
        attest_items = "<li>No reviewer attestation recorded yet. Run <code>diffusionledger attest</code> to bind a decision.</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Asterward Diffusion Ledger Executive Review Pack &mdash; {esc(str(pack['run_id']))}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; margin: 2rem auto; max-width: 980px; color: #111827; background: #f9fafb; line-height: 1.5; }}
  header {{ background: #111827; color: #f9fafb; padding: 1.5rem; border-radius: 8px; margin-bottom: 1.5rem; }}
  header h1 {{ margin: 0 0 0.5rem 0; font-size: 1.5rem; }}
  .badge {{ display: inline-block; padding: 0.25rem 0.75rem; border-radius: 999px; background: {badge_color}; color: #fff; font-weight: 600; font-size: 0.875rem; }}
  .card {{ background: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 1.25rem 1.5rem; margin-bottom: 1.25rem; }}
  .card.unverified {{ background: #fffbeb; border-color: #fde68a; }}
  .card.sidecar {{ background: #eff6ff; border-color: #bfdbfe; }}
  h2 {{ margin-top: 0; font-size: 1.15rem; color: #1f2937; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 0.75rem; font-size: 0.92rem; }}
  th, td {{ border: 1px solid #d1d5db; padding: 0.5rem 0.75rem; text-align: left; }}
  th {{ background: #f3f4f6; }}
  code {{ font-family: Consolas, monospace; font-size: 0.88em; background: #f3f4f6; padding: 0.1rem 0.3rem; border-radius: 4px; }}
  .meta {{ color: #6b7280; font-size: 0.82rem; }}
  .notice {{ color: #4b5563; font-size: 0.9rem; font-style: italic; }}
</style>
</head>
<body>
<header>
  <h1>Asterward Diffusion Ledger Executive Evidence Pack</h1>
  <div>
    <span class="badge">Confidence: {esc(grade)}</span>
    &nbsp; Contract: <code>{esc(CONTRACT_VERSION)}</code>
    &nbsp; Run ID: <code>{esc(str(pack['run_id']))}</code>
    &nbsp; Status: <code>{esc(str(evidence['status']))}</code>
  </div>
  <div style="margin-top:0.5rem;font-size:0.82rem;color:#d1d5db;">
    Pack Digest: <code>{esc(str(pack['pack_digest']))}</code> |
    Privacy Floor: <code>min_cohort_size={esc(str(evidence['privacy']['minimum_cohort_size']))} ({esc(str(evidence['privacy']['status']))})</code>
  </div>
</header>

<section class="card">
  <h2>Authoritative System Conclusion <span class="meta">[source: system_template | registry: {esc(str(claim['registry_version']))}]</span></h2>
  <p><strong>{esc(str(claim['text']))}</strong> <span class="meta">[<code>{esc(str(claim['template_id']))}</code>]</span></p>
  <p>{esc(str(narrative['text']))} <span class="meta">[narrative status: <code>{esc(str(narrative['status']))}</code>]</span></p>
  <p><strong>Recommended Action:</strong> {esc(rec_action)} <span class="meta">[<code>{esc(str(confidence['recommended_action_id']))}</code>]</span></p>
</section>

<section class="card">
  <h2>Deterministic Cohort &amp; Window Metrics</h2>
  {metrics_html}
</section>

{cost_html}

<section class="card">
  <h2>System Limitations <span class="meta">[source: system_template]</span></h2>
  <ul>{limitation_items}</ul>
</section>

<section class="card">
  <h2>Reviewer Integrity Records</h2>
  <p class="notice">Reviewer records bind the complete pack digest. They do not endorse customer-provided assertions and are not legal digital signatures.</p>
  <ul>{attest_items}</ul>
</section>

<section class="card unverified">
  <h2>Customer-Provided Unverified Context <span class="meta">[authoritative=false | customer_provided | unverified]</span></h2>
  <p class="notice">The following text is not a system conclusion, does not affect calculations, grades, template eligibility, or authoritative wording, and is not endorsed by reviewer attestation.</p>
  <ul>{context_items}</ul>
</section>
</body>
</html>
"""
