"""Storage responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    DataValidationError,
    EvidenceError,
)
from .rendering import (
    render_markdown,
)


def _stage_text(path: Path, content: str) -> Path:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as target:
            temporary_path = Path(target.name)
            target.write(content)
            target.flush()
            os.fsync(target.fileno())
    except (OSError, UnicodeError) as exc:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, UnicodeError):
            raise DataValidationError(
                "output text contains invalid Unicode."
            ) from exc
        raise
    return temporary_path


def _atomic_publish_texts(publications: Sequence[tuple[Path, str]]) -> None:
    staged: dict[Path, Path] = {}
    backups: dict[Path, Path] = {}
    published: set[Path] = set()
    existed: dict[Path, bool] = {}
    try:
        for path, _ in publications:
            path.parent.mkdir(parents=True, exist_ok=True)
        for path, content in publications:
            staged[path] = _stage_text(path, content)
            existed[path] = path.exists()
            if existed[path]:
                with tempfile.NamedTemporaryFile(
                    prefix=f".{path.name}.backup.",
                    suffix=".tmp",
                    dir=path.parent,
                    delete=False,
                ) as backup:
                    backup_path = Path(backup.name)
                backups[path] = backup_path
                shutil.copyfile(path, backup_path)
        for path, _ in publications:
            os.replace(staged[path], path)
            published.add(path)
    except OSError:
        for path in published:
            try:
                if path in backups:
                    os.replace(backups[path], path)
                    backups.pop(path, None)
                elif not existed.get(path, False):
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        for temporary_path in list(staged.values()) + list(backups.values()):
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass


def _remove_stale_outputs(
    paths: Sequence[Path],
    error_type: type[EvidenceError],
    message: str,
) -> None:
    try:
        for path in paths:
            path.unlink(missing_ok=True)
    except OSError as exc:
        raise error_type(message) from exc


def write_evidence_pack(
    pack: dict[str, Any],
    output_directory: Path,
) -> tuple[Path, Path]:
    json_path = output_directory / "evidence_pack.json"
    markdown_path = output_directory / "evidence_pack.md"
    _remove_stale_outputs(
        (json_path, markdown_path),
        DataValidationError,
        "stale evidence outputs could not be removed.",
    )
    try:
        json_content = json.dumps(pack, indent=2, sort_keys=True) + "\n"
        markdown_content = render_markdown(pack)
        _atomic_publish_texts(
            (
                (json_path, json_content),
                (markdown_path, markdown_content),
            )
        )
    except EvidenceError:
        _remove_stale_outputs(
            (json_path, markdown_path),
            DataValidationError,
            "partial evidence outputs could not be removed.",
        )
        raise
    except OSError as exc:
        _remove_stale_outputs(
            (json_path, markdown_path),
            DataValidationError,
            "partial evidence outputs could not be removed.",
        )
        raise DataValidationError(
            "evidence outputs could not be published."
        ) from exc
    return json_path, markdown_path
