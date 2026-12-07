"""Optional OpenAI-compatible fallback used only after the primary client fails."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.request
from types import SimpleNamespace

from pydantic import ValidationError

MAX_RESPONSE_BYTES = 1_000_000
log = logging.getLogger(__name__)


class ChatCompletionsClient:
    """Tool-free /chat/completions client; the key is read from an env var by name."""

    def __init__(self, base_url: str, model: str, api_key_env: str, timeout_s: int = 90, env=None):
        self.base_url, self.model, self.timeout_s = base_url.rstrip('/'), model, timeout_s
        self.api_key = (env if env is not None else os.environ).get(api_key_env, '')
        if not self.api_key:
            raise ValueError(f'{api_key_env} is not set')
        self.responses = self

    async def parse(self, *, instructions, input, text_format, max_output_tokens=3500, **unused):
        body = {
            'model': self.model,
            'messages': [{'role': 'system', 'content': instructions},
                         {'role': 'user', 'content': input}],
            'response_format': {'type': 'json_schema',
                                'json_schema': {'name': text_format.__name__.lower(),
                                                'schema': text_format.model_json_schema(), 'strict': True}},
            'max_tokens': max_output_tokens,
        }
        result = await asyncio.to_thread(self._complete, body, self.timeout_s)
        try:
            choice = result['choices'][0]
            message = choice['message']
            if choice['finish_reason'] != 'stop' or message.get('tool_calls'):
                raise ValueError('Fallback response did not complete as plain text')
            content = message['content']
            if not isinstance(content, str):
                raise ValueError('Fallback response was not text')
            parsed = text_format.model_validate_json(content)
        except (KeyError, IndexError, TypeError, ValidationError) as exc:
            raise ValueError('Invalid structured fallback response') from exc
        return SimpleNamespace(output_parsed=parsed)

    def _complete(self, body, timeout):
        request = urllib.request.Request(
            self.base_url + '/chat/completions',
            data=json.dumps(body, ensure_ascii=False).encode(),
            headers={'Content-Type': 'application/json'})
        request.add_unredirected_header('Authorization', f'Bearer {self.api_key}')
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f'Fallback API returned HTTP {exc.code}') from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError('Fallback API request timed out') from None
            raise RuntimeError('Fallback API connection failed') from None
        except TimeoutError:
            raise TimeoutError('Fallback API request timed out') from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError('Fallback response exceeds inquiry limit')
        try:
            return json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError('Fallback response was not JSON') from None


class FallbackClient:
    """Try the primary client; on any failure retry once through the fallback."""

    def __init__(self, primary, fallback):
        self.primary, self.fallback = primary, fallback
        self.responses = self

    async def parse(self, **kwargs):
        try:
            return await self.primary.responses.parse(**kwargs)
        except Exception as exc:
            # Log only the exception type: messages may carry user text or credentials.
            log.warning('Primary inference failed (%s); retrying via fallback', type(exc).__name__)
        kwargs.pop('model', None)  # the fallback uses its own configured model
        return await self.fallback.responses.parse(**kwargs)


def with_fallback(primary, fallback_config, env=None):
    """Wrap primary when a usable fallback is configured; otherwise return it unchanged."""
    if fallback_config is None:
        return primary
    try:
        fallback = ChatCompletionsClient(fallback_config.base_url, fallback_config.model,
                                         fallback_config.api_key_env, fallback_config.timeout_s, env)
    except ValueError:
        log.warning('Fallback is configured but %s is not set; fallback disabled',
                    fallback_config.api_key_env)
        return primary
    return FallbackClient(primary, fallback)
