"""Official Codex CLI with ChatGPT sign-in only; never proxy OAuth tokens."""
from __future__ import annotations
import asyncio
import json
import os
import signal
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

DISABLED_FEATURES = (
    'shell_tool', 'apps', 'plugins', 'hooks', 'browser_use', 'browser_use_external',
    'computer_use', 'multi_agent', 'view_image', 'image_generation', 'shell_snapshot',
    'skill_search', 'tool_suggest', 'workspace_dependencies', 'goals', 'sleep_tool',
    'code_mode', 'unified_exec',
)
MAX_OUTPUT_BYTES = 1_000_000
CODEX_VERSION = '0.164.0'


class CodexAuthenticationError(RuntimeError):
    pass


class CodexUsageLimitError(RuntimeError):
    pass


class CodexExecutionError(RuntimeError):
    pass


def execution_error(message):
    # Inspect provider error text only to choose a fixed exception type. Never
    # retain the raw message: it can contain user input or authentication data.
    text = str(message).lower()
    if any(term in text for term in ('usage limit', 'rate limit', 'quota', '429', 'credits')):
        return CodexUsageLimitError('Codex usage limit')
    if any(term in text for term in ('unauthorized', 'authentication', 'not logged in',
                                    'sign in', 'login', '401', 'token expired', 'refresh_token')):
        return CodexAuthenticationError('Codex authentication required')
    return CodexExecutionError('Codex execution failed')


class CodexClient:
    def __init__(self, binary: Path, home: Path, workdir: Path):
        self.binary, self.home, self.workdir = binary, home, workdir
        self.responses = self

    def command(self, model, instructions, schema):
        args = [str(self.binary), 'exec', '--ignore-user-config', '--ignore-rules',
                '--strict-config', '--ephemeral', '--skip-git-repo-check',
                '--sandbox', 'read-only', '-C', str(schema.parent), '--model', model,
                '--json', '--color', 'never', '--output-schema', str(schema)]
        for feature in DISABLED_FEATURES:
            args += ['--disable', feature]
        for setting in ('model_provider="openai"', 'forced_login_method="chatgpt"',
                        'web_search="disabled"', 'skills.bundled.enabled=false',
                        'skills.include_instructions=false', 'project_doc_max_bytes=0',
                        'approval_policy="never"', 'model_reasoning_effort="medium"',
                        'check_for_update_on_startup=false', 'feedback.enabled=false',
                        'analytics.enabled=false'):
            args += ['-c', setting]
        return args + ['-c', 'developer_instructions='+json.dumps(instructions, ensure_ascii=False), '-']

    def environment(self):
        # No bot token, API keys, SSH agent, proxies, or caller's Codex configuration.
        return {'PATH':'/usr/bin:/bin', 'HOME':str(self.home), 'CODEX_HOME':str(self.home),
                'LANG':'C.UTF-8', 'TERM':'dumb'}

    def _workdir_ready(self):
        # The nearest existing directory must allow the caller to create entries.
        try:
            for path in (self.workdir, *self.workdir.parents):
                try:
                    path.lstat()
                except FileNotFoundError:
                    continue
                return path.is_dir() and os.access(path, os.W_OK | os.X_OK)
        except OSError:
            return False
        return False

    def check(self):
        health = {'codex_version_supported':False, 'chatgpt_login':False,
                  'codex_workdir_ready':self._workdir_ready()}
        try:
            version = subprocess.run([str(self.binary), '--version'], env=self.environment(),
                                     capture_output=True, text=True, timeout=10)
            health['codex_version_supported'] = (version.returncode == 0 and
                version.stdout.strip() == 'codex-cli '+CODEX_VERSION)
            if health['codex_version_supported']:
                auth = subprocess.run([str(self.binary), 'login', 'status'], env=self.environment(),
                                      capture_output=True, text=True, timeout=10)
                health['chatgpt_login'] = (auth.returncode == 0 and
                    'Logged in using ChatGPT' in auth.stdout+auth.stderr)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return health

    async def _exchange(self, process, prompt):
        process.stdin.write(prompt.encode())
        try:
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass  # Read any structured initialization/auth failure from stdout.
        process.stdin.close()
        chunks, size = [], 0
        while chunk := await process.stdout.read(65536):
            size += len(chunk)
            if size > MAX_OUTPUT_BYTES:
                raise ValueError('Codex output exceeds inquiry limit')
            chunks.append(chunk)
        await process.wait()
        return b''.join(chunks)

    async def parse(self, *, model, instructions, input, text_format, timeout=150, **unused):
        self.workdir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix='inquiry-', dir=self.workdir) as temp:
            schema = Path(temp)/'answer.schema.json'
            schema.write_text(json.dumps(text_format.model_json_schema(), ensure_ascii=False))
            process = await asyncio.create_subprocess_exec(
                *self.command(model, instructions, schema), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                env=self.environment(), start_new_session=True)
            try:
                output = await asyncio.wait_for(self._exchange(process, input), timeout=timeout)
            except BaseException:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                # Drain the closed group's pipes too: wait() alone can hang when
                # a noisy child has filled asyncio's stdout transport buffer.
                await process.communicate()
                raise
            answer, completed = None, False
            for line in output.splitlines():
                event = json.loads(line)
                if event.get('type') in ('error', 'turn.failed'):
                    raise execution_error(event.get('message') or event.get('error', {}).get('message', ''))
                item = event.get('item', {})
                if item.get('type') == 'error':
                    # ErrorItem is a non-fatal notice in the official JSONL
                    # protocol. Fatal events/exit status and missing completion
                    # still reject the entire answer below.
                    continue
                if item and item.get('type') not in ('agent_message', 'reasoning'):
                    raise ValueError('Unexpected tool activity in inquiry-only Codex run')
                if event.get('type') == 'item.completed' and item.get('type') == 'agent_message':
                    answer = item.get('text')
                if event.get('type') == 'turn.completed':
                    completed = True
            if process.returncode:
                raise CodexExecutionError('Codex execution failed')
            if not completed or answer is None:
                raise ValueError('Codex response did not complete')
            return SimpleNamespace(output_parsed=text_format.model_validate_json(answer))
