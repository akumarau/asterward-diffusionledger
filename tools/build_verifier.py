"""Build the standalone evidence pack verifier as one runnable file.

Usage (from the repository root)::

    python tools/build_verifier.py

Writes ``dist/diffusionledger-verify-<version>.pyz``. The file holds only the
modules that verification imports, needs Python 3.11 or newer and nothing
else, and is byte for byte reproducible from the same source. An auditor runs
it with ``python -I diffusionledger-verify-<version>.pyz evidence_pack.json``.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "diffusionledger_core"
ENTRY_MODULE = "verifier"

# Imported inside narration only when an optional model adapter runs. That
# never happens during verification, so the network capable module stays out.
EXCLUDED_MODULES = frozenset({"model_adapter"})

PACKAGE_INIT = (
    '"""Verification subset of diffusionledger_core.\n\n'
    "Built by tools/build_verifier.py. It contains only the modules that\n"
    "evidence pack verification imports.\n"
    '"""\n'
)
MAIN = (
    "from diffusionledger_core.verifier import main\n\n"
    "raise SystemExit(main())\n"
)
SHEBANG = b"#!/usr/bin/env python3\n"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def _relative_imports(source: str) -> set[str]:
    """Names of sibling modules a source file imports, at any depth."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            if node.module:
                names.add(node.module.split(".")[0])
            else:
                names.update(alias.name for alias in node.names)
    return names


def verifier_modules(root: Path = ROOT) -> tuple[str, ...]:
    """The import closure of the verifier, without excluded modules."""
    package = root / PACKAGE
    pending = [ENTRY_MODULE]
    found: set[str] = set()
    while pending:
        name = pending.pop()
        if name in found or name in EXCLUDED_MODULES:
            continue
        path = package / f"{name}.py"
        if not path.is_file():
            raise ValueError(f"Verifier import {name!r} is not a package module.")
        found.add(name)
        pending.extend(_relative_imports(path.read_text(encoding="utf-8")))
    return tuple(sorted(found))


def _source_bytes(path: Path) -> bytes:
    # Normalise line endings so every platform builds identical bytes.
    return path.read_bytes().replace(b"\r\n", b"\n")


def build(output_directory: Path, root: Path = ROOT) -> dict[str, object]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    sys.path.insert(0, str(root))
    try:
        from diffusionledger_core.field_registry import (
            FIELD_RULE_REGISTRY_DIGEST,
            FIELD_RULE_REGISTRY_VERSION,
        )
        from diffusionledger_core.verifier import VERIFIER_VERSION
    finally:
        sys.path.remove(str(root))
    if VERIFIER_VERSION != version:
        raise ValueError("Verifier version does not match the project version.")

    files: dict[str, bytes] = {
        "__main__.py": MAIN.encode("utf-8"),
        f"{PACKAGE}/__init__.py": PACKAGE_INIT.encode("utf-8"),
    }
    for name in verifier_modules(root):
        files[f"{PACKAGE}/{name}.py"] = _source_bytes(root / PACKAGE / f"{name}.py")
    manifest = {
        "schema_version": "verifier_manifest.v1",
        "name": "diffusionledger-verify",
        "version": version,
        "field_rule_registry": {
            "version": FIELD_RULE_REGISTRY_VERSION,
            "digest": FIELD_RULE_REGISTRY_DIGEST,
        },
        "excluded_modules": sorted(EXCLUDED_MODULES),
        "files": {
            name: hashlib.sha256(content).hexdigest()
            for name, content in sorted(files.items())
        },
        "integrity_scope": "checksum_record_not_a_publisher_signature",
    }
    files["VERIFIER_MANIFEST.json"] = (
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            archive.writestr(info, content)
    payload = SHEBANG + buffer.getvalue()

    output_directory.mkdir(parents=True, exist_ok=True)
    output = output_directory / f"diffusionledger-verify-{version}.pyz"
    output.write_bytes(payload)
    return {
        "verifier": output.name,
        "version": version,
        "field_rule_registry_version": FIELD_RULE_REGISTRY_VERSION,
        "size_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "modules": list(verifier_modules(root)),
        "excluded_modules": sorted(EXCLUDED_MODULES),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output", type=Path, default=ROOT / "dist",
        help="Directory for the built file. Defaults to dist.",
    )
    args = parser.parse_args()
    print(json.dumps(build(args.output), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
