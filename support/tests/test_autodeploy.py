"""Offline checks for the deployment controller and the systemd launcher contract."""

import contextlib
import io
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
sys.path.insert(0, str(DEPLOY))
try:
    import autodeploy as ad
finally:
    sys.path.pop(0)


OLD_SHA = "a" * 40
NEW_SHA = "b" * 40
NEXT_SHA = "c" * 40
OLD_FILES = {"__init__.py": b"", "bot.py": b"old", "cli.py": b""}
NEW_FILES = {**OLD_FILES, "bot.py": b"new"}
CONTROL_FILES = {name: name.encode("ascii") for name in ad.INSTALLED_CONTROLS}
READY_LINE = "2026-12-06 10:22:21,333 psa_support INFO Connected; exact channel allowlist active"
ORIGINAL_INSTANCE = ("3" * 32, "122")
NEW_INSTANCE = ("4" * 32, "123")


class GitHubTests(unittest.TestCase):
    def setUp(self):
        self.github = ad.GitHub()
        self.github.api = Mock()
        self.github.fetch = Mock()
        self.workflow_run = {"name": ad.WORKFLOW_NAME, "path": ".github/workflows/python-tests.yml",
                             "head_branch": "main", "head_sha": NEW_SHA, "event": "push",
                             "status": "completed", "conclusion": "success"}

    def test_ci_requires_exact_workflow_and_head(self):
        self.github.api.return_value = {"workflow_runs": [self.workflow_run]}
        self.assertEqual(self.github.ci_status(NEW_SHA), "passed")
        self.assertEqual(self.github.api.call_args.args, (
            f"/actions/workflows/python-tests.yml/runs?branch=main&event=push&head_sha={NEW_SHA}&per_page=1",))
        for field, bad in (("name", "Different workflow"), ("path", ".github/workflows/other.yml"),
                           ("head_branch", "other"), ("head_sha", OLD_SHA), ("event", "pull_request")):
            with self.subTest(field=field):
                self.github.api.return_value = {"workflow_runs": [{**self.workflow_run, field: bad}]}
                with self.assertRaises(ad.DeployError):
                    self.github.ci_status(NEW_SHA)

    def test_missing_running_and_failed_ci(self):
        for runs, status in (([], "pending"),
                             ([{**self.workflow_run, "status": "in_progress"}], "pending"),
                             ([{**self.workflow_run, "conclusion": "failure"}], "ci_failed")):
            with self.subTest(runs=runs):
                self.github.api.return_value = {"workflow_runs": runs}
                self.assertEqual(self.github.ci_status(NEW_SHA), status)

    def test_only_forward_main_is_accepted(self):
        compare = {"status": "ahead", "behind_by": 0,
                   "base_commit": {"sha": OLD_SHA}, "merge_base_commit": {"sha": OLD_SHA}}
        self.github.api.return_value = compare
        self.github.check_forward(OLD_SHA, NEW_SHA)
        self.github.api.assert_called_once_with(f"/compare/{OLD_SHA}...{NEW_SHA}?per_page=1")
        for bad in ({"status": "diverged"}, {"behind_by": 1}, {"merge_base_commit": {"sha": NEXT_SHA}}):
            self.github.api.return_value = {**compare, **bad}
            with self.assertRaises(ad.DeployError):
                self.github.check_forward(OLD_SHA, NEW_SHA)

    def package_fixture(self):
        def tree(sha):
            return {"type": "tree", "mode": "040000", "sha": sha}

        def blob(data):
            return {"type": "blob", "mode": "100644", "sha": ad.blob_id(data), "size": len(data)}

        installed = {"requirements.lock": b"pinned\n", "pyproject.toml": b"[project]\n"}
        tree_data = {"root": {"support": tree("1" * 40), ".github": tree("4" * 40)},
                     "1" * 40: {"deploy": tree("2" * 40), "psa_support": tree("3" * 40),
                                **{name: blob(data) for name, data in installed.items()}},
                     "2" * 40: {}, "3" * 40: {name: blob(data) for name, data in NEW_FILES.items()},
                     "4" * 40: {"workflows": tree("5" * 40)},
                     "5" * 40: {"python-tests.yml": {
                         **blob(b""), "sha": "bb7b67a2045a52e993384f8fc7edaeef3537a678"}},
                     "6" * 40: {}}
        for name, sha in ad.OPERATOR_FILES.items():
            entries = tree_data["1" * 40] if "/" not in name else tree_data["2" * 40]
            entries[name.split("/")[-1]] = {**blob(b""), "sha": sha}
        tree_data["2" * 40]["psa-support.service.d"] = tree("6" * 40)
        for name, data in CONTROL_FILES.items():
            entries = tree_data["6" * 40] if name == ad.DROP_IN_SOURCE else tree_data["2" * 40]
            entries[name.rsplit("/", 1)[-1]] = blob(data)
        self.github.api.return_value = {"sha": NEW_SHA, "tree": {"sha": "root"}}
        self.github.tree = Mock(side_effect=tree_data.__getitem__)
        self.github.fetch.return_value = NEW_FILES["bot.py"]
        return installed, tree_data

    def test_only_changed_modules_fetched_and_bytes_match_sha(self):
        installed, _ = self.package_fixture()
        self.assertEqual(self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES), NEW_FILES)
        self.github.fetch.assert_called_once_with(ad.RAW + f"/{NEW_SHA}/support/psa_support/bot.py", 3)
        self.github.fetch.return_value = b"bad"
        with self.assertRaisesRegex(ad.DeployError, "contents did not match"):
            self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)

    def test_unsupported_git_entries_and_sizes_fail_before_download(self):
        for name, mutation in (
            ("../evil.py", {}), ("subpackage", {"mode": "040000", "type": "tree"}),
            ("link.py", {"mode": "120000"}), ("submodule.py", {"mode": "160000", "type": "commit"}),
            ("huge.py", {"size": ad.MAX_MODULE + 1}),
        ):
            with self.subTest(name=name):
                installed, data = self.package_fixture()
                data["3" * 40][name] = {**data["3" * 40]["bot.py"], **mutation}
                with self.assertRaises(ad.DeployError):
                    self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
                self.github.fetch.assert_not_called()

    def test_lock_schema_and_installer_changes_require_operator(self):
        for tree_sha, name in (("1", "requirements.lock"), ("1", "pyproject.toml"),
                               ("1", "uv.lock"), ("2", "install.sh"), ("2", "psa-support.service")):
            with self.subTest(name=name):
                installed, data = self.package_fixture()
                data[tree_sha * 40][name]["sha"] = "f" * 40
                with self.assertRaisesRegex(ad.OperatorAction, name):
                    self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
                self.github.fetch.assert_not_called()

    def test_changed_workflow_blob_blocks_even_with_successful_run(self):
        installed, data = self.package_fixture()
        commit = self.github.api.return_value
        self.github.api.side_effect = [{"workflow_runs": [self.workflow_run]}, commit]
        data["5" * 40]["python-tests.yml"]["sha"] = "f" * 40
        self.assertEqual(self.github.ci_status(NEW_SHA), "passed")
        with self.assertRaisesRegex(ad.OperatorAction, r"\.github/workflows/python-tests\.yml"):
            self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
        self.github.api.assert_called_with(f"/git/commits/{NEW_SHA}")
        self.github.fetch.assert_not_called()

    def test_changed_installed_controls_block_before_source_download(self):
        for path in CONTROL_FILES:
            with self.subTest(path=path):
                installed, data = self.package_fixture()
                entries = data["6" * 40] if path == ad.DROP_IN_SOURCE else data["2" * 40]
                entries[path.rsplit("/", 1)[-1]]["sha"] = "f" * 40
                with self.assertRaises(ad.OperatorAction) as error:
                    self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
                self.assertIn(path, str(error.exception))
                self.github.fetch.assert_not_called()

    def test_drop_in_must_be_regular_and_at_exact_tree_path(self):
        for misplaced in (False, True):
            with self.subTest(misplaced=misplaced):
                installed, data = self.package_fixture()
                drop_in = data["6" * 40]["10-autodeploy.conf"]
                if misplaced:
                    del data["2" * 40]["psa-support.service.d"]
                    data["2" * 40]["10-autodeploy.conf"] = drop_in
                else:
                    drop_in["mode"] = "120000"
                with self.assertRaises(ad.OperatorAction):
                    self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
                self.github.fetch.assert_not_called()

    def test_extra_drop_in_blocks_before_source_download(self):
        installed, data = self.package_fixture()
        drop_ins = data["6" * 40]
        drop_ins["20-extra.conf"] = {**drop_ins["10-autodeploy.conf"], "sha": ad.blob_id(b"x"), "size": 1}
        with self.assertRaisesRegex(ad.OperatorAction, r"psa-support\.service\.d entries changed"):
            self.github.package(NEW_SHA, installed, CONTROL_FILES, OLD_FILES)
        self.github.fetch.assert_not_called()

    def test_truncated_git_tree_is_rejected(self):
        self.github.api.return_value = {"sha": NEW_SHA, "truncated": True, "tree": []}
        with self.assertRaisesRegex(ad.DeployError, "incomplete"):
            self.github.tree(NEW_SHA)


