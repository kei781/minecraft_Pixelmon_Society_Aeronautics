import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from psa_support.codex_client import (CodexClient, CodexAuthenticationError,
                                     CodexUsageLimitError, CODEX_VERSION)
from psa_support.models import Plan


class CodexBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.binary=self.root/'fake-codex';self.home=self.root/'auth';self.home.mkdir()
        self.client=CodexClient(self.binary,self.home,self.root/'work')

    def tearDown(self): self.tmp.cleanup()

    def fake(self,body):
        import sys
        self.binary.write_text('#!'+sys.executable+'\n'+body)
        self.binary.chmod(0o700)

    def test_environment_does_not_inherit_credentials(self):
        old=os.environ.get('DISCORD_BOT_TOKEN')
        os.environ['DISCORD_BOT_TOKEN']='test-only-sentinel'
        try:
            env=self.client.environment()
            self.assertNotIn('DISCORD_BOT_TOKEN',env)
            self.assertNotIn('OPENAI_API_KEY',env)
            self.assertNotIn('SSH_AUTH_SOCK',env)
            self.assertEqual(env['CODEX_HOME'],str(self.home))
        finally:
            if old is None:os.environ.pop('DISCORD_BOT_TOKEN',None)
            else:os.environ['DISCORD_BOT_TOKEN']=old

    def test_restrictive_command_flags(self):
        schema=self.root/'schema.json'
        cmd=self.client.command('model','untrusted $(touch no) quotes "',schema)
        self.assertIn('--ignore-user-config',cmd)
        self.assertIn('--strict-config',cmd)
        self.assertIn('--ignore-rules',cmd)
        self.assertIn('--ephemeral',cmd)
        self.assertEqual(cmd[cmd.index('--sandbox')+1],'read-only')
        self.assertIn('approval_policy="never"',cmd)
        self.assertIn('forced_login_method="chatgpt"',cmd)
        self.assertIn('model_provider="openai"',cmd)
        disabled={cmd[i+1] for i,arg in enumerate(cmd[:-1]) if arg=='--disable'}
        self.assertTrue({'shell_tool','unified_exec','apps','plugins','hooks','browser_use',
                         'browser_use_external','computer_use','multi_agent'} <= disabled)
        self.assertIn('web_search="disabled"',cmd)
        self.assertNotIn('--dangerously-bypass-approvals-and-sandbox',cmd)

    def test_real_subprocess_transport_and_schema(self):
        self.fake('''import sys,json,os
question=sys.stdin.read()
assert 'DISCORD_BOT_TOKEN' not in os.environ
assert '$(touch' in question
disabled={sys.argv[i+1] for i,arg in enumerate(sys.argv[:-1]) if arg=='--disable'}
assert {'shell_tool','unified_exec','apps','plugins','hooks','browser_use','browser_use_external','computer_use','multi_agent'} <= disabled
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'queries':['stone_pickaxe']})}}))
print(json.dumps({'type':'turn.completed'}))
''')
        result=asyncio.run(self.client.parse(model='test',instructions='policy',input='$(touch /tmp/never-shell)',text_format=Plan))
        self.assertEqual(result.output_parsed.queries,['stone_pickaxe'])
        self.assertEqual(list(self.client.workdir.iterdir()),[])

    def test_tool_event_rejected(self):
        self.fake("print('{\"type\":\"item.started\",\"item\":{\"type\":\"command_execution\"}}')")
        with self.assertRaisesRegex(ValueError,'tool activity'):
            asyncio.run(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))

    def test_nonfatal_error_item_does_not_override_successful_turn(self):
        events=[{'type':'item.completed','item':{'type':'error','message':'login metadata warning'}},
                {'type':'item.completed','item':{'type':'agent_message','text':'{"queries":["stone"]}'}},
                {'type':'turn.completed'}]
        self.fake('import json\nfor event in '+repr(events)+': print(json.dumps(event))')
        result=asyncio.run(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))
        self.assertEqual(result.output_parsed.queries,['stone'])

    def test_failure_does_not_return_success(self):
        self.fake('raise SystemExit(1)')
        with self.assertRaises(RuntimeError):
            asyncio.run(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))

    def test_error_classification_retains_no_provider_text(self):
        for message,kind in [('Your usage limit reached: secret question',CodexUsageLimitError),
                             ('401 unauthorized: secret credential',CodexAuthenticationError)]:
            event={'type':'turn.failed','error':{'message':message}}
            self.fake('import json\nprint(json.dumps('+repr(event)+'))\nraise SystemExit(1)')
            with self.assertRaises(kind) as caught:
                asyncio.run(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))
            self.assertNotIn('secret',str(caught.exception))

    def test_preflight_requires_pinned_version_and_chatgpt_not_api_key(self):
        for version,status,expected in [
            (CODEX_VERSION,'Logged in using ChatGPT',True),
            (CODEX_VERSION,'Logged in using an API key',False),
            ('0.1.0','Logged in using ChatGPT',False),
        ]:
            self.fake('import sys\nprint('+repr('codex-cli '+version)+' if sys.argv[1]=="--version" else '+repr(status)+')')
            health=self.client.check()
            self.assertEqual(all(health.values()),expected)
            self.assertFalse(self.client.workdir.exists())

    def test_preflight_checks_missing_path_and_rejects_non_directory(self):
        parent = self.root / 'state'
        client = CodexClient(self.binary, self.home, parent / 'work')
        self.assertTrue(client.check()['codex_workdir_ready'])
        self.assertFalse(parent.exists())

        parent.mkdir()
        client.workdir.touch()
        self.assertFalse(client.check()['codex_workdir_ready'])
        client.workdir.unlink()
        client.workdir.symlink_to(parent / 'missing-target')
        self.assertFalse(client.check()['codex_workdir_ready'])

    @unittest.skipIf(os.getuid() == 0, 'root bypasses directory mode restrictions')
    def test_preflight_rejects_unusable_workdir_or_parent(self):
        workdir = self.client.workdir
        workdir.mkdir()
        for mode in (0o500, 0o600, 0o000):
            with self.subTest(mode=oct(mode)):
                workdir.chmod(mode)
                self.assertFalse(self.client.check()['codex_workdir_ready'])
        workdir.chmod(0o700)
        self.assertTrue(self.client.check()['codex_workdir_ready'])

        workdir.rmdir()
        self.root.chmod(0o500)
        try:
            self.assertFalse(self.client.check()['codex_workdir_ready'])
            self.assertFalse(workdir.exists())
        finally:
            self.root.chmod(0o700)

    def test_cancellation_cleans_subprocess(self):
        pidfile=self.root/'pid'
        self.fake(f'import os,time\nopen({str(pidfile)!r},"w").write(str(os.getpid()))\ntime.sleep(60)')
        async def run():
            task=asyncio.create_task(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))
            for _ in range(100):
                if pidfile.exists():break
                await asyncio.sleep(.01)
            self.assertTrue(pidfile.exists());pid=int(pidfile.read_text())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
            with self.assertRaises(ProcessLookupError):os.kill(pid,0)
        asyncio.run(run())

    def test_caller_timeout_kills_process_and_cleans_workdir(self):
        self.fake('import time\ntime.sleep(60)')
        async def run():
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(self.client.parse(model='test',instructions='policy',
                    input='q',text_format=Plan,timeout=.05),timeout=3)
            self.assertEqual(list(self.client.workdir.iterdir()),[])
        asyncio.run(run())

    def test_streaming_output_limit_does_not_wait_for_noisy_child(self):
        self.fake('import sys,time\nsys.stdout.write("x"*2_000_000)\nsys.stdout.flush()\ntime.sleep(60)')
        async def run():
            with self.assertRaisesRegex(ValueError,'exceeds inquiry limit'):
                await asyncio.wait_for(self.client.parse(model='test',instructions='policy',
                    input='q',text_format=Plan),timeout=3)
            self.assertEqual(list(self.client.workdir.iterdir()),[])
        asyncio.run(run())

    def test_incomplete_or_invalid_schema_response_rejected(self):
        for events in (
            [{'type':'item.completed','item':{'type':'error','message':'warning only'}},
             {'type':'turn.completed'}],
            [{'type':'turn.completed'}],
            [{'type':'item.completed','item':{'type':'agent_message','text':'{"queries":[]}'}}],
            [{'type':'item.completed','item':{'type':'agent_message','text':'{"unexpected":true}'}},
             {'type':'turn.completed'}],
        ):
            self.fake('import json\nfor event in '+repr(events)+': print(json.dumps(event))')
            with self.assertRaises(ValueError):
                asyncio.run(self.client.parse(model='test',instructions='policy',input='q',text_format=Plan))
