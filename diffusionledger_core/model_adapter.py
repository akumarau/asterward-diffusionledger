"""Optional bounded model transport, vendored identically in both packages.

This is a protocol adapter, not an endorsement of every provider or model.
See docs/MODULES.md. Credentials and raw provider failures are never reported.
"""

from __future__ import annotations

import json
import hashlib
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

MAX_BYTES = 64 * 1024
MAX_HTTP_BYTES = 256 * 1024


class ModelError(ValueError):
    """A safe, stable adapter failure, with no provider response contents."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ModelResult:
    value: object
    usage: dict[str, int | None]


class ModelAdapter(Protocol):
    model: str
    kind: str

    def generate(self, payload: dict[str, object], instruction: str) -> ModelResult:
        """Return an untrusted candidate for the caller's domain validator."""

    def binding(self) -> dict[str, object]:
        """Expose only a digest of trusted configuration, never credentials."""


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ModelError("model_response_invalid")
        result[key] = value
    return result


def _constant(_: str) -> object:
    raise ModelError("model_response_invalid")


def _integer(value: str) -> int:
    if len(value.lstrip("-")) > 256:
        raise ModelError("model_response_invalid")
    return int(value)


def _decode(data: bytes, maximum: int = MAX_BYTES) -> object:
    if len(data) > maximum:
        raise ModelError("model_output_limit")
    try:
        value = json.loads(
            data.decode("utf-8"), object_pairs_hook=_object,
            parse_constant=_constant, parse_int=_integer,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        if isinstance(exc, ModelError):
            raise
        raise ModelError("model_response_invalid") from exc
    pending: list[tuple[object, int]] = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 128 or (isinstance(item, float) and not math.isfinite(item)):
            raise ModelError("model_response_invalid")
        if isinstance(item, dict):
            pending.extend((key, depth + 1) for key in item)
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeError as exc:
                raise ModelError("model_response_invalid") from exc
    return value


def _encode(value: object) -> bytes:
    try:
        data = json.dumps(
            value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ModelError("model_input_invalid") from exc
    if len(data) > MAX_BYTES:
        raise ModelError("model_input_limit")
    return data


def _settings(model: object, timeout: object, output_tokens: object) -> tuple[str, float, int]:
    if (
        not isinstance(model, str) or not model.strip() or len(model) > 128
        or model != model.strip() or any(ord(c) < 32 for c in model)
        or type(timeout) not in (int, float) or not 0 < timeout <= 45
        or type(output_tokens) is not int or not 1 <= output_tokens <= 4096
    ):
        raise ModelError("model_configuration_invalid")
    return model, float(timeout), output_tokens


@dataclass(frozen=True)
class CommandAdapter:
    """Run explicitly trusted Python adapter code, never a model-produced command."""

    model: str
    command: tuple[str, ...]
    timeout_seconds: float = 45
    max_output_tokens: int = 2048
    kind: str = "command"

    def binding(self) -> dict[str, object]:
        configuration = {
            "kind": self.kind, "model": self.model, "command": list(self.command),
            "timeout_seconds": self.timeout_seconds, "max_output_tokens": self.max_output_tokens,
        }
        return {
            "kind": self.kind, "model": self.model,
            "configuration_digest": hashlib.sha256(_encode(configuration)).hexdigest(),
        }

    def generate(self, payload: dict[str, object], instruction: str) -> ModelResult:
        _settings(self.model, self.timeout_seconds, self.max_output_tokens)
        if (
            not 2 <= len(self.command) <= 16
            or any(not isinstance(s, str) or not s or "\x00" in s or len(s) > 4096 for s in self.command)
            or self.command[1].startswith("-")
        ):
            raise ModelError("model_configuration_invalid")
        candidate = shutil.which(self.command[0]) or self.command[0]
        try:
            executable = Path(candidate).resolve(strict=True)
            if not os.path.samefile(executable, Path(sys.executable).resolve(strict=True)):
                raise ModelError("model_executable_not_allowed")
            script = Path(self.command[1]).resolve(strict=True)
            if not script.is_file() or script.suffix.lower() != ".py":
                raise ModelError("model_script_invalid")
        except OSError as exc:
            raise ModelError("model_script_invalid") from exc
        data = _encode({
            "schema_version": "model_request.v1", "model": self.model,
            "instruction": instruction, "input": payload,
        })
        with tempfile.TemporaryDirectory(prefix="agent-model-") as directory:
            environment = {
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1", "PYTHONHASHSEED": "0",
                "TEMP": directory, "TMP": directory, "TMPDIR": directory,
            }
            for name in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR"):
                if name in os.environ:
                    environment[name] = os.environ[name]
            try:
                process = subprocess.Popen(
                    [str(executable), str(script), *self.command[2:]],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    cwd=directory, env=environment, shell=False, bufsize=0,
                )
            except OSError as exc:
                raise ModelError("model_launch_failed") from exc
            buffers = [bytearray(), bytearray()]
            exceeded = threading.Event()
            io_failed = threading.Event()

            def drain(stream, buffer: bytearray) -> None:
                try:
                    while block := stream.read(8192):
                        remaining = MAX_BYTES - len(buffer)
                        buffer.extend(block[:max(remaining, 0)])
                        if len(block) > remaining:
                            exceeded.set()
                            try:
                                process.kill()
                            except OSError:
                                io_failed.set()
                except (OSError, ValueError):
                    io_failed.set()

            def send() -> None:
                try:
                    if process.stdin is not None:
                        process.stdin.write(data)
                        process.stdin.close()
                except (BrokenPipeError, OSError, ValueError):
                    io_failed.set()

            readers = [
                threading.Thread(target=drain, args=(process.stdout, buffers[0]), daemon=True),
                threading.Thread(target=drain, args=(process.stderr, buffers[1]), daemon=True),
                threading.Thread(target=send, daemon=True),
            ]
            for worker in readers:
                worker.start()
            timed_out = False
            try:
                process.wait(timeout=self.timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                process.kill()
                process.wait()
            finally:
                for worker in readers:
                    worker.join(timeout=1)
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()
            if timed_out:
                raise ModelError("model_timeout")
            if exceeded.is_set():
                raise ModelError("model_output_limit")
            if process.returncode != 0:
                raise ModelError("model_process_failed")
            if io_failed.is_set():
                raise ModelError("model_stream_failed")
            return ModelResult(
                _decode(bytes(buffers[0])),
                {"input_tokens": None, "output_tokens": None},
            )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Authorization must not follow a redirect to another endpoint.
        return None


@dataclass(frozen=True)
class OpenAICompatibleAdapter:
    """Explicit HTTPS chat-completions transport; live compatibility is separate."""

    model: str
    endpoint: str
    api_key_env: str
    timeout_seconds: float = 45
    max_output_tokens: int = 2048
    kind: str = "openai_compatible"

    def binding(self) -> dict[str, object]:
        configuration = {
            "kind": self.kind, "model": self.model, "endpoint": self.endpoint,
            "api_key_env": self.api_key_env,
            "timeout_seconds": self.timeout_seconds, "max_output_tokens": self.max_output_tokens,
        }
        return {
            "kind": self.kind, "model": self.model,
            "configuration_digest": hashlib.sha256(_encode(configuration)).hexdigest(),
        }

    def generate(self, payload: dict[str, object], instruction: str) -> ModelResult:
        _settings(self.model, self.timeout_seconds, self.max_output_tokens)
        try:
            url = urllib.parse.urlsplit(self.endpoint)
        except ValueError as exc:
            raise ModelError("model_configuration_invalid") from exc
        if (
            url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.hostname.lower() in ("localhost", "127.0.0.1", "::1")
            or re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", self.api_key_env) is None
        ):
            raise ModelError("model_configuration_invalid")
        key = os.environ.get(self.api_key_env)
        if not key or "\r" in key or "\n" in key:
            raise ModelError("model_credentials_missing")
        payload_text = _encode(payload).decode("utf-8")
        data = _encode({
            "model": self.model,
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": payload_text},
            ],
            "max_tokens": self.max_output_tokens,
        })
        request = urllib.request.Request(
            self.endpoint, data=data, method="POST",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=self.timeout_seconds) as response:
                body = response.read(MAX_HTTP_BYTES + 1)
        except urllib.error.HTTPError as exc:
            code = "model_provider_rejected"
            if exc.code in (401, 403):
                code = "model_permission_denied"
            elif exc.code == 404:
                code = "model_unavailable"
            elif exc.code == 429:
                code = "model_rate_limited"
            elif exc.code >= 500:
                code = "model_provider_unavailable"
            raise ModelError(code) from exc
        except (socket.timeout, TimeoutError) as exc:
            raise ModelError("model_timeout") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise ModelError("model_connection_failed") from exc
        envelope = _decode(body, MAX_HTTP_BYTES)
        if not isinstance(envelope, dict) or not isinstance(envelope.get("choices"), list):
            raise ModelError("model_response_invalid")
        choices = envelope["choices"]
        if len(choices) != 1 or not isinstance(choices[0], dict):
            raise ModelError("model_response_invalid")
        message = choices[0].get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ModelError("model_response_invalid")
        content = message["content"]
        raw_usage = envelope.get("usage")
        usage: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
        if isinstance(raw_usage, dict):
            for original, target in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens")):
                value = raw_usage.get(original)
                if type(value) is int and 0 <= value <= 9_223_372_036_854_775_807:
                    usage[target] = value
        return ModelResult(_decode(content.encode("utf-8")), usage)


def adapter_from_config(value: object) -> ModelAdapter:
    """Require an explicit model and endpoint/script; never select a default model."""
    if not isinstance(value, dict):
        raise ModelError("model_configuration_invalid")
    kind = value.get("kind")
    common = {"kind", "model", "timeout_seconds", "max_output_tokens"}
    if kind == "command" and set(value) == common | {"command"}:
        command = value["command"]
        if not isinstance(command, list) or any(not isinstance(s, str) for s in command):
            raise ModelError("model_configuration_invalid")
        model, timeout, output = _settings(value["model"], value["timeout_seconds"], value["max_output_tokens"])
        return CommandAdapter(model, tuple(command), timeout, output)
    if kind == "openai_compatible" and set(value) == common | {"endpoint", "api_key_env"}:
        if not isinstance(value["endpoint"], str) or not isinstance(value["api_key_env"], str):
            raise ModelError("model_configuration_invalid")
        model, timeout, output = _settings(value["model"], value["timeout_seconds"], value["max_output_tokens"])
        return OpenAICompatibleAdapter(model, value["endpoint"], value["api_key_env"], timeout, output)
    raise ModelError("model_configuration_invalid")
