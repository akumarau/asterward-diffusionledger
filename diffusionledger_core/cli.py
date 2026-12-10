"""Cli responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    AttestationError,
    DataValidationError,
    EvidenceError,
    IntegrityError,
    MAX_AGGREGATE_INPUT_BYTES,
    MAX_EVIDENCE_PACK_BYTES,
    MAX_PLAN_INPUT_BYTES,
    PrivacyViolation,
    REVIEW_REASON_CODES,
)
from .evidence import (
    build_evidence_pack,
)
from .integrity import (
    verify_pack_integrity,
)
from .jsonio import (
    _parse_json_snapshot,
    _read_input_snapshot,
)
from .inputs import (
    _parse_usage_rows,
    load_cycle_time_rows,
    load_usage_rows,
)
from .plan import (
    build_plan_template,
)
from .rendering import (
    render_html,
    render_markdown,
)
from .review import (
    attest_pack,
)
from .storage import (
    _atomic_publish_texts,
    _remove_stale_outputs,
    write_evidence_pack,
)
from .templates import (
    _render_template,
)
from .demo import run_demo
from .export_inspector import inspect_export, render_structure_report
from .handoff import analyse_handoff, export_adapter_handoff
from .intake import ADAPTERS, MAX_INTAKE_MAP_BYTES, convert_usage_export
from .handoff_protocol import HandoffError
from .model_adapter import ModelAdapter, ModelError, adapter_from_config


def _narrator(args: argparse.Namespace) -> str | ModelAdapter | None:
    config = getattr(args, "model_config", None)
    if config:
        if not args.approve_model_input:
            raise DataValidationError("approve the summary payload explicitly with --approve-model-input.")
        snapshot = _read_input_snapshot(Path(config), 64 * 1024, "model configuration")
        return adapter_from_config(_parse_json_snapshot(snapshot, "model configuration"))
    return getattr(args, "narrative_command", None)


def _analyse_command(args: argparse.Namespace) -> int:
    output_directory = Path(args.output)
    _remove_stale_outputs(
        (
            output_directory / "evidence_pack.json",
            output_directory / "evidence_pack.md",
        ),
        DataValidationError,
        "stale evidence outputs could not be removed.",
    )
    pack = build_evidence_pack(
        Path(args.usage),
        Path(args.cycle_time),
        Path(args.plan),
        narrative_command=_narrator(args),
        quality_path=Path(args.quality) if args.quality else None,
    )
    json_path, markdown_path = write_evidence_pack(
        pack,
        output_directory,
    )
    if getattr(args, "html", False):
        html_path = output_directory / "evidence_pack.html"
        _atomic_publish_texts(((html_path, render_html(pack)),))
        print(f"Evidence HTML: {html_path}")
    print(f"Evidence JSON: {json_path}")
    print(f"Evidence Markdown: {markdown_path}")
    print(f"Confidence: {pack['evidence']['analysis']['confidence']['grade']}")
    print(f"Narrative status: {pack['evidence']['narrative']['status']}")
    if pack["evidence"]["narrative"]["model_error"]:
        print(f"Narrative error: {pack['evidence']['narrative']['model_error']}")
    print(
        "Recommended action: "
        + _render_template(
            pack["evidence"]["analysis"]["confidence"]["recommended_action_id"],
            pack["evidence"]["analysis"],
        )
    )
    return 0


def _handoff_command(args: argparse.Namespace) -> int:
    result = analyse_handoff(Path(args.bundle), Path(args.output), _narrator(args))
    pack = result["pack"]
    if getattr(args, "html", False):
        html_path = Path(args.output) / "evidence_pack.html"
        _atomic_publish_texts(((html_path, render_html(pack, result.get("cost_context"))),))
        print(f"Evidence HTML: {html_path}")
    print(f"Producer: {result['producer']['id']} {result['producer']['version']}")
    print(f"Evidence JSON: {Path(args.output) / 'evidence_pack.json'}")
    if result["cost_context"] is None:
        print("Cost context: none supplied by this producer")
    else:
        print(f"Cost context JSON: {Path(args.output) / 'cost_context.json'}")
        print("Cost context authority: separate synthetic context, not a benefit claim")
    print(f"Confidence: {pack['evidence']['analysis']['confidence']['grade']}")
    print(f"Narrative status: {pack['evidence']['narrative']['status']}")
    return 0


def _convert_usage_command(args: argparse.Namespace) -> int:
    exports = [
        _read_input_snapshot(Path(path), MAX_AGGREGATE_INPUT_BYTES, "usage export")
        for path in args.export
    ]
    intake_map = _read_input_snapshot(Path(args.map), MAX_INTAKE_MAP_BYTES, "intake map")
    usage, report = convert_usage_export(args.producer, exports, intake_map)
    _parse_usage_rows(usage)
    publications = [(Path(args.output), usage.decode("utf-8"))]
    if args.report:
        publications.append((Path(args.report), json.dumps(report, indent=2, sort_keys=True) + "\n"))
    _atomic_publish_texts(tuple(publications))
    print(f"Usage aggregate: {args.output}")
    print(f"Rows written: {report['rows_written']}")
    for name, text in report["definitions"].items():
        print(f"{name}: {text}")
    for item in report.get("omitted_incomplete_weeks", []):
        print(f"Omitted incomplete week: {item['cohort_id']} {item['period']} ({item['days_present']} of 7 days)")
    if "week_mapping" in report:
        print(f"Week mapping: {report['week_mapping']}")
    return 0


def _inspect_export_command(args: argparse.Namespace) -> int:
    report = inspect_export(
        _read_input_snapshot(Path(args.export), MAX_AGGREGATE_INPUT_BYTES, "usage export"),
        withhold_names=args.withhold_names,
    )
    if args.output:
        _atomic_publish_texts(((Path(args.output), json.dumps(report, indent=2, sort_keys=True) + "\n"),))
    sys.stdout.write(render_structure_report(report))
    return 0


def _export_handoff_command(args: argparse.Namespace) -> int:
    directory = export_adapter_handoff(
        args.producer, args.fixture,
        _read_input_snapshot(Path(args.usage), MAX_AGGREGATE_INPUT_BYTES, "usage aggregate"),
        _read_input_snapshot(Path(args.cycle_time), MAX_AGGREGATE_INPUT_BYTES, "cycle time aggregate"),
        _read_input_snapshot(Path(args.plan), MAX_PLAN_INPUT_BYTES, "baseline plan"),
        Path(args.output),
    )
    print(f"Handoff bundle: {directory}")
    return 0


def _demo_command(args: argparse.Namespace) -> int:
    print(json.dumps(run_demo(Path(args.output)), sort_keys=True))
    return 0


def _model_options(parser: argparse.ArgumentParser) -> None:
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--narrative-command")
    options.add_argument("--model-config", help="Explicit command or HTTPS model configuration.")
    parser.add_argument("--approve-model-input", action="store_true", help="Approve only the eligible summary payload.")


def _attest_command(args: argparse.Namespace) -> int:
    output_path = Path(args.output)
    markdown_path = output_path.with_suffix(".md")
    try:
        source_and_output_differ = (
            Path(args.pack).resolve() != output_path.resolve()
        )
    except OSError as exc:
        raise AttestationError("attestation paths could not be resolved.") from exc
    if source_and_output_differ:
        _remove_stale_outputs(
            (output_path, markdown_path),
            AttestationError,
            "stale attestation outputs could not be removed.",
        )
    updated = attest_pack(
        Path(args.pack),
        args.reviewer_role,
        args.reviewer_reference,
        args.decision,
        args.review_date,
        args.reason_code,
    )
    try:
        _atomic_publish_texts(
            (
                (
                    output_path,
                    json.dumps(updated, indent=2, sort_keys=True) + "\n",
                ),
                (markdown_path, render_markdown(updated)),
            )
        )
    except EvidenceError as exc:
        raise AttestationError(
            "attested evidence outputs could not be rendered."
        ) from exc
    except OSError as exc:
        raise AttestationError(
            "attested evidence outputs could not be published."
        ) from exc
    print(f"Attested evidence JSON: {output_path}")
    print(f"Attested evidence Markdown: {markdown_path}")
    return 0


def _verify_command(args: argparse.Namespace) -> int:
    pack_path = Path(args.pack)
    snapshot = _read_input_snapshot(
        pack_path,
        MAX_EVIDENCE_PACK_BYTES,
        "evidence pack",
        IntegrityError,
    )
    pack = _parse_json_snapshot(
        snapshot,
        "evidence pack",
        IntegrityError,
    )
    checks = verify_pack_integrity(pack)
    print(
        "Pack schema: "
        + ("PASS" if checks["schema_valid"] else "FAIL")
    )
    print(
        "Evidence digest: "
        + ("PASS" if checks["evidence_digest_valid"] else "FAIL")
    )
    print(
        "Attestation digest: "
        + ("PASS" if checks["attestation_digest_valid"] else "FAIL")
    )
    print(
        "Run identifier: "
        + ("PASS" if checks["run_id_valid"] else "FAIL")
    )
    if not checks["overall_valid"]:
        raise IntegrityError("evidence pack integrity verification failed.")
    print("Overall integrity: PASS")
    return 0


def _prepare_plan_command(args: argparse.Namespace) -> int:
    base_periods = [p.strip() for p in args.baseline_periods.split(",") if p.strip()]
    rev_periods = [p.strip() for p in args.review_periods.split(",") if p.strip()]
    plan = build_plan_template(
        initiative_id=args.initiative_id,
        initiative_name=args.initiative_name,
        workflow=args.workflow,
        baseline_periods=base_periods,
        review_periods=rev_periods,
        as_of_date=args.as_of_date,
        data_classification=args.data_classification,
        minimum_completed_items_per_window=args.min_completed_items,
        aud_amount=args.aud_amount,
        usd_per_aud=args.usd_per_aud,
        intervention_description=args.intervention,
        confounder_description=args.confounder,
    )
    if args.usage:
        load_usage_rows(Path(args.usage))
    if args.cycle_time:
        load_cycle_time_rows(Path(args.cycle_time))
    output_path = Path(args.output)
    _atomic_publish_texts(
        ((output_path, json.dumps(plan, indent=2, sort_keys=True) + "\n"),)
    )
    print(f"Prepared schema 2.0 plan: {output_path}")
    return 0


def _render_html_command(args: argparse.Namespace) -> int:
    pack_path = Path(args.pack)
    snapshot = _read_input_snapshot(
        pack_path,
        MAX_EVIDENCE_PACK_BYTES,
        "evidence pack",
        IntegrityError,
    )
    pack = _parse_json_snapshot(
        snapshot,
        "evidence pack",
        IntegrityError,
    )
    checks = verify_pack_integrity(pack)
    if not checks["overall_valid"]:
        raise IntegrityError("evidence pack integrity verification failed before HTML rendering.")
    cost_context = None
    if getattr(args, "cost_context", None):
        cost_snap = _read_input_snapshot(
            Path(args.cost_context),
            1024 * 1024,
            "cost context",
            DataValidationError,
        )
        cost_context = _parse_json_snapshot(
            cost_snap,
            "cost context",
            DataValidationError,
        )
    output_path = Path(args.output)
    _atomic_publish_texts(((output_path, render_html(pack, cost_context)),))
    print(f"Executive HTML pack: {output_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Build privacy guarded evidence packs from aggregate exports."
        )
    )
    parser.add_argument("--version", action="version", version="diffusionledger 0.5.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyse_parser = subparsers.add_parser(
        "analyse",
        help="Analyse aggregate usage and cycle time evidence.",
    )
    analyse_parser.add_argument("--usage", required=True)
    analyse_parser.add_argument("--cycle-time", required=True)
    analyse_parser.add_argument("--plan", required=True)
    analyse_parser.add_argument(
        "--quality",
        help=(
            "Aggregate quality file. Required when the plan declares a "
            "quality measure, refused otherwise."
        ),
    )
    analyse_parser.add_argument("--output", required=True)
    analyse_parser.add_argument("--html", action="store_true", help="Also write an executive HTML review pack.")
    _model_options(analyse_parser)
    analyse_parser.set_defaults(handler=_analyse_command)

    attest_parser = subparsers.add_parser(
        "attest",
        help="Bind a human review decision to an evidence digest.",
    )
    attest_parser.add_argument("--pack", required=True)
    attest_parser.add_argument(
        "--reviewer-role",
        required=True,
        choices=(
            "business_owner",
            "finance_reviewer",
            "privacy_reviewer",
        ),
    )
    attest_parser.add_argument("--reviewer-reference", required=True)
    attest_parser.add_argument(
        "--decision",
        required=True,
        choices=("accept", "reject", "revise"),
    )
    attest_parser.add_argument(
        "--review-date",
        default=datetime.now(timezone.utc).date().isoformat(),
    )
    attest_parser.add_argument(
        "--reason-code",
        required=True,
        choices=tuple(sorted(REVIEW_REASON_CODES)),
    )
    attest_parser.add_argument("--output", required=True)
    attest_parser.set_defaults(handler=_attest_command)

    verify_parser = subparsers.add_parser(
        "verify",
        help="Verify evidence schema, semantics, and digest integrity.",
    )
    verify_parser.add_argument("--pack", required=True)
    verify_parser.set_defaults(handler=_verify_command)

    handoff_parser = subparsers.add_parser("analyse-handoff", help="Consume an approved synthetic aggregate_handoff.v1 bundle.")
    handoff_parser.add_argument("--bundle", required=True)
    handoff_parser.add_argument("--output", required=True)
    handoff_parser.add_argument("--html", action="store_true", help="Also write an executive HTML review pack.")
    _model_options(handoff_parser)
    handoff_parser.set_defaults(handler=_handoff_command)

    convert_parser = subparsers.add_parser(
        "convert-usage",
        help="Convert a vendor usage export into the usage aggregate input.",
    )
    convert_parser.add_argument("--producer", required=True, choices=sorted(ADAPTERS))
    convert_parser.add_argument("--export", required=True, action="append", help="Export file. Repeat for several files.")
    convert_parser.add_argument("--map", required=True, help="Intake map declaring which export groups become which cohorts.")
    convert_parser.add_argument("--output", required=True, help="Usage aggregate CSV to write.")
    convert_parser.add_argument("--report", help="Also write the conversion report as JSON.")
    convert_parser.set_defaults(handler=_convert_usage_command)

    inspect_parser = subparsers.add_parser(
        "inspect-export",
        help="Report the structure of a usage export: names, value kinds and date formats, never values.",
    )
    inspect_parser.add_argument("--export", required=True, help="Export file to inspect.")
    inspect_parser.add_argument("--output", help="Also write the structure report as JSON.")
    inspect_parser.add_argument(
        "--withhold-names", action="store_true",
        help="Leave out column and field names too. Use this when names could be data.",
    )
    inspect_parser.set_defaults(handler=_inspect_export_command)

    export_parser = subparsers.add_parser(
        "export-handoff",
        help="Publish converted usage as an approved synthetic aggregate_handoff.v1 bundle.",
    )
    export_parser.add_argument("--producer", required=True, choices=sorted(ADAPTERS))
    export_parser.add_argument("--fixture", required=True)
    export_parser.add_argument("--usage", required=True)
    export_parser.add_argument("--cycle-time", required=True)
    export_parser.add_argument("--plan", required=True)
    export_parser.add_argument("--output", required=True)
    export_parser.set_defaults(handler=_export_handoff_command)

    prepare_parser = subparsers.add_parser(
        "prepare-plan",
        help="Generate and validate a schema 2.0 baseline plan JSON and optionally precheck aggregate CSVs.",
    )
    prepare_parser.add_argument("--initiative-id", required=True)
    prepare_parser.add_argument("--initiative-name", required=True)
    prepare_parser.add_argument("--workflow", required=True)
    prepare_parser.add_argument("--baseline-periods", required=True, help="Comma-separated ISO weeks, e.g. 2026-W23,2026-W24")
    prepare_parser.add_argument("--review-periods", required=True, help="Comma-separated ISO weeks, e.g. 2026-W27,2026-W28")
    prepare_parser.add_argument("--as-of-date", default=datetime.now(timezone.utc).date().isoformat())
    prepare_parser.add_argument("--data-classification", default="customer_supplied_aggregate", choices=("synthetic", "customer_supplied_aggregate"))
    prepare_parser.add_argument("--min-completed-items", type=int, default=100)
    prepare_parser.add_argument("--aud-amount", type=float, default=100000.0)
    prepare_parser.add_argument("--usd-per-aud", type=float, default=0.65)
    prepare_parser.add_argument("--intervention", default="A structured workflow update started before the review window.")
    prepare_parser.add_argument("--confounder", default="Operational volume varied across cohorts during the review window.")
    prepare_parser.add_argument("--usage", default=None, help="Optional usage CSV to prevalidate.")
    prepare_parser.add_argument("--cycle-time", default=None, help="Optional cycle time CSV to prevalidate.")
    prepare_parser.add_argument("--output", required=True)
    prepare_parser.set_defaults(handler=_prepare_plan_command)

    html_parser = subparsers.add_parser(
        "render-html",
        help="Verify an evidence pack JSON and render a self-contained executive HTML review pack.",
    )
    html_parser.add_argument("--pack", required=True)
    html_parser.add_argument("--cost-context", default=None)
    html_parser.add_argument("--output", required=True)
    html_parser.set_defaults(handler=_render_html_command)

    demo_parser = subparsers.add_parser("demo", help="Run real bundled synthetic evidence and privacy refusal.")
    demo_parser.add_argument("--output", required=True)
    demo_parser.set_defaults(handler=_demo_command)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except PrivacyViolation as exc:
        print(f"Privacy refusal: {exc}", file=sys.stderr)
        return 2
    except DataValidationError as exc:
        print(f"Data validation failed: {exc}", file=sys.stderr)
        return 3
    except AttestationError as exc:
        print(f"Attestation failed: {exc}", file=sys.stderr)
        return 4
    except IntegrityError as exc:
        print(f"Integrity verification failed: {exc}", file=sys.stderr)
        return 5
    except (HandoffError, ModelError) as exc:
        print(f"Refused [{exc.code}]: {exc}", file=sys.stderr)
        return 3