class LocalDeploymentTests(unittest.TestCase):
    def setUp(self):
        with contextlib.ExitStack() as stack:
            stack.callback(os.umask, os.umask(0o022))
            self.install = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve() / "install"
            self.install.mkdir()
            self.storage = ad.Storage(self.install / "autodeploy")
            # Unit tests run as the developer locally. Preserve type and mode checks.
            def trust_temp_owner(path, info, kind):
                ad.require(kind(info.st_mode) and info.st_uid == os.getuid()
                           and (kind is stat.S_ISLNK or not info.st_mode & 0o022),
                           f"unsafe test file {path.name}")
            stack.enter_context(patch.multiple(ad, INSTALL=self.install, trusted=trust_temp_owner))
            stack.enter_context(patch.object(ad.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=os.getgid())))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            package = self.install / "psa_support"
            package.mkdir(mode=0o755)
            for name, data in OLD_FILES.items():
                (package / name).write_bytes(data)
            (package / "__pycache__").mkdir(mode=0o755)
            for name in ("requirements.lock", "pyproject.toml"):
                (self.install / name).write_bytes(b"installed")
            controls = {}
            for name, data in CONTROL_FILES.items():
                controls[name] = self.install / name
                controls[name].parent.mkdir(exist_ok=True)
                controls[name].write_bytes(data)
            stack.enter_context(patch.object(ad, "INSTALLED_CONTROLS", controls))
            self.github, self.runtime = Mock(spec=ad.GitHub), Mock(spec=ad.Runtime)
            self.github.head.return_value = NEW_SHA
            self.github.ci_status.return_value = "passed"
            self.github.package.return_value = NEW_FILES
            self.runtime.ready.return_value = ORIGINAL_INSTANCE
            self.deploy = ad.Deployment(self.storage, self.github, self.runtime)
            with self.storage.lock(bootstrap=True):
                self.deploy.bootstrap(None)
            self.old = ad.source_digest(OLD_FILES)
            self.state = self.storage.load()
            self.addCleanup(stack.pop_all().close)

    def test_bootstrap_is_offline_and_no_restart(self):
        self.assertEqual(self.storage.pointer(), self.old)
        self.assertEqual(self.storage.files(self.old), OLD_FILES)
        self.assertIsNone(self.state["applied"])
        self.assertEqual(self.state["status"], "baseline")
        self.github.head.assert_not_called()
        self.runtime.restart.assert_not_called()

    def test_bootstrap_rejects_unexpected_entries_and_local_symlinks(self):
        package = self.install / "psa_support"
        (package / "asset.bin").write_bytes(b"unsupported")
        with self.assertRaises(ad.DeployError):
            ad.read_package(package, installed=True)
        (package / "asset.bin").unlink()
        (package / "evil.py").symlink_to(package / "cli.py")
        with self.assertRaises(ad.DeployError):
            ad.read_package(package, installed=True)

    def test_legacy_match_ignores_safe_appledouble_sidecar_without_reading_it(self):
        package = self.install / "psa_support"
        sidecar = package / "._bot.py"
        sidecar.write_bytes(b"metadata")
        startup_us = package.stat().st_ctime_ns // 1000 + 1
        with patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0, f"t {startup_us}\n")), \
                patch.object(ad, "regular", wraps=ad.regular) as read_file:
            self.assertTrue(ad.Runtime().legacy_matches(self.old))
        self.assertEqual({args.args[0] for args in read_file.call_args_list},
                         {package / name for name in OLD_FILES})
        self.assertEqual(sidecar.read_bytes(), b"metadata")

    def test_legacy_rejects_orphan_symlink_and_writable_appledouble_sidecars(self):
        package = self.install / "psa_support"
        orphan = package / "._missing.py"
        orphan.write_bytes(b"metadata")
        with self.assertRaisesRegex(ad.DeployError, "unmatched AppleDouble sidecar"):
            ad.read_package(package, installed=True)
        orphan.unlink()
        sidecar = package / "._bot.py"
        sidecar.symlink_to(package / "bot.py")
        with self.assertRaises(ad.DeployError):
            ad.read_package(package, installed=True)
        sidecar.unlink()
        sidecar.write_bytes(b"metadata")
        sidecar.chmod(0o664)
        with self.assertRaises(ad.DeployError):
            ad.read_package(package, installed=True)

    def test_nonlegacy_package_rejects_appledouble_sidecar(self):
        package = self.install / "psa_support"
        (package / "__pycache__").rmdir()
        (package / "._bot.py").write_bytes(b"metadata")
        with self.assertRaisesRegex(ad.DeployError, "unsupported support package layout"):
            ad.read_package(package)

    def test_pointer_rejects_escape(self):
        self.storage.current.unlink()
        self.storage.current.symlink_to("../../somewhere")
        with self.assertRaisesRegex(ad.DeployError, "unsafe release pointer"):
            self.storage.pointer()

    def test_flock_refuses_overlapping_deploy(self):
        with self.storage.lock(bootstrap=False):
            with self.assertRaises(ad.LockBusy), self.storage.lock(bootstrap=False):
                self.fail("deployment lock allowed overlap")

    def test_operator_uses_active_release_and_holds_lock_across_exec(self):
        self.runtime.instance.return_value = ORIGINAL_INSTANCE
        self.runtime.matches_release.return_value = True
        arguments = ["1", "--status", "needs_information", "--result-file", "/var/lib/psa-support/result.json"]
        lock = self.storage.lock
        shared_fd = None

        @contextlib.contextmanager
        def capture_shared_lock(*, shared):
            nonlocal shared_fd
            self.assertTrue(shared)
            with lock(shared=shared) as fd:
                shared_fd = fd
                yield fd

        def execve(executable, argv, env):
            self.assertEqual(executable, ad.PYTHON)
            self.assertEqual(argv, (ad.PYTHON, "-I", "-B", "-c", ad.LAUNCH, str(self.storage.releases / self.old),
                                    "--config", "/etc/psa-support.json", "update", *arguments))
            self.assertEqual(env, ad.CLEAN_ENV)
            self.assertIsNotNone(shared_fd)
            self.assertTrue(os.get_inheritable(shared_fd))
            with self.assertRaises(ad.LockBusy), lock():
                self.fail("exclusive deploy started during an operator command")

        with patch.object(ad.os, "geteuid", return_value=1001), \
                patch.object(ad.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=1001)), \
                patch.dict(os.environ, {"DISCORD_BOT_TOKEN": "unused", "PYTHONPATH": "/untrusted"}, clear=True), \
                patch.object(self.storage, "lock", capture_shared_lock), \
                patch.object(ad.os, "execve", side_effect=execve) as launch:
            ad.operator_cli(self.storage, self.runtime, "update", arguments)
            launch.assert_called_once()
        self.runtime.matches_release.assert_called_once_with(ORIGINAL_INSTANCE, self.old, legacy=True)

    def test_operator_uses_validated_current_release_when_bot_is_stopped(self):
        self.runtime.instance.return_value = None
        with patch.object(ad.os, "geteuid", return_value=1001), \
                patch.object(ad.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=1001)), \
                patch.dict(os.environ, {}, clear=True), patch.object(ad.os, "execve") as launch:
            ad.operator_cli(self.storage, self.runtime, "check", [])
        launch.assert_called_once_with(
            ad.PYTHON, (ad.PYTHON, "-I", "-B", "-c", ad.LAUNCH, str(self.storage.releases / self.old),
                        "--config", "/etc/psa-support.json", "check"), ad.CLEAN_ENV)
        self.runtime.matches_release.assert_not_called()

    def test_operator_refuses_root_or_mismatched_bot_invocation(self):
        self.runtime.instance.return_value = ORIGINAL_INSTANCE
        self.runtime.matches_release.return_value = False
        with patch.object(ad.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=1001)), \
                patch.object(ad.os, "execve") as launch:
            for uid, expected in ((0, "must run as psa-support"), (1002, "must run as psa-support"),
                                  (1001, "does not match the release pointer")):
                with self.subTest(uid=uid), patch.object(ad.os, "geteuid", return_value=uid), \
                        self.assertRaisesRegex(ad.DeployError, expected):
                    ad.operator_cli(self.storage, self.runtime, "tickets", [])
            launch.assert_not_called()

    def test_installed_control_must_be_a_regular_file(self):
        control = ad.INSTALLED_CONTROLS["psa-support-autodeploy.timer"]
        control.unlink()
        control.symlink_to(ad.INSTALLED_CONTROLS["psa-support-autodeploy.service"])
        self.assertEqual(self.deploy.run(self.state, False), 1)
        self.assertEqual(self.storage.load()["status"], "operator_required")
        self.assertIn("timer installed control is missing or unsafe", self.storage.load()["detail"])
        self.github.package.assert_not_called()
        self.runtime.restart.assert_not_called()

    def test_no_ci_does_not_stage_or_restart(self):
        self.github.ci_status.return_value = "pending"
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.assertEqual(self.storage.load()["status"], "pending")
        self.github.package.assert_not_called()
        self.runtime.validate.assert_not_called()
        self.runtime.restart.assert_not_called()

    def test_completed_failed_ci_can_be_rechecked_without_manual_retry(self):
        self.github.ci_status.return_value = "ci_failed"
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.assertEqual(self.storage.load()["status"], "ci_failed")
        self.github.package.assert_not_called()
        self.github.ci_status.return_value = "passed"
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.assertEqual(self.storage.load()["applied"], NEW_SHA)

    def test_exact_healthy_adoption_and_already_applied_noop(self):
        self.github.package.return_value = OLD_FILES
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.assertEqual(self.storage.load()["applied"], NEW_SHA)
        self.assertEqual(self.storage.load()["status"], "adopted")
        self.runtime.validate.assert_called_once_with(self.storage.releases / self.old)
        self.runtime.restart.assert_not_called()
        self.github.ci_status.reset_mock()
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.github.ci_status.assert_not_called()
        self.assertEqual(self.storage.load()["status"], "noop")

    def test_exact_match_without_live_readiness_is_not_adopted(self):
        self.github.package.return_value = OLD_FILES
        self.runtime.ready.return_value = None
        self.assertEqual(self.deploy.run(self.state, False), 1)
        self.assertIsNone(self.storage.load()["applied"])
        self.assertEqual(self.storage.load()["status"], "degraded")
        self.runtime.restart.assert_not_called()

    def test_main_advanced_while_staging_is_not_deployed(self):
        self.github.head.side_effect = [NEW_SHA, NEXT_SHA]
        self.assertEqual(self.deploy.run(self.state, False), 0)
        self.assertIsNone(self.storage.load()["applied"])
        self.assertEqual(self.storage.pointer(), self.old)
        self.runtime.restart.assert_not_called()

    def test_pending_state_is_persisted_before_pointer_switch(self):
        target = ad.source_digest(NEW_FILES)

        def restart(digest, previous):
            persisted = self.storage.load()
            self.assertEqual(persisted["pending"], {"sha": NEW_SHA, "release": target})
            self.assertEqual(persisted["release"], self.old)
            self.assertIsNone(persisted["applied"])
            self.assertEqual(self.storage.pointer(), target)
            self.assertEqual((digest, previous), (target, ORIGINAL_INSTANCE))
            self.assertEqual([call.args[0] for call in self.runtime.validate.call_args_list],
                             [self.storage.releases / target, self.storage.releases / self.old])

        self.runtime.restart.side_effect = restart
        self.assertEqual(self.deploy.run(self.state, False), 0)
        state = self.storage.load()
        self.assertEqual((state["applied"], state["release"], state["pending"]), (NEW_SHA, target, None))
        self.assertEqual(state["status"], "deployed")

    def test_rollback_release_validation_failure_blocks_switch(self):
        self.runtime.validate.side_effect = [None, ad.DeployError("broken launcher")]
        self.assertEqual(self.deploy.run(self.state, False), 1)
        self.assertEqual(self.storage.pointer(), self.old)
        state = self.storage.load()
        self.assertIsNone(state["pending"])
        self.assertIn("rollback release could not be validated", state["detail"])
        self.runtime.restart.assert_not_called()

    def test_failed_activation_rolls_back_and_same_sha_is_suppressed(self):
        self.runtime.ready.side_effect = [ORIGINAL_INSTANCE, None]
        self.runtime.instance.return_value = NEW_INSTANCE
        self.runtime.restart.side_effect = [ad.DeployError("readiness timed out"), None]
        self.assertEqual(self.deploy.run(self.state, False), 1)
        self.assertEqual(self.storage.pointer(), self.old)
        self.assertEqual(self.runtime.restart.call_args.args, (self.old, NEW_INSTANCE))
        state = self.storage.load()
        self.assertIsNone(state["applied"])
        self.assertEqual(state["failed"], NEW_SHA)
        self.assertIsNone(state["pending"])

        self.runtime.restart.reset_mock(side_effect=True)
        self.github.ci_status.reset_mock()
        self.assertEqual(self.deploy.run(state, False), 1)
        self.runtime.restart.assert_not_called()
        self.github.ci_status.assert_not_called()
        self.runtime.ready.side_effect = None
        self.assertEqual(self.deploy.run(state, True), 0)
        self.runtime.restart.assert_called_once()

    def test_interrupted_switch_is_rolled_back_before_any_network_request(self):
        target = self.storage.stage(NEW_FILES)
        self.storage.record(self.state, "switching", pending={"sha": NEW_SHA, "release": target})
        self.storage.point(target)
        self.runtime.ready.return_value = None
        self.runtime.instance.return_value = NEW_INSTANCE
        self.assertEqual(self.deploy.run(self.storage.load(), False), 1)
        self.github.head.assert_not_called()
        self.runtime.restart.assert_called_once_with(self.old, NEW_INSTANCE)
        self.assertEqual(self.storage.pointer(), self.old)
        self.assertIsNone(self.storage.load()["pending"])

    def test_failed_rollback_retains_pending_without_restart_loop(self):
        target = self.storage.stage(NEW_FILES)
        self.storage.record(self.state, "switching", pending={"sha": NEW_SHA, "release": target})
        self.storage.point(target)
        self.runtime.ready.return_value = None
        self.runtime.restart.side_effect = ad.DeployError("readiness timed out")
        self.assertEqual(self.deploy.run(self.storage.load(), False), 1)
        self.assertEqual(self.storage.load()["status"], "rollback_failed")
        self.assertEqual(self.storage.pointer(), self.old)
        self.assertEqual(self.deploy.run(self.storage.load(), False), 1)
        self.runtime.restart.assert_called_once()
        self.assertIsNotNone(self.storage.load()["pending"])

    def test_rate_limit_is_persisted_and_check_is_skipped_during_cooldown(self):
        with patch.object(ad.time, "time", return_value=500):
            self.github.head.side_effect = ad.RateLimited(900)
            self.assertEqual(self.deploy.run(self.state, False), 0)
            self.assertEqual(self.storage.load()["retry_after"], 900)
            self.github.head.reset_mock()
            self.assertEqual(self.deploy.run(self.storage.load(), False), 0)
            self.github.head.assert_not_called()


