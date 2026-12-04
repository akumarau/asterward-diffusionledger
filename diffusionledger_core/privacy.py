"""Privacy responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Sequence
from .causal import (
    _find_causal_assertion,
)
from .contracts import (
    DIRECT_IDENTIFIER_PATTERN,
    DataValidationError,
    EMAIL_PATTERN,
    PAYMENT_CARD_CANDIDATE_PATTERN,
    PROHIBITED_COLUMN_NAMES,
    PROMPT_CONTENT_PATTERN,
    PROMPT_INJECTION_PATTERN,
    PrivacyViolation,
)


def _contains_unicode_surrogate(value: Any) -> bool:
    pending = [value]
    while pending:
        child = pending.pop()
        if isinstance(child, str):
            if any(0xD800 <= ord(character) <= 0xDFFF for character in child):
                return True
        elif isinstance(child, dict):
            pending.extend(child.keys())
            pending.extend(child.values())
        elif isinstance(child, list):
            pending.extend(child)
    return False


def _prohibited_name(name: str) -> bool:
    snake_case = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name.strip()).lower()
    if snake_case in PROHIBITED_COLUMN_NAMES:
        return True
    tokens = set(re.split(r"[^a-z0-9]+", snake_case))
    sensitive_tokens = {
        "prompt",
        "email",
        "upn",
        "employee",
        "person",
        "staff",
        "user",
        "device",
        "alias",
        "message",
        "chat",
    }
    if tokens & sensitive_tokens:
        return True
    return re.search(
        r"(?:^|_)(?:prompt|message|chat|employee|person|staff|user)"
        r"(?:\d|_|$)",
        snake_case,
    ) is not None


def _iter_json_nodes(
    value: Any,
) -> Iterable[tuple[Any, tuple[str | int, ...]]]:
    yield value, ()
    if isinstance(value, dict):
        children: Any = iter(value.items())
    elif isinstance(value, list):
        children = enumerate(value)
    else:
        return
    pending: list[tuple[Any, tuple[str | int, ...]]] = [(children, ())]
    while pending:
        children, parent_location = pending[-1]
        try:
            part, child = next(children)
        except StopIteration:
            pending.pop()
            continue
        location = parent_location + (part,)
        yield child, location
        if isinstance(child, dict):
            pending.append((iter(child.items()), location))
        elif isinstance(child, list):
            pending.append((enumerate(child), location))


def _json_location(root: str, location: tuple[str | int, ...]) -> str:
    return root + "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}"
        for part in location
    )


def _scan_json_keys(value: Any, location: str = "plan") -> None:
    for child, child_location in _iter_json_nodes(value):
        if isinstance(child, dict):
            parent_location = _json_location(location, child_location)
            for key in child:
                if _prohibited_name(str(key)):
                    raise PrivacyViolation(
                        f"{parent_location} contains prohibited field '{key}'."
                    )


def _scan_json_values(value: Any, location: str = "plan") -> None:
    for child, child_location in _iter_json_nodes(value):
        if isinstance(child, str):
            _reject_sensitive_text(
                child,
                _json_location(location, child_location),
            )


def _scan_plan_causal_claims(
    value: Any,
    location: tuple[str | int, ...] = (),
) -> None:
    for child, child_location in _iter_json_nodes(value):
        child_location = location + child_location
        if not isinstance(child, str):
            continue
        is_confounder_description = (
            len(child_location) == 3
            and child_location[0] == "known_confounders"
            and isinstance(child_location[1], int)
            and child_location[2] == "description"
        )
        if not is_confounder_description:
            label = "baseline plan." + ".".join(
                str(part) for part in child_location
            )
            _reject_causal_assertion(child, label)


def _passes_luhn_check(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for index, character in enumerate(digits):
        number = int(character)
        if index % 2 == parity:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def _contains_payment_card(text: str) -> bool:
    for match in PAYMENT_CARD_CANDIDATE_PATTERN.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19 and _passes_luhn_check(digits):
            return True
    return False


def _reject_causal_assertion(value: Any, location: str) -> None:
    if value is None:
        return
    text = str(value)
    match = _find_causal_assertion(text)
    if match:
        raise DataValidationError(
            f"{location} asserts causation using '{match}'."
        )


def _reject_sensitive_text(value: Any, location: str) -> None:
    if value is None:
        return
    text = str(value)
    scan_text = re.sub(r"[_-]+", " ", text)
    if len(text) > 500:
        raise PrivacyViolation(
            f"{location} exceeds the accepted governance text length."
        )
    patterns = (
        (EMAIL_PATTERN, "email address"),
        (DIRECT_IDENTIFIER_PATTERN, "direct person identifier"),
        (PROMPT_CONTENT_PATTERN, "prompt or message content"),
        (PROMPT_INJECTION_PATTERN, "prompt or message content"),
    )
    for pattern, label in patterns:
        if pattern.search(scan_text):
            raise PrivacyViolation(
                f"{location} contains a prohibited {label}."
            )
    if _contains_payment_card(text):
        raise PrivacyViolation(
            f"{location} contains a prohibited payment card pattern."
        )


def _validate_plan_claims(plan: dict[str, Any]) -> None:
    # Confounder descriptions alone may record causal context for reviewer scrutiny.
    _scan_plan_causal_claims(plan)
