import asyncio
import io
import json
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from psa_support.config import Config, FallbackConfig
from psa_support.fallback_client import ChatCompletionsClient, FallbackClient, with_fallback
from psa_support.models import Plan

OK = {"choices": [{"finish_reason": "stop", "message": {"content": '{"queries":["a"]}'}}]}


def http_response(payload):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    return resp


class Primary:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []
        self.responses = self

    async def parse(self, **kw):
        self.calls.append(kw)
        if self.exc:
            raise self.exc
        return SimpleNamespace(output_parsed="primary")


class ChatCompletionsTests(unittest.TestCase):
    def client(self):
        return ChatCompletionsClient("http://h:8741/v1/", "qwen4-35b-a3b", "K", 7, env={"K": "secret"})

    def test_request_shape_and_parse(self):
        with patch("urllib.request.urlopen", return_value=http_response(OK)) as op:
            out = asyncio.run(self.client().parse(model="ignored", instructions="p", input="q", text_format=Plan))
        self.assertEqual(out.output_parsed.queries, ["a"])
        req = op.call_args.args[0]
        self.assertEqual(req.full_url, "http://h:8741/v1/chat/completions")
        self.assertEqual(op.call_args.kwargs["timeout"], 7)
        self.assertEqual(req.get_header("Authorization"), "Bearer secret")
        body = json.loads(req.data)
        self.assertEqual(body["model"], "qwen4-35b-a3b")
        self.assertNotIn("tools", body)

    def test_missing_key_rejected(self):
        with self.assertRaises(ValueError):
            ChatCompletionsClient("http://h/v1", "m", "K", env={})

    def test_http_error_hides_details(self):
        err = urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(b"secret body"))
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as cm:
                asyncio.run(self.client().parse(instructions="p", input="q", text_format=Plan))
        self.assertNotIn("secret", str(cm.exception))

    def test_invalid_and_truncated(self):
        for payload in ({"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]},
                        {"choices": [{"finish_reason": "stop", "message": {"content": '{"queries":1}'}}]}):
            with patch("urllib.request.urlopen", return_value=http_response(payload)):
                with self.assertRaises(ValueError):
                    asyncio.run(self.client().parse(instructions="p", input="q", text_format=Plan))


class FallbackTests(unittest.TestCase):
    def wrapped(self, exc):
        primary = Primary(exc)
        fb = Primary()
        return FallbackClient(primary, fb), primary, fb

    def test_primary_success_skips_fallback(self):
        client, primary, fb = self.wrapped(None)
        out = asyncio.run(client.parse(model="m", input="x"))
        self.assertEqual(out.output_parsed, "primary")
        self.assertEqual(fb.calls, [])

    def test_failures_use_fallback_once(self):
        for exc in (RuntimeError("quota"), TimeoutError(), ValueError("bad")):
            with self.subTest(exc=exc):
                client, primary, fb = self.wrapped(exc)
                self.assertEqual(asyncio.run(client.parse(model="m", input="x")).output_parsed, "primary")
                self.assertEqual(len(primary.calls), 1)
                self.assertEqual(len(fb.calls), 1)
                self.assertNotIn("model", fb.calls[0])

    def test_fallback_failure_propagates(self):
        client = FallbackClient(Primary(RuntimeError("a")), Primary(RuntimeError("b")))
        with self.assertRaises(RuntimeError):
            asyncio.run(client.parse(model="m", input="x"))

    def test_with_fallback_wiring(self):
        primary = object()
        self.assertIs(with_fallback(primary, None), primary)
        cfg = FallbackConfig(base_url="http://h/v1", model="m", api_key_env="K")
        self.assertIs(with_fallback(primary, cfg, env={}), primary)
        self.assertIsInstance(with_fallback(primary, cfg, env={"K": "s"}), FallbackClient)

    def test_config_optional_and_validated(self):
        base = dict(guild_id=1, channel_id=2, model="m", database="d", knowledge="k")
        self.assertIsNone(Config(**base).fallback)
        c = Config(**base, fallback={"base_url": "http://h/v1", "model": "q", "api_key_env": "PSA_QWEN4_API_KEY"})
        self.assertEqual(c.fallback.timeout_s, 90)
        with self.assertRaises(ValueError):
            Config(**base, fallback={"base_url": "ftp://h", "model": "q", "api_key_env": "K"})


if __name__ == "__main__":
    unittest.main()
