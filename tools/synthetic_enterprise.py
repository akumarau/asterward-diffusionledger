"""Seeded synthetic enterprise scenarios for Asterward Diffusion Ledger.

Every value this tool writes is synthetic. Published studies set only the
plausible range of two parameters; see ``CALIBRATION``. No study data, person
record, prompt or organisation export is read or reproduced.

Usage (from the repository root)::

    python tools/synthetic_enterprise.py generate
    python tools/synthetic_enterprise.py run

``generate`` rewrites ``data/scenarios`` from the fixed seed. ``run`` analyses
each scenario with the real pipeline and rewrites
``data/scenarios/results.json``. ``sweep`` repeats every scenario over many
seeds and rewrites ``data/scenarios/robustness.json``. All three commands are
deterministic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_ROOT = ROOT / "data" / "scenarios"
GENERATOR_VERSION = "1.3.0"
SEED = 20261210

BASELINE_PERIODS = [f"2026-W{week}" for week in range(15, 23)]
REVIEW_PERIODS = [f"2026-W{week}" for week in range(23, 31)]

# (cohort id, people, typical median cycle time in hours)
COHORTS = [
    ("service_desk_north", 38, 47.0),
    ("service_desk_south", 31, 45.0),
    ("claims_intake", 26, 49.0),
    ("claims_review", 22, 46.0),
    ("billing_support", 17, 44.0),
    ("field_scheduling", 14, 48.0),
]

# Extra cohorts, with no rollout, that the comparison scenarios add and
# declare as comparison cohorts. The six cohorts above stay adopters, so the
# adopter evidence has the same shape as in value_shown.
COMPARISON_COHORTS = [
    ("records_processing", 29, 46.0),
    ("payments_support", 24, 47.0),
    ("customer_callbacks", 19, 45.0),
]

# Parameter ranges and where each one comes from. "Design assumption" means
# no external source supports the value; it was chosen to exercise the
# pipeline under realistic noise.
CALIBRATION = [
    {
        "parameter": "favourable_cycle_time_effect",
        "value": "13% lower median cycle time at full review adoption",
        "basis": "published_range",
        "source": (
            "Brynjolfsson, Li and Raymond (2025), Generative AI at Work, "
            "Quarterly Journal of Economics 140(2): 15% more issues resolved "
            "per hour, converted as 1 - 1/1.15. Cui et al., Management "
            "Science, report 26% more completed tasks; the lower figure is "
            "used."
        ),
    },
    {
        "parameter": "null_effect_scenario",
        "value": "0% expected change in median cycle time",
        "basis": "published_range",
        "source": (
            "METR (2025) measured experienced developers 19% slower with AI "
            "tools. Zero sits inside the published range of -19% to +26%."
        ),
    },
    {
        "parameter": "adoption_curve",
        "value": "about 25% active at baseline, rising from 55% to 70% in review",
        "basis": "design_assumption",
        "source": "No external source. A staged rollout at the first review week.",
    },
    {
        "parameter": "step_adoption_curve",
        "value": "about 25% active at baseline, about 70% from the first review week",
        "basis": "design_assumption",
        "source": (
            "No external source. Used by step_then_flat and fading_step, where "
            "the whole effect arrives in the first review week."
        ),
    },
    {
        "parameter": "fading_effect",
        "value": "13% effect in the first review week, falling evenly to 0% by the last",
        "basis": "design_assumption",
        "source": "No external source. Used by fading_step only.",
    },
    {
        "parameter": "mixed_cohort_levels",
        "value": "typical cohort medians of 30, 38, 46, 54, 62 and 70 hours",
        "basis": "design_assumption",
        "source": (
            "No external source. Used by mixed_cohort_levels only. Other "
            "scenarios keep cohorts within 44 to 49 hours."
        ),
    },
    {
        "parameter": "quality_exception_rate",
        "value": (
            "8% of assessed items carry a quality exception. The worsened "
            "scenario rises to 15% in review. Declared tolerance is 3 points."
        ),
        "basis": "design_assumption",
        "source": (
            "No external source. Each assessed item is drawn independently, "
            "so window rates carry binomial noise."
        ),
    },
    {
        "parameter": "comparison_cohorts",
        "value": (
            "three further cohorts of 29, 24 and 19 people stay at about 25% "
            "active through review"
        ),
        "basis": "design_assumption",
        "source": (
            "No external source. Cohorts are assigned by declaration, not at "
            "random. In comparison_shares_improvement their cycle time falls "
            "by the same 13% without any rise in usage."
        ),
    },
    {
        "parameter": "shared_adopter_evidence",
        "value": (
            "quality_held_with_comparison, quality_worsened and "
            "comparison_shares_improvement reuse the adopter rows of "
            "value_shown"
        ),
        "basis": "design_assumption",
        "source": (
            "No external source. Sharing the rows isolates what the quality "
            "input and the comparison cohorts change in the grade."
        ),
    },
    {
        "parameter": "few_adopter_cohorts",
        "value": "the first three cohorts only, with 38, 31 and 26 people",
        "basis": "design_assumption",
        "source": (
            "No external source. Used by few_adopter_cohorts, "
            "few_cohorts_prior_trend and few_cohorts_no_effect, where each "
            "period has three observations instead of six."
        ),
    },
    {
        "parameter": "weekly_noise",
        "value": "3% standard deviation on cohort median cycle time",
        "basis": "design_assumption",
        "source": "No external source.",
    },
    {
        "parameter": "cohort_sizes_and_volumes",
        "value": "14 to 38 people, about 1.3 completed items per person per week",
        "basis": "design_assumption",
        "source": "No external source.",
    },
]

SCENARIOS = {
    "value_shown": {
        "purpose": "Usage rises and cycle time falls after a flat baseline.",
        "effect": 0.13,
        "baseline_drift": 0.0,
    },
    "no_effect": {
        "purpose": "Usage rises and cycle time does not move.",
        "effect": 0.0,
        "baseline_drift": 0.0,
    },
    "pre_existing_trend": {
        "purpose": (
            "Cycle time was already falling before rollout and keeps the "
            "same pace."
        ),
        "effect": 0.0,
        "baseline_drift": -0.012,
    },
    "sparse_evidence": {
        "purpose": "Review observations are missing and volumes are thin.",
        "effect": 0.13,
        "baseline_drift": 0.0,
        "drop_review_fraction": 0.3,
        "volume_scale": 0.25,
    },
    "undersized_cohort": {
        "purpose": "One cohort holds nine people, below the privacy floor.",
        "effect": 0.13,
        "baseline_drift": 0.0,
        "undersized": ("field_scheduling", 9),
    },
    "step_then_flat": {
        "purpose": "Cycle time steps down at rollout and then holds level.",
        "effect": 0.13,
        "baseline_drift": 0.0,
        "review_adoption": (0.70, 0.0),
    },
    "fading_step": {
        "purpose": (
            "Cycle time steps down at rollout, then climbs back to its "
            "starting level."
        ),
        "effect": 0.13,
        "baseline_drift": 0.0,
        "review_adoption": (0.70, 0.0),
        "effect_fade": True,
    },
    "mixed_cohort_levels": {
        "purpose": (
            "Cohorts start from very different cycle times and every cohort "
            "improves."
        ),
        "effect": 0.13,
        "baseline_drift": 0.0,
        "cohort_hours": (30.0, 38.0, 46.0, 54.0, 62.0, 70.0),
    },
    "quality_held_with_comparison": {
        "purpose": (
            "Adopter cycle time falls, quality holds and comparison cohorts "
            "do not move."
        ),
        "effect": 0.13,
        "baseline_drift": 0.0,
        "adopter_evidence_from": "value_shown",
        "quality": (0.08, 0.08),
        "comparison": COMPARISON_COHORTS,
    },
    "quality_worsened": {
        "purpose": "Cycle time falls while the quality exception rate rises.",
        "effect": 0.13,
        "baseline_drift": 0.0,
        "adopter_evidence_from": "value_shown",
        "quality": (0.08, 0.15),
    },
    "comparison_shares_improvement": {
        "purpose": (
            "Quality holds, but comparison cohorts improve as much as "
            "adopter cohorts without any rise in usage."
        ),
        "effect": 0.13,
        "baseline_drift": 0.0,
        "adopter_evidence_from": "value_shown",
        "quality": (0.08, 0.08),
        "comparison": COMPARISON_COHORTS,
        "comparison_shares_effect": True,
    },
}

SCENARIOS.update({
    "few_adopter_cohorts": {
        "purpose": (
            "Only three cohorts adopt. Usage rises and cycle time falls "
            "after a flat baseline."
        ),
        "effect": 0.13,
        "baseline_drift": 0.0,
        "adopter_cohort_count": 3,
    },
    "few_cohorts_prior_trend": {
        "purpose": (
            "Only three cohorts adopt. Cycle time was already falling "
            "before rollout and keeps the same pace."
        ),
        "effect": 0.0,
        "baseline_drift": -0.012,
        "adopter_cohort_count": 3,
    },
    "few_cohorts_no_effect": {
        "purpose": (
            "Only three cohorts adopt. Usage rises and cycle time does not "
            "move."
        ),
        "effect": 0.0,
        "baseline_drift": 0.0,
        "adopter_cohort_count": 3,
    },
})

QUALITY_MEASURE = "rework_rate"
QUALITY_TOLERANCE = 0.03


class _Rng:
    """Normal draws built only on ``random.random`` for stable output."""

    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)

    def uniform(self) -> float:
        return self._random.random()

    def normal(self, mean: float, deviation: float) -> float:
        first = max(self._random.random(), 1e-12)
        second = self._random.random()
        unit = math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)
        return mean + deviation * unit


def sweep_seed(name: str, index: int) -> int:
    """Seed of one sweep run. Scenarios sharing adopter evidence share it."""
    base = SCENARIOS[name].get("adopter_evidence_from", name)
    return _scenario_seed(f"{base}:sweep:{index}")


def _scenario_seed(name: str) -> int:
    digest = hashlib.sha256(f"{SEED}:{name}".encode("ascii")).hexdigest()
    return int(digest[:12], 16)


def _plan(name: str, spec: dict) -> dict:
    purpose = spec["purpose"]
    plan = _base_plan(name, purpose)
    if "quality" in spec:
        plan["quality_guardrail"] = {
            "available": True,
            "notes": f"Scenario purpose: {purpose}",
            "measure": QUALITY_MEASURE,
            "maximum_exception_rate_increase": QUALITY_TOLERANCE,
        }
    if "comparison" in spec:
        plan["cohort_roles"] = {
            "adopter": sorted(cohort_id for cohort_id, _, _ in COHORTS),
            "comparison": sorted(cohort_id for cohort_id, _, _ in spec["comparison"]),
        }
    return plan


def _base_plan(name: str, purpose: str) -> dict:
    return {
        "schema_version": "2.0",
        "initiative_id": f"DL-SYN-{name.upper().replace('_', '-')}",
        "initiative_name": f"Synthetic enterprise scenario {name}",
        "workflow": "Service and claims request handling",
        "data_classification": "synthetic",
        "as_of_date": "2026-08-31",
        "decision_question": "Should reviewers continue this workflow trial?",
        "baseline_periods": BASELINE_PERIODS,
        "review_periods": REVIEW_PERIODS,
        "measure": {
            "field": "median_cycle_time_hours",
            "label": "Median cycle time",
            "direction": "lower",
            "unit": "hours",
        },
        "thresholds": {
            "minimum_period_coverage_ratio": 0.9,
            "minimum_completed_items_per_window": 600,
            "minimum_directional_consistency": 0.75,
            "minimum_absolute_correlation": 0.5,
        },
        "interventions": [
            {
                "period": REVIEW_PERIODS[0],
                "description": "A staged assistant rollout started in the first review week.",
            }
        ],
        "known_confounders": [
            {
                "severity": "minor",
                "status": "documented",
                "description": "Request volume varied across cohorts during the review window.",
            }
        ],
        "owners": {
            "business_owner_role": "Synthetic operations manager",
            "finance_reviewer_role": "Synthetic finance reviewer",
        },
        "financial_context": {
            "status": "customer_supplied_synthetic_scenario",
            "aud": {
                "amount": 250000,
                "basis": "Synthetic annual planning value supplied for demonstration only.",
            },
            "usd": {
                "amount": 162500,
                "basis": "Synthetic annual planning value supplied for demonstration only.",
            },
            "exchange_rate": {
                "usd_per_aud": 0.65,
                "as_of_date": "2026-08-31",
                "source": "Synthetic demonstration input, not a current market rate.",
            },
        },
        "quality_guardrail": {
            "available": False,
            "notes": f"Scenario purpose: {purpose}",
        },
        "raw_retention_days": 0,
    }


def _build(
    name: str,
    spec: dict,
    seed: int | None = None,
) -> tuple[str, str, dict, str | None]:
    # A scenario may reuse another scenario's adopter evidence. Its six
    # adopter cohorts then carry exactly the rows of that scenario, so the
    # only difference between the two is the quality input and the comparison
    # cohorts. Those are drawn from their own streams.
    base = spec.get("adopter_evidence_from", name)
    suffix = "" if seed is None else f":{seed}"
    rng = _Rng(_scenario_seed(base) if seed is None else seed)
    quality_rng = _Rng(_scenario_seed(f"{name}:quality{suffix}"))
    comparison_rng = _Rng(_scenario_seed(f"{name}:comparison{suffix}"))
    quality_rates = spec.get("quality")
    comparison = {cohort_id for cohort_id, _, _ in spec.get("comparison", ())}
    adopters = COHORTS[: spec.get("adopter_cohort_count", len(COHORTS))]
    cohorts = adopters + list(spec.get("comparison", ()))
    main_rng = rng
    quality_lines = ["period,cohort_id,cohort_size,assessed_items,exception_items"]
    periods = BASELINE_PERIODS + REVIEW_PERIODS
    volume_scale = spec.get("volume_scale", 1.0)
    undersized = spec.get("undersized")
    # (rate in the first review week, rise by the last review week)
    adoption_start, adoption_rise = spec.get("review_adoption", (0.55, 0.15))
    cohort_hours = spec.get("cohort_hours")
    usage_lines = ["period,cohort_id,cohort_size,active_users,usage_events"]
    cycle_lines = ["period,cohort_id,cohort_size,completed_items,median_cycle_time_hours"]
    for index, period in enumerate(periods):
        in_review = index >= len(BASELINE_PERIODS)
        review_step = index - len(BASELINE_PERIODS)
        review_progress = review_step / (len(REVIEW_PERIODS) - 1)
        effect = spec["effect"]
        if in_review and spec.get("effect_fade"):
            effect *= 1.0 - review_progress
        for cohort_index, (cohort_id, people, base_hours) in enumerate(cohorts):
            if undersized and undersized[0] == cohort_id:
                people = undersized[1]
            if cohort_hours and cohort_index < len(cohort_hours):
                base_hours = cohort_hours[cohort_index]
            is_comparison = cohort_id in comparison
            rng = comparison_rng if is_comparison else main_rng
            if in_review and not is_comparison:
                target_rate = (
                    adoption_start
                    + adoption_rise * review_step / (len(REVIEW_PERIODS) - 1)
                )
            else:
                target_rate = 0.25
            rate = min(0.95, max(0.05, rng.normal(target_rate, 0.03)))
            active = max(1, min(people, round(people * rate)))
            events = max(active, round(active * rng.normal(3.6, 0.4)))
            usage_lines.append(f"{period},{cohort_id},{people},{active},{events}")

            adoption_gain = max(0.0, (active / people - 0.25) / 0.45) if in_review else 0.0
            if is_comparison:
                # Comparison cohorts had no rollout. Their cycle time moves
                # only when the scenario gives every cohort the same change.
                adoption_gain = (
                    1.0 if in_review and spec.get("comparison_shares_effect") else 0.0
                )
            expected = base_hours * (1.0 + spec["baseline_drift"] * index)
            expected *= 1.0 - effect * min(1.0, adoption_gain)
            hours = round(max(1.0, rng.normal(expected, 0.03 * base_hours)), 1)
            completed = max(1, round(people * 1.3 * volume_scale * rng.normal(1.0, 0.1)))
            dropped = (
                in_review
                and rng.uniform() < spec.get("drop_review_fraction", 0.0)
            )
            if not dropped:
                cycle_lines.append(
                    f"{period},{cohort_id},{people},{completed},{hours}"
                )
                if quality_rates and not is_comparison:
                    rate = quality_rates[1] if in_review else quality_rates[0]
                    exceptions = sum(
                        1 for _ in range(completed) if quality_rng.uniform() < rate
                    )
                    quality_lines.append(
                        f"{period},{cohort_id},{people},{completed},{exceptions}"
                    )
    return (
        "\n".join(usage_lines) + "\n",
        "\n".join(cycle_lines) + "\n",
        _plan(name, spec),
        "\n".join(quality_lines) + "\n" if quality_rates else None,
    )


def _canonical_json(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def scenario_files() -> dict[str, dict[str, str]]:
    """Return every generated file as text, keyed by scenario then filename."""
    files: dict[str, dict[str, str]] = {}
    for name, spec in SCENARIOS.items():
        usage, cycle, plan, quality = _build(name, spec)
        files[name] = {
            "usage.csv": usage,
            "cycle_time.csv": cycle,
            "plan.json": _canonical_json(plan),
        }
        if quality is not None:
            files[name]["quality.csv"] = quality
    return files


def manifest(files: dict[str, dict[str, str]]) -> dict:
    return {
        "schema_version": "synthetic_scenarios.v1",
        "data_classification": "synthetic",
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "calibration": CALIBRATION,
        "scenarios": {
            name: {
                "purpose": SCENARIOS[name]["purpose"],
                "sha256": {
                    filename: hashlib.sha256(text.encode("utf-8")).hexdigest()
                    for filename, text in sorted(content.items())
                },
            }
            for name, content in files.items()
        },
    }


def generate() -> None:
    files = scenario_files()
    for name, content in files.items():
        folder = SCENARIO_ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        for filename, text in content.items():
            (folder / filename).write_text(text, encoding="utf-8", newline="\n")
    (SCENARIO_ROOT / "manifest.json").write_text(
        _canonical_json(manifest(files)), encoding="utf-8", newline="\n"
    )


def analyse_scenario(name: str, output: Path) -> dict:
    """Run the real CLI on one scenario and summarise what it produced."""
    folder = SCENARIO_ROOT / name
    quality_path = folder / "quality.csv"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "diffusionledger.py"),
            "analyse",
            "--usage", str(folder / "usage.csv"),
            "--cycle-time", str(folder / "cycle_time.csv"),
            "--plan", str(folder / "plan.json"),
            *(["--quality", str(quality_path)] if quality_path.exists() else []),
            "--output", str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    pack_path = output / "evidence_pack.json"
    summary: dict = {"exit_code": completed.returncode}
    if completed.returncode != 0 or not pack_path.exists():
        summary["outcome"] = "refused"
        summary["evidence_pack_written"] = pack_path.exists()
        return summary
    verified = subprocess.run(
        [sys.executable, str(ROOT / "diffusionledger.py"), "verify", "--pack", str(pack_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    analysis = pack["evidence"]["analysis"]
    confidence = analysis["confidence"]
    summary.update(
        {
            "outcome": "evidence_pack",
            "grade": confidence["grade"],
            "reason_codes": confidence["reason_codes"],
            "recommended_action_id": confidence["recommended_action_id"],
            "comparative_metrics_suppressed": analysis["comparative_metrics_suppressed"],
            "changes": analysis.get("changes"),
            "directional_consistency": analysis.get("association", {}).get(
                "directional_consistency"
            ),
            "coverage_review_paired_ratio": analysis["coverage"]["review"]["paired_ratio"],
            "verify_exit_code": verified.returncode,
        }
    )
    quality = analysis.get("quality")
    if quality is not None:
        summary["quality"] = {
            "baseline_exception_rate": quality["baseline_exception_rate"],
            "review_exception_rate": quality["review_exception_rate"],
            "within_tolerance": quality["within_tolerance"],
        }
    comparison = analysis.get("comparison")
    if comparison is not None:
        summary["comparison"] = {
            "cycle_time_percent": comparison["cycle_time_percent"],
            "difference_in_change_percentage_points": comparison[
                "difference_in_change_percentage_points"
            ],
            "adopter_improvement_exceeds_twice_comparison": comparison[
                "adopter_improvement_exceeds_twice_comparison"
            ],
        }
    return summary


def run() -> dict:
    results: dict = {
        "schema_version": "synthetic_scenario_results.v1",
        "data_classification": "synthetic",
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "scenarios": {},
    }
    with tempfile.TemporaryDirectory() as temporary:
        for name in SCENARIOS:
            output = Path(temporary) / name
            results["scenarios"][name] = analyse_scenario(name, output)
            shutil.rmtree(output, ignore_errors=True)
    (SCENARIO_ROOT / "results.json").write_text(
        _canonical_json(results), encoding="utf-8", newline="\n"
    )
    return results


SWEEP_RUNS = 500


def sweep(runs: int = SWEEP_RUNS) -> dict:
    """Grade every scenario over ``runs`` independent seeds, in process."""
    sys.path.insert(0, str(ROOT))
    from diffusionledger_core.api import (
        EvidenceError,
        analyse_evidence,
        load_cycle_time_rows,
        load_plan,
        load_quality_rows,
        load_usage_rows,
    )

    report: dict = {
        "schema_version": "synthetic_scenario_robustness.v1",
        "data_classification": "synthetic",
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "runs_per_scenario": runs,
        "scenarios": {},
    }
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        for name, spec in SCENARIOS.items():
            counts: dict[str, int] = {}
            for index in range(runs):
                seed = sweep_seed(name, index)
                usage, cycle, plan, quality = _build(name, spec, seed)
                (folder / "usage.csv").write_text(usage, encoding="utf-8")
                (folder / "cycle_time.csv").write_text(cycle, encoding="utf-8")
                (folder / "plan.json").write_text(_canonical_json(plan), encoding="utf-8")
                if quality is not None:
                    (folder / "quality.csv").write_text(quality, encoding="utf-8")
                try:
                    analysis = analyse_evidence(
                        load_usage_rows(folder / "usage.csv"),
                        load_cycle_time_rows(folder / "cycle_time.csv"),
                        load_plan(folder / "plan.json"),
                        load_quality_rows(folder / "quality.csv")
                        if quality is not None
                        else None,
                    )
                    outcome = analysis["confidence"]["grade"]
                except EvidenceError:
                    outcome = "Refused"
                counts[outcome] = counts.get(outcome, 0) + 1
            report["scenarios"][name] = dict(sorted(counts.items()))
    (SCENARIO_ROOT / "robustness.json").write_text(
        _canonical_json(report), encoding="utf-8", newline="\n"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("generate", "run", "sweep"))
    arguments = parser.parse_args()
    if arguments.command == "generate":
        generate()
    elif arguments.command == "sweep":
        print(_canonical_json(sweep()), end="")
    else:
        print(_canonical_json(run()), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