class LocalRuntimeTests(unittest.TestCase):
    def test_inner_launcher_and_validation_run_each_release_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("synthetic-candidate", "synthetic-baseline"):
                release = Path(tmp) / name
                package = release / "psa_support"
                package.mkdir(parents=True)
                (package / "__init__.py").write_text("")
                (package / "bot.py").write_text("class SupportBot: pass\n")
                (package / "cli.py").write_text(
                    "import argparse\n"
                    "def main():\n"
                    f"    argparse.ArgumentParser(description={name!r}).parse_args()\n")
                for launch_args in ((ad.LAUNCH, str(release), "--help"),
                                    (ad.VALIDATE, str(release), ad.LAUNCH)):
                    with self.subTest(release=name, validation=launch_args[0] == ad.VALIDATE):
                        result = subprocess.run([sys.executable, "-I", "-B", "-c", *launch_args],
                                                env=ad.CLEAN_ENV, capture_output=True, text=True, timeout=10)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn(name, result.stdout)

    def test_inner_launcher_rejects_package_outside_expected_package_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp)
            (release / "psa_support.py").write_text("")
            result = subprocess.run([sys.executable, "-I", "-B", "-c", ad.LAUNCH, str(release), "--help"],
                                    env=ad.CLEAN_ENV, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Unexpected support package path", result.stderr)

    def test_drop_in_reexecs_with_canonical_release_and_same_arguments(self):
        entry = next(line for line in (DEPLOY / "psa-support.service.d/10-autodeploy.conf")
                     .read_text().splitlines() if line.startswith("ExecStart=/"))
        argv = shlex.split(entry.removeprefix("ExecStart="))
        self.assertEqual(argv[:4], [ad.PYTHON, "-I", "-B", "-c"])
        self.assertEqual(tuple(argv[5:]), ad.BOT_ARGS)
        release = ad.STATE / "releases" / ("d" * 64)
        with patch.object(ad.Path, "resolve", return_value=release) as resolve, \
                patch.object(os, "execv") as execv, patch.object(sys, "argv", ["-c", *ad.BOT_ARGS]):
            exec(argv[4], {})
        resolve.assert_called_once_with(strict=True)
        self.assertEqual(execv.call_args.args[1],
                         (sys.executable, "-I", "-B", "-c", ad.LAUNCH, str(release), *ad.BOT_ARGS))

    def test_ready_requires_current_pid_invocation_and_exact_line(self):
        runtime = ad.Runtime()
        digest = "d" * 64
        argv = [ad.PYTHON, "-I", "-B", "-c", ad.LAUNCH, str(ad.STATE / "releases" / digest), *ad.BOT_ARGS]
        cmdline = b"\0".join(os.fsencode(arg) for arg in argv) + b"\0"
        with patch.object(runtime, "instance", return_value=NEW_INSTANCE), \
                patch.object(ad.Path, "open", side_effect=lambda *a, **kw: io.BytesIO(cmdline)), \
                patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0, READY_LINE + "\n")) as cmd:
            self.assertIsNone(runtime.ready(digest, previous=(NEW_INSTANCE[0], "1")))
            cmd.assert_not_called()
            self.assertIsNone(runtime.ready("e" * 64))
            cmd.assert_not_called()
            self.assertEqual(runtime.ready(digest, previous=ORIGINAL_INSTANCE), NEW_INSTANCE)
            self.assertIn("_SYSTEMD_INVOCATION_ID=" + NEW_INSTANCE[0], cmd.call_args.args[0])
            self.assertIn("_PID=" + NEW_INSTANCE[1], cmd.call_args.args[0])
            cmd.return_value = subprocess.CompletedProcess([], 0, READY_LINE + " extra\n")
            self.assertIsNone(runtime.ready(digest))

    def test_readiness_timeout_is_bounded(self):
        runtime = ad.Runtime()
        clock = iter([0, 0, 76])
        with patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(ad.time, "monotonic", side_effect=lambda: next(clock)), \
                patch.object(ad.time, "sleep"), patch.object(runtime, "ready", return_value=None):
            with self.assertRaisesRegex(ad.DeployError, "timed out"):
                runtime.restart("d" * 64, ORIGINAL_INSTANCE)

    def test_success_requires_full_observation_of_one_invocation(self):
        runtime = ad.Runtime()
        clock = iter([0, 0, 10, 21, 21, 22, 22])
        with patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(ad.time, "monotonic", side_effect=lambda: next(clock)), \
                patch.object(ad.time, "sleep") as sleep, \
                patch.object(runtime, "ready", return_value=NEW_INSTANCE), \
                patch.object(runtime, "instance", return_value=NEW_INSTANCE) as instance:
            runtime.restart("d" * 64, ORIGINAL_INSTANCE)
            self.assertEqual((sleep.call_count, instance.call_count), (2, 2))

    def test_validation_uses_isolated_unprivileged_transient_unit(self):
        runtime = ad.Runtime()
        release = ad.STATE / "releases" / ("d" * 64)
        with patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0)) as command:
            runtime.validate(release)
        argv = command.call_args.args[0]
        for property in (
            "User=psa-support", "Group=psa-support", "PrivateNetwork=yes", "StandardOutput=null",
            "TemporaryFileSystem=/opt:ro /var:ro /run:ro /proc:ro",
            "InaccessiblePaths=-/etc/psa-support.json -/etc/psa-support.env",
            f"BindReadOnlyPaths={ad.INSTALL / '.venv'} {release}",
        ):
            self.assertIn("--property=" + property, argv)
        self.assertIn("-i", argv)
        self.assertEqual(argv[-7:], [ad.PYTHON, "-I", "-B", "-c", ad.VALIDATE, str(release), ad.LAUNCH])
        self.assertFalse(command.call_args.kwargs["output"])

    def test_bot_must_stay_active_after_readiness(self):
        runtime = ad.Runtime()
        with patch.object(ad, "command", return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(ad.time, "sleep"), patch.object(runtime, "ready", return_value=NEW_INSTANCE), \
                patch.object(runtime, "instance", return_value=None):
            with self.assertRaisesRegex(ad.DeployError, "exited during observation"):
                runtime.restart("d" * 64, ORIGINAL_INSTANCE)


if __name__ == "__main__":
    unittest.main()
