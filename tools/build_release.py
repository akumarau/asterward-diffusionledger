"""Build standard distributions and self-contained demo archives.

Run in a build environment with the declared setuptools and wheel dependencies.
No dependency restore, registry publication or live model call is performed.
See docs/INSTALLATION.md and docs/MODULES.md.
"""

from __future__ import annotations

import argparse
import contextlib
from email.parser import Parser
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

PRODUCTS = {
    "asterward-relay": ("optimizer", "asterward_relay"),
    "diffusionledger": ("ledger", "diffusionledger_core"),
}


def wheel_record(path: Path) -> dict[str, object]:
    """Check metadata and resources instead of trusting a wheel filename."""
    with zipfile.ZipFile(path) as archive:
        metadata_names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(metadata_names) != 1:
            raise ValueError("Wheel must contain one metadata record.")
        text = archive.read(metadata_names[0]).decode("utf-8")
        headers = Parser().parsestr(text, headersonly=True)
        name, version = headers.get("Name"), headers.get("Version")
        if name not in PRODUCTS or not version:
            raise ValueError("Wheel distribution is not supported.")
        if any(line.startswith("Requires-Dist:") for line in text.splitlines()):
            raise ValueError("The deterministic runtime must not require external packages.")
        namespace = PRODUCTS[name][1]
        for resource in ("cohort_usage.csv", "cycle_time.csv", "baseline_plan.json", "fixture_catalog.json"):
            if namespace + "/resources/" + resource not in archive.namelist():
                raise ValueError("Wheel is missing a required resource.")
    return {
        "filename": path.name, "distribution": name, "version": version,
        "size_bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def demo_archive(root: Path, wheels: list[Path], output: Path, mode: str) -> Path:
    """Bundle verified wheels, one launcher and handover documents, without caches."""
    records = [wheel_record(path) for path in wheels]
    expected = set(PRODUCTS) if mode == "combined" else {next(name for name, pair in PRODUCTS.items() if pair[0] == mode)}
    if {record["distribution"] for record in records} != expected or len(records) != len(expected):
        raise ValueError("Demo mode and distributions do not match.")
    project_name = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    if project_name not in expected:
        raise ValueError("The documentation project is not part of the demo.")
    manifest = {
        "schema_version": "demo_release.v1", "demo_mode": mode, "wheels": records,
        "integrity_scope": "checksum_record_not_a_publisher_signature",
        "model_required": False, "data_classification": "synthetic",
    }
    with tempfile.TemporaryDirectory(prefix="agent-demo-release-") as directory:
        staging = Path(directory)
        for wheel in wheels:
            shutil.copyfile(wheel, staging / wheel.name)
        shutil.copyfile(root / "launchers" / "Start-Demo.ps1", staging / "Start-Demo.ps1")
        shutil.copyfile(root / "LICENSE", staging / "LICENSE")
        (staging / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        (staging / "README.md").write_text(
            "# Offline synthetic demo\n\n"
            "Python 3.11 or newer and Windows PowerShell are required.\n"
            "Run .\\Start-Demo.ps1 from this extracted folder.\n"
            "The launcher installs only the supplied wheels into .demo-env.\n"
            "It does not download Python, alter execution policy or use an LLM.\n"
            "If policy blocks scripts, follow your organization policy; the manual\n"
            "wheel instructions are in docs\\INSTALLATION.md.\n\n"
            "Synthetic costs are not savings. Evidence is descriptive, not causal.\n"
            "Checksums detect changed artifacts, not publisher identity.\n",
            encoding="ascii",
        )
        shutil.copytree(root / "docs", staging / "docs", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        references = [Path("CHANGELOG.md"), Path("agent"), Path(".github") / "agents"]
        if project_name == "asterward-relay":
            references += [Path(name) for name in (
                "SKILL.md", "AUDIT.md", "ORCHESTRATION.md", "CONTEXT.md",
                "MODELS.md", "BENCHMARKS.md",
            )]
        else:
            references += [Path("AGENTS.md"), Path("data") / "baseline_plan.json"]
        for name in references:
            source, destination = root / name, staging / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copyfile(source, destination)
        if mode == "combined":
            (staging / "docs" / "COMBINED_README.md").write_text(
                "# Combined demonstration\n\nBoth independent packages install into one isolated environment.\n"
                "The optimizer exports an approved synthetic bundle. Asterward Diffusion Ledger\n"
                "analyses the exact snapshots and verifies its unchanged evidence schema.\n"
                "Cost context remains separate from authoritative outcome evidence.\n",
                encoding="ascii",
            )
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(staging))
    return output


def skill_archive(root: Path, namespace: str, output: Path) -> None:
    """Keep the optional host bundle copyable without any personal tool folder."""
    required = [
        "README.md", "LICENSE", "CHANGELOG.md", "pyproject.toml", "MANIFEST.in",
        "agent", ".github/agents", "docs", "launchers", "tools", "tests", namespace,
    ]
    if namespace == "asterward_relay":
        required += ["SKILL.md", "AUDIT.md", "ORCHESTRATION.md", "CONTEXT.md", "MODELS.md", "BENCHMARKS.md"]
    else:
        required += ["AGENTS.md", "diffusionledger.py", "requirements.txt", "data", "golden", "assets"]
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in required:
            source = root / name
            if not source.exists():
                raise ValueError("Host bundle is missing a required package component.")
            for path in ([source] if source.is_file() else sorted(source.rglob("*"))):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                    archive.write(path, path.relative_to(root))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--other-wheel", type=Path, help="Also build a combined demo from an explicitly selected second wheel.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    name, version = project["name"], project["version"]
    if name not in PRODUCTS:
        raise ValueError("This release tool only supports the two agent packages.")
    mode, namespace = PRODUCTS[name]
    output = root / "dist"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agent-wheel-build-") as directory:
        subprocess.run(
            [sys.executable, "-m", "pip", "wheel", "--quiet", "--disable-pip-version-check",
             "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", directory, str(root)],
            check=True, cwd=root,
        )
        generated = list(Path(directory).glob("*.whl"))
        if len(generated) != 1:
            raise ValueError("Expected exactly one newly built wheel.")
        wheel = output / generated[0].name
        shutil.copyfile(generated[0], wheel)
    record = wheel_record(wheel)
    if record["distribution"] != name or record["version"] != version:
        raise ValueError("Build metadata does not match the declared project.")
    from setuptools.build_meta import build_sdist
    previous = Path.cwd()
    try:
        import os
        os.chdir(root)
        with contextlib.redirect_stdout(io.StringIO()):
            source_name = build_sdist(str(output))
    finally:
        os.chdir(previous)
    archive = demo_archive(root, [wheel], output / f"{name}-{version}-demo.zip", mode)
    host = output / f"{name}-{version}-host.zip"
    skill_archive(root, namespace, host)
    if args.other_wheel:
        other = args.other_wheel.resolve(strict=True)
        demo_archive(root, [wheel, other], output / f"combined-agents-{version}-demo.zip", "combined")
    print(json.dumps({
        "wheel": record, "source_archive": source_name,
        "demo_archive": archive.name, "host_archive": host.name,
        "live_model_calls": 0, "published": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
