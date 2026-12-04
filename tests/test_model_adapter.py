"""Adapter conformance with fake transports. No live provider or paid model call."""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from diffusionledger_core.model_adapter import (
    CommandAdapter, ModelError, OpenAICompatibleAdapter, adapter_from_config,
)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class ModelAdapterTests(unittest.TestCase):
    def test_configuration_never_supplies_an_implicit_model(self):
        for config in ({}, {"kind": "command", "command": []}, {"kind": "openai_compatible", "model": ""}):
            with self.subTest(config=config), self.assertRaises(ModelError):
                adapter_from_config(config)

    def test_command_protocol_model_is_explicit_and_environment_is_minimal(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "reference_adapter.py"
            script.write_text(
                "import json,os,sys\n"
                "request=json.load(sys.stdin)\n"
                "assert 'MODEL_TEST_SECRET' not in os.environ\n"
                "assert request['schema_version']=='model_request.v1'\n"
                "print(json.dumps({'model_seen':request['model']}))\n"
            )
            with mock.patch.dict(os.environ, {"MODEL_TEST_SECRET": "must-not-cross-boundary"}):
                for model in ("configured-model-A", "configured-model-B"):
                    adapter = CommandAdapter(model, (sys.executable, str(script)))
                    result = adapter.generate({"synthetic": True}, "Return JSON.")
                    self.assertEqual({"model_seen": model}, result.value)
                    self.assertIsNone(result.usage["input_tokens"])

    def test_timeout_and_malformed_json_are_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "adapter.py"
            script.write_text("import time\ntime.sleep(2)\n")
            with self.assertRaises(ModelError) as result:
                CommandAdapter("any-model", (sys.executable, str(script)), 0.05).generate({}, "Return JSON.")
            self.assertEqual("model_timeout", result.exception.code)
            script.write_text("print('{\"x\":1,\"x\":2}')\n")
            with self.assertRaises(ModelError) as result:
                CommandAdapter("any-model", (sys.executable, str(script))).generate({}, "Return JSON.")
            self.assertEqual("model_response_invalid", result.exception.code)

    def test_output_is_bounded_and_stderr_is_not_disclosed(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "adapter.py"
            script.write_text("import sys\nsys.stderr.write('DO_NOT_DISCLOSE')\nprint('x'*100000)\n")
            with self.assertRaises(ModelError) as result:
                CommandAdapter("any-model", (sys.executable, str(script))).generate({}, "Return JSON.")
            self.assertEqual("model_output_limit", result.exception.code)
            self.assertNotIn("DO_NOT_DISCLOSE", str(result.exception))

    def test_http_protocol_has_explicit_model_and_no_implicit_tools(self):
        adapter = OpenAICompatibleAdapter("configured-model", "https://example.invalid/chat", "MODEL_TEST_KEY")
        envelope = {"choices": [{"message": {"content": '{"sentence_ids":["narrative.usage"]}'}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}
        opener = mock.Mock()
        opener.open.return_value = FakeResponse(json.dumps(envelope).encode())
        with mock.patch.dict(os.environ, {"MODEL_TEST_KEY": "synthetic-test-key"}), mock.patch(
            "diffusionledger_core.model_adapter.urllib.request.build_opener", return_value=opener,
        ):
            result = adapter.generate({"eligible": ["narrative.usage"]}, "Select IDs.")
        request = opener.open.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual("configured-model", body["model"])
        self.assertNotIn("tools", body)
        self.assertEqual({"sentence_ids": ["narrative.usage"]}, result.value)
        self.assertEqual({"input_tokens": 3, "output_tokens": 4}, result.usage)

    def test_provider_400_does_not_switch_or_disclose_response(self):
        adapter = OpenAICompatibleAdapter("unsupported", "https://example.invalid/chat", "MODEL_TEST_KEY")
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError(
            adapter.endpoint, 400, "The requested model is not supported", {}, io.BytesIO(b"DO_NOT_DISCLOSE"),
        )
        with mock.patch.dict(os.environ, {"MODEL_TEST_KEY": "synthetic-test-key"}), mock.patch(
            "diffusionledger_core.model_adapter.urllib.request.build_opener", return_value=opener,
        ), self.assertRaises(ModelError) as result:
            adapter.generate({}, "Return JSON.")
        self.assertEqual("model_provider_rejected", result.exception.code)
        self.assertNotIn("DO_NOT_DISCLOSE", str(result.exception))
        self.assertEqual(1, opener.open.call_count)

    def test_credentials_and_non_https_configuration_fail_before_network(self):
        for endpoint in ("http://example.invalid/chat", "https://user:password@example.invalid/chat", "https://example.invalid/chat?secret=value"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ModelError):
                OpenAICompatibleAdapter("model", endpoint, "MODEL_TEST_KEY").generate({}, "Return JSON.")
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(ModelError) as result:
            OpenAICompatibleAdapter("model", "https://example.invalid/chat", "MODEL_TEST_KEY").generate({}, "Return JSON.")
        self.assertEqual("model_credentials_missing", result.exception.code)

    def test_configuration_changes_change_the_approval_binding(self):
        first = OpenAICompatibleAdapter("model", "https://example.invalid/a", "MODEL_TEST_KEY")
        second = OpenAICompatibleAdapter("model", "https://example.invalid/b", "MODEL_TEST_KEY")
        self.assertNotEqual(first.binding(), second.binding())
        self.assertNotIn("api_key_env", first.binding())


if __name__ == "__main__":
    unittest.main()
