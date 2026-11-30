from __future__ import annotations

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from agency_engine.providers import (
    OpenAICompatibleAdapter,
    ProviderConfig,
    ProviderConfigurationError,
    ProviderRequestError,
)
from agency_engine.registry import AgentRegistry
from agency_engine.runtime import AgentInvocation

ROOT = __import__("pathlib").Path(__file__).resolve().parents[3]


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body
    def __enter__(self):
        return self
    def __exit__(self, *_args):
        return False
    def read(self, _limit=-1):
        return self.body


class ProviderContractTests(unittest.TestCase):
    def setUp(self):
        self.config = ProviderConfig(
            base_url="https://api.example.test/v1",
            model="test-model",
            api_key="test-secret-value",
        )
        registry = AgentRegistry.load(ROOT, expected_count=283)
        self.agent = registry.get("backend-architect")
        self.invocation = AgentInvocation(
            run_id="run-test",
            stage="worker",
            iteration=0,
            agent=self.agent,
            task="Design an API",
            original_request="Design an API",
            context={},
        )

    def test_provider_requires_complete_explicit_configuration(self):
        with self.assertRaisesRegex(ProviderConfigurationError, "AGENCY_MODEL_API_BASE"):
            ProviderConfig.from_env({})

    def test_provider_url_must_be_https_except_loopback(self):
        with self.assertRaisesRegex(ProviderConfigurationError, "HTTPS"):
            ProviderConfig("http://provider.example.test/v1", "m", "k")
        local = ProviderConfig("http://127.0.0.1:8080/v1", "m", "k")
        self.assertEqual(local.chat_completions_url, "http://127.0.0.1:8080/v1/chat/completions")

    def test_provider_url_rejects_embedded_credentials_and_query(self):
        with self.assertRaises(ProviderConfigurationError):
            ProviderConfig("https://user:pass@example.test/v1", "m", "k")
        with self.assertRaises(ProviderConfigurationError):
            ProviderConfig("https://example.test/v1?key=secret", "m", "k")

    def test_openai_compatible_adapter_validates_and_returns_json_result(self):
        body = json.dumps({
            "choices": [{"message": {"content": json.dumps({
                "output": "Contract design",
                "decision": "accept",
                "findings": [],
                "confidence": 0.9,
            })}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        }).encode()
        with patch("agency_engine.providers.urllib.request.urlopen", return_value=FakeResponse(body)) as mocked:
            response = OpenAICompatibleAdapter(self.config).invoke(self.invocation)
        self.assertEqual(response.output, "Contract design")
        self.assertEqual(response.metadata["usage"]["total_tokens"], 30)
        request = mocked.call_args.args[0]
        payload = json.loads(request.data.decode())
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertIn("Bearer test-secret-value", request.get_header("Authorization"))

    def test_http_errors_are_sanitized(self):
        error = urllib.error.HTTPError(
            "https://api.example.test/v1/chat/completions",
            429,
            "rate limited",
            hdrs=None,
            fp=io.BytesIO(b"provider error body must not leak"),
        )
        with patch("agency_engine.providers.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(ProviderRequestError, "HTTP 429") as caught:
                OpenAICompatibleAdapter(self.config).invoke(self.invocation)
        self.assertNotIn("provider error body", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
