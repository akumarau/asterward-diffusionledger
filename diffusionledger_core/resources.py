"""Bundled synthetic resources, independent of the source checkout."""

from __future__ import annotations

from importlib.resources import files

from .handoff_protocol import decode


def resource_bytes(name: str) -> bytes:
    if name not in {
        "cohort_usage.csv", "cycle_time.csv", "baseline_plan.json",
        "refusal_usage.csv", "fixture_catalog.json", "cost_summary.json",
    }:
        raise ValueError("Unknown package resource.")
    return files("diffusionledger_core").joinpath("resources", name).read_bytes()


def resource_json(name: str) -> object:
    return decode(resource_bytes(name), 2 * 1024 * 1024)
