import asyncio
import json
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from psa_support.mistral_client import MistralClient
from psa_support.models import Plan


class MistralBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.client = MistralClient("test-secret")

    def response(self, content='{"queries":["stone_pickaxe"]}', *, finish="stop", tools=None):
        return {"choices": [{"finish_reason": finish,
                             "message": {"content": content, "tool_calls": tools}}]}

    def test_structured_request_has_no_tools_and_validates_response(self):
        with patch.object(self.client, "_complete", return_value=self.response()) as complete:
            parsed = asyncio.run(self.client.parse(
                model="deepseek-v4-1-flash-1017", instructions="policy",
                input="untrusted question", text_format=Plan, max_output_tokens=900))
        self.assertEqual(parsed.output_parsed.queries, ["stone_pickaxe"])
        body, timeout = complete.call_args.args
        self.assertEqual(timeout, 150)
        self.assertEqual(body["tool_choice"], "none")
        self.assertNotIn("tools", body)
        self.assertEqual(body["messages"], [
            {"role": "system", "content": "policy"},
            {"role": "user", "content": "untrusted question"}])
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])

    def test_rejects_tool_calls_truncated_or_invalid_schema(self):
        for response in (self.response(tools=[{"id": "x"}]),
                         self.response(finish="length"),
                         self.response(content='{"queries":"wrong"}')):
            with self.subTest(response=response), patch.object(self.client, "_complete", return_value=response):
                with self.assertRaises(ValueError):
                    asyncio.run(self.client.parse(model="test", instructions="policy",
                                                  input="q", text_format=Plan))

    def test_http_error_does_not_expose_provider_body_or_key(self):
        error = urllib.error.HTTPError("https://api.mistral.ai", 402, "secret-in-body", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "HTTP 402") as raised:
                self.client._complete({"model": "test"}, 5)
        self.assertNotIn("test-secret", str(raised.exception))
        self.assertNotIn("secret-in-body", str(raised.exception))

    def test_transport_timeout_remains_retryable(self):
        error = urllib.error.URLError(TimeoutError("timed out"))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(TimeoutError):
                self.client._complete({"model": "test"}, 5)

    def test_transport_sends_key_only_in_authorization_header(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(self.response()).encode()
        with patch("urllib.request.urlopen", return_value=response) as send:
            self.client._complete({"model": "test"}, 5)
        request = send.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")
        self.assertNotIn("Authorization", request.headers)
        self.assertIn("Authorization", request.unredirected_hdrs)
        self.assertNotIn(b"test-secret", request.data)
