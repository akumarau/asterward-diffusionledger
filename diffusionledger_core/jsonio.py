"""Jsonio responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

from .contracts import DataValidationError, EvidenceError

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Sequence
from .contracts import (
    MAX_JSON_INTEGER_DIGITS,
    MAX_JSON_NESTING_DEPTH,
)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _read_input_snapshot(
    path: Path,
    maximum_bytes: int,
    subject: str,
    error_type: type[EvidenceError] = DataValidationError,
) -> bytes:
    try:
        with path.open("rb") as source:
            snapshot = source.read(maximum_bytes + 1)
    except FileNotFoundError as exc:
        raise error_type(f"{subject} file was not found.") from exc
    except (OSError, ValueError) as exc:
        raise error_type(f"{subject} file could not be read.") from exc
    if len(snapshot) > maximum_bytes:
        raise error_type(f"{subject} exceeds the accepted size limit.")
    return snapshot


class _DuplicateJsonField(ValueError):
    pass


class _InvalidJsonValue(ValueError):
    pass


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, child in pairs:
        if key in value:
            raise _DuplicateJsonField(key)
        value[key] = child
    return value


def _bounded_json_integer(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > MAX_JSON_INTEGER_DIGITS:
        raise _InvalidJsonValue
    return int(value)


def _reject_json_constant(value: str) -> None:
    raise _InvalidJsonValue


def _validate_json_structure(value: Any) -> None:
    pending = [(iter((value,)), 0)]
    while pending:
        children, depth = pending[-1]
        try:
            child = next(children)
        except StopIteration:
            pending.pop()
            continue
        if depth > MAX_JSON_NESTING_DEPTH:
            raise _InvalidJsonValue
        if isinstance(child, str):
            if any(0xD800 <= ord(character) <= 0xDFFF for character in child):
                raise _InvalidJsonValue
        elif isinstance(child, dict):
            pending.append((iter(child), depth + 1))
            pending.append((iter(child.values()), depth + 1))
        elif isinstance(child, list):
            pending.append((iter(child), depth + 1))


def _decode_json_text(text: str) -> Any:
    value = json.loads(
        text,
        object_pairs_hook=_unique_json_object,
        parse_int=_bounded_json_integer,
        parse_constant=_reject_json_constant,
    )
    _validate_json_structure(value)
    return value


def _parse_json_snapshot(
    snapshot: bytes,
    subject: str,
    error_type: type[EvidenceError] = DataValidationError,
) -> Any:
    try:
        text = snapshot.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise error_type(f"{subject} is not valid UTF-8.") from exc
    try:
        value = _decode_json_text(text)
    except _DuplicateJsonField as exc:
        raise error_type(f"{subject} contains duplicate object fields.") from exc
    except (
        json.JSONDecodeError,
        _InvalidJsonValue,
        RecursionError,
        UnicodeError,
    ) as exc:
        raise error_type(f"{subject} contains invalid JSON.") from exc
    return value
