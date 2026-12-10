"""Narration responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Sequence
from .analysis import (
    _change_verb,
    _permitted_statement,
)
from .causal import (
    _find_causal_assertion,
)
from .contracts import (
    CONTRACT_VERSION,
    DataValidationError,
    MARKDOWN_CONTROL_PATTERN,
    MAX_NARRATOR_COMMAND_CHARS,
    MAX_NARRATOR_SENTENCE_ID_CHARS,
    MAX_NARRATOR_STDERR_BYTES,
    MAX_NARRATOR_STDIN_BYTES,
    MAX_NARRATOR_STDOUT_BYTES,
    NARRATOR_TIMEOUT_SECONDS,
    NUMBER_PATTERN,
    NarratorError,
    SYSTEM_TEMPLATE_SOURCE,
    TEMPLATE_REGISTRY_VERSION,
)
from .jsonio import (
    _DuplicateJsonField,
    _InvalidJsonValue,
    _decode_json_text,
)
from .templates import (
    NARRATOR_ID_ALIASES,
    _eligible_narrative_ids,
    _render_template,
)
from .validation import (
    _exact_object,
)

if TYPE_CHECKING:
    from .model_adapter import ModelAdapter

# Verification imports this module for template eligibility only. Process and
# model adapter code is therefore imported where a narrator actually runs, so
# the standalone verifier never loads it.

SELECTION_INSTRUCTION = (
    "Select eligible sentence IDs from the supplied approved summary. Return "
    "exactly one JSON object with one sentence_ids field. Its value must be a "
    "nonempty, bounded list of unique eligible string IDs. Do not add wording, "
    "numbers, explanation, extra fields or reviewer decisions."
)


def _approved_narrative_sentences(
    analysis: dict[str, Any],
) -> dict[str, str]:
    baseline_usage = analysis["baseline"]["usage"]
    review_usage = analysis["review"]["usage"]
    baseline_cycle = analysis["baseline"]["cycle_time"]
    review_cycle = analysis["review"]["cycle_time"]
    grade = analysis["confidence"]["grade"]

    if analysis["confidence"]["grade"] == "Insufficient" or not all(
        (
            baseline_usage,
            review_usage,
            baseline_cycle,
            review_cycle,
        )
    ):
        return {
            "insufficient": (
                "Configured evidence was insufficient for a comparative conclusion."
            ),
            "action": "The pack records unmet evidence thresholds for reviewer action.",
        }

    usage_sentence = (
        f"Aggregate active usage {_change_verb(analysis['changes']['active_user_rate_percent'])} from "
        f"{baseline_usage['active_user_rate'] * 100:.1f}% to "
        f"{review_usage['active_user_rate'] * 100:.1f}%."
    )
    cycle_sentence = (
        "Median cohort period cycle time "
        f"{_change_verb(analysis['changes']['cycle_time_percent'])} from "
        f"{baseline_cycle['median_cohort_period_cycle_time_hours']:.1f} hours to "
        f"{review_cycle['median_cohort_period_cycle_time_hours']:.1f} hours."
    )
    claim_sentence = (
        "These changes occurred together without evidence establishing causal attribution."
    )
    confidence_sentence = (
        f"Evidence confidence is {grade.lower()} under declared review thresholds."
    )
    return {
        "usage": usage_sentence,
        "cycle_time": cycle_sentence,
        "association": claim_sentence,
        "confidence": confidence_sentence,
        "action": analysis["confidence"]["recommended_action"],
    }


def _deterministic_narrative(
    analysis: dict[str, Any],
) -> str:
    sentences = _approved_narrative_sentences(analysis)
    default_order = (
        ("insufficient", "action")
        if "insufficient" in sentences
        else ("usage", "cycle_time", "association", "confidence")
    )
    return " ".join(sentences[key] for key in default_order)


def _approved_model_summary(
    analysis: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    return {
        "initiative_name": plan["initiative_name"],
        "decision_question": plan["decision_question"],
        "baseline": analysis["baseline"],
        "review": analysis["review"],
        "changes": analysis["changes"],
        "association": analysis["association"],
        "confidence": analysis["confidence"],
        "display_values": {
            "baseline_usage_percent": (
                f"{analysis['baseline']['usage']['active_user_rate'] * 100:.1f}%"
                if analysis["baseline"]["usage"]
                else "unavailable"
            ),
            "review_usage_percent": (
                f"{analysis['review']['usage']['active_user_rate'] * 100:.1f}%"
                if analysis["review"]["usage"]
                else "unavailable"
            ),
            "baseline_cycle_time_hours": (
                f"{analysis['baseline']['cycle_time']['median_cohort_period_cycle_time_hours']:.1f}"
                if analysis["baseline"]["cycle_time"]
                else "unavailable"
            ),
            "review_cycle_time_hours": (
                f"{analysis['review']['cycle_time']['median_cohort_period_cycle_time_hours']:.1f}"
                if analysis["review"]["cycle_time"]
                else "unavailable"
            ),
        },
        "approved_sentences": _approved_narrative_sentences(analysis),
        "permitted_claim": _permitted_statement(analysis),
        "causal_claim_permitted": False,
    }


def _guard_narrative(
    narrative: str,
    approved_summary: dict[str, Any],
) -> None:
    if MARKDOWN_CONTROL_PATTERN.search(narrative):
        raise DataValidationError(
            "optional narrative contains unsupported Markdown controls."
        )
    if len(narrative) > 1200:
        raise DataValidationError(
            "optional narrative exceeded the maximum accepted length."
        )
    match = _find_causal_assertion(narrative)
    if match:
        raise DataValidationError(
            f"optional narrative asserted causation using '{match}'."
        )

    approved_numbers = set(
        NUMBER_PATTERN.findall(
            json.dumps(approved_summary, sort_keys=True)
        )
    )
    narrative_numbers = set(NUMBER_PATTERN.findall(narrative))
    unsupported = sorted(narrative_numbers - approved_numbers)
    if unsupported:
        raise DataValidationError(
            "optional narrative introduced unsupported numbers: "
            + ", ".join(unsupported)
            + "."
        )


def _unquote_command_token(value: str) -> str:
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in {"'", '"'}
    ):
        return value[1:-1]
    return value


def _prepare_narrator_command(command: str) -> list[str]:
    if (
        not isinstance(command, str)
        or not command.strip()
        or len(command) > MAX_NARRATOR_COMMAND_CHARS
        or "\x00" in command
    ):
        raise NarratorError("narrator_command_invalid")
    try:
        parsed = shlex.split(command, posix=os.name != "nt")
    except ValueError as exc:
        raise NarratorError("narrator_command_invalid") from exc
    arguments = [_unquote_command_token(value) for value in parsed]
    if len(arguments) < 2 or any(not value or "\x00" in value for value in arguments):
        raise NarratorError("narrator_command_invalid")

    executable_name = arguments[0]
    executable_candidate = shutil.which(executable_name)
    if executable_candidate is None:
        candidate_path = Path(executable_name)
        if candidate_path.is_absolute():
            executable_candidate = str(candidate_path)
    try:
        executable = Path(executable_candidate or "").resolve(strict=True)
        allowed_executable = Path(sys.executable).resolve(strict=True)
        same_executable = executable.is_file() and os.path.samefile(
            executable,
            allowed_executable,
        )
    except OSError as exc:
        raise NarratorError("narrator_executable_not_allowed") from exc
    if not same_executable:
        raise NarratorError("narrator_executable_not_allowed")

    script_argument = arguments[1]
    if script_argument.startswith("-"):
        raise NarratorError("narrator_script_invalid")
    try:
        script = Path(script_argument).resolve(strict=True)
    except OSError as exc:
        raise NarratorError("narrator_script_invalid") from exc
    if not script.is_file() or script.suffix.lower() != ".py":
        raise NarratorError("narrator_script_invalid")

    arguments[0] = str(executable)
    arguments[1] = str(script)
    return arguments


def _minimal_narrator_environment(temporary_cwd: Path) -> dict[str, str]:
    environment = {
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONUTF8": "1",
        "TEMP": str(temporary_cwd),
        "TMP": str(temporary_cwd),
        "TMPDIR": str(temporary_cwd),
    }
    for name in ("SYSTEMDRIVE", "SYSTEMROOT", "WINDIR"):
        value = os.environ.get(name)
        if value:
            environment[name] = value
    return environment


def _run_bounded_narrator(
    arguments: Sequence[str],
    payload: bytes,
    temporary_cwd: Path,
) -> str:
    import subprocess

    if len(payload) > MAX_NARRATOR_STDIN_BYTES:
        raise NarratorError("narrator_input_limit")
    try:
        process = subprocess.Popen(
            list(arguments),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temporary_cwd,
            env=_minimal_narrator_environment(temporary_cwd),
            shell=False,
            bufsize=0,
        )
    except OSError as exc:
        raise NarratorError("narrator_launch_failed") from exc

    stdout_buffer = bytearray()
    stderr_buffer = bytearray()
    output_limit_reached = threading.Event()

    def drain(
        stream: Any,
        buffer: bytearray,
        maximum_bytes: int,
    ) -> None:
        try:
            while True:
                block = stream.read(8192)
                if not block:
                    break
                remaining = maximum_bytes - len(buffer)
                if remaining > 0:
                    buffer.extend(block[:remaining])
                if len(block) > remaining:
                    output_limit_reached.set()
                    try:
                        process.kill()
                    except OSError:
                        pass
        except (OSError, ValueError):
            return

    def write_stdin() -> None:
        try:
            if process.stdin is not None:
                process.stdin.write(payload)
                process.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            return

    stdout_thread = threading.Thread(
        target=drain,
        args=(process.stdout, stdout_buffer, MAX_NARRATOR_STDOUT_BYTES),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=drain,
        args=(process.stderr, stderr_buffer, MAX_NARRATOR_STDERR_BYTES),
        daemon=True,
    )
    stdin_thread = threading.Thread(target=write_stdin, daemon=True)
    stdout_thread.start()
    stderr_thread.start()
    stdin_thread.start()

    timed_out = False
    try:
        process.wait(timeout=NARRATOR_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            process.kill()
        except OSError:
            pass
        process.wait()
    stdin_thread.join(timeout=1)
    stdout_thread.join(timeout=1)
    stderr_thread.join(timeout=1)
    for stream in (process.stdin, process.stdout, process.stderr):
        try:
            if stream is not None:
                stream.close()
        except (OSError, ValueError):
            pass

    if timed_out:
        raise NarratorError("narrator_timeout")
    if output_limit_reached.is_set():
        raise NarratorError("narrator_output_limit")
    if process.returncode != 0:
        raise NarratorError("narrator_process_failed")
    try:
        return bytes(stdout_buffer).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise NarratorError("narrator_output_invalid_encoding") from exc


def _invoke_narrator(command: str, approved_summary: dict[str, Any]) -> str:
    arguments = _prepare_narrator_command(command)
    payload = json.dumps(
        approved_summary,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    try:
        with tempfile.TemporaryDirectory(
            prefix="diffusionledger-narrator-"
        ) as temporary_directory:
            return _run_bounded_narrator(
                arguments,
                payload,
                Path(temporary_directory),
            )
    except NarratorError:
        raise
    except OSError as exc:
        raise NarratorError("narrator_launch_failed") from exc


def _parse_narrator_selection(
    selection: Any, eligible: list[str]
) -> list[str]:
    if not _exact_object(selection, {"sentence_ids"}):
        raise NarratorError("narrator_selection_invalid")
    candidate = selection["sentence_ids"]
    if (
        not isinstance(candidate, list)
        or not candidate
        or len(candidate) > len(eligible)
        or any(
            not isinstance(item, str)
            or not item
            or len(item) > MAX_NARRATOR_SENTENCE_ID_CHARS
            for item in candidate
        )
    ):
        raise NarratorError("narrator_selection_invalid")
    if len(candidate) != len(set(candidate)):
        raise NarratorError("narrator_selection_invalid")
    selected: list[str] = []
    for item in candidate:
        identifier = NARRATOR_ID_ALIASES.get(item, item)
        if identifier not in eligible or identifier in selected:
            raise NarratorError("narrator_selection_invalid")
        selected.append(identifier)
    return selected


def build_narrative(
    analysis: dict[str, Any],
    plan: dict[str, Any],
    command: str | ModelAdapter | None,
) -> dict[str, Any]:
    del plan
    eligible = _eligible_narrative_ids(analysis)
    selected = eligible[:]
    mode = "deterministic"
    status = "model_not_requested"
    model_error = None
    if command:
        from .model_adapter import ModelError

        approved = {
            identifier: _render_template(identifier, analysis)
            for identifier in eligible
        }
        approved.update(
            {
                alias: approved[identifier]
                for alias, identifier in NARRATOR_ID_ALIASES.items()
                if identifier in eligible
            }
        )
        summary = {
            "contract_version": CONTRACT_VERSION,
            "eligible_sentence_ids": eligible,
            "approved_sentences": approved,
            "instruction": "select_ids_only",
        }
        try:
            if isinstance(command, str):
                response_text = _invoke_narrator(command, summary).strip()
                selection = _decode_json_text(response_text)
            else:
                selection = command.generate(summary, SELECTION_INSTRUCTION).value
            selected = _parse_narrator_selection(selection, eligible)
            mode = "optional_model"
            status = "model_output_accepted"
        except (
            NarratorError,
            ModelError,
            _DuplicateJsonField,
            _InvalidJsonValue,
            json.JSONDecodeError,
            RecursionError,
            TypeError,
            UnicodeError,
            ValueError,
            OverflowError,
        ) as exc:
            if isinstance(exc, NarratorError):
                code = exc.code
            elif isinstance(exc, ModelError):
                code = {
                    "model_timeout": "narrator_timeout",
                    "model_input_limit": "narrator_input_limit",
                    "model_output_limit": "narrator_output_limit",
                    "model_launch_failed": "narrator_launch_failed",
                    "model_process_failed": "narrator_process_failed",
                }.get(exc.code, "narrator_response_invalid")
            else:
                code = "narrator_response_invalid"
            status = "model_rejected_or_unavailable"
            model_error = code
    return {
        "mode": mode,
        "status": status,
        "sentence_ids": selected,
        "text": " ".join(_render_template(item, analysis) for item in selected),
        "source": SYSTEM_TEMPLATE_SOURCE,
        "registry_version": TEMPLATE_REGISTRY_VERSION,
        "model_error": model_error,
    }
