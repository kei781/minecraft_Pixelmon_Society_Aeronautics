"""Bounded, tool-free Mistral chat completions for support inquiries."""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from types import SimpleNamespace

from pydantic import ValidationError

ENDPOINT = "https://api.mistral.ai/v1/chat/completions"
MAX_RESPONSE_BYTES = 1_000_000


class MistralClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("MISTRAL_API_KEY", "")
        if not self.api_key:
            raise ValueError("MISTRAL_API_KEY is required")
        self.responses = self

    async def parse(self, *, model, instructions, input, text_format,
                    max_output_tokens=3500, timeout=150, **unused):
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": input},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": text_format.__name__.lower(),
                                "schema": text_format.model_json_schema(), "strict": True},
            },
            "tool_choice": "none",
            "max_tokens": max_output_tokens,
        }
        result = await asyncio.to_thread(self._complete, body, timeout)
        try:
            choice = result["choices"][0]
            message = choice["message"]
            if choice["finish_reason"] != "stop" or message.get("tool_calls"):
                raise ValueError("Mistral response did not complete as plain text")
            content = message["content"]
            if not isinstance(content, str):
                raise ValueError("Mistral response was not text")
            parsed = text_format.model_validate_json(content)
        except (KeyError, IndexError, TypeError, ValidationError) as exc:
            raise ValueError("Invalid structured Mistral response") from exc
        return SimpleNamespace(output_parsed=parsed)

    def _complete(self, body, timeout):
        request = urllib.request.Request(
            ENDPOINT,
            data=json.dumps(body, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Mistral API returned HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError("Mistral API request timed out") from None
            raise RuntimeError("Mistral API connection failed") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Mistral response exceeds inquiry limit")
        try:
            return json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("Mistral response was not JSON") from None
