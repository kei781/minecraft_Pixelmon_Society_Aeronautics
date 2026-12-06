"""Filesystem and failure-path checks for the server-only pause add-on stager.

The fixture replaces production SHA pins with synthetic bytes. Its inventory
wrapper still checks every actual JAR byte; only the two inline production
identity checks receive fixture-only pinned values after that check succeeds.
"""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("empty_pause_stage", ROOT / "tools/stage_empty_pause.py")
stage = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = stage
SPEC.loader.exec_module(stage)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class EmptyPauseStagingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "server"
        mods = self.root / "mods"
        mods.mkdir(parents=True)
        self.addon = self.root / "candidate" / stage.NAME
        self.addon.parent.mkdir()
        addon_data = b"synthetic empty pause add-on"
        self.addon.write_bytes(addon_data)
        self.original_jars = {}
        special = ("PSA-Item-Lock-1.0.jar", "PSA-Datapack-Sync-Compat-0.1.jar")
        names = [*special, *(f"base-{i:03}.jar" for i in range(stage.BASE_COUNT - 2))]
        for name in names:
            data = ("fixture " + name).encode()
            (mods / name).write_bytes(data)
            self.original_jars[name] = sha(data)
        gate = b"#!/bin/sh\nif [ -e running ]; then echo Running; else echo Stopped; fi\n"
        original = {
            "server-control.sh": gate,
            ".psa-forge-candidate.json": b'{"top_level_mod_jars":316}\n',
            ".psa-mods.sha256": "".join(
                f"{self.original_jars[name]}  mods/{name}\n" for name in names).encode(),
        }
        for name, data in original.items():
            (self.root / name).write_bytes(data)
        self.original = {name: sha(data) for name, data in original.items()}
        actual_inventory = stage.inventory

        def fixture_inventory(root, count):
            checks = actual_inventory(root, count)
            if count == stage.BASE_COUNT:
                # The production stager pins these two real JARs by immutable SHA.
                # A synthetic fixture cannot reproduce those preimages.
                checks["mods/PSA-Item-Lock-1.0.jar"] = (
                    "7ea8a2f122a1e08f6a69119a7c7221091f2b897fc597d68c72818ae8f5890ef1")
                checks["mods/PSA-Datapack-Sync-Compat-0.1.jar"] = (
                    "02ef84d99f5cbd086624403160a6e0ba4cd2c87516874692f1e1cdcc4f5d948d")
            return checks

        declaration = {**stage.DECLARATION, "sha256": sha(addon_data)}
        patched_gate = gate + b"# 317-mod gate fixture\n"
        for mocked in (
            patch.object(stage, "BASE", self.original),
            patch.object(stage, "ADDON_HASH", sha(addon_data)),
            patch.object(stage, "DECLARATION", declaration),
            patch.object(stage, "inventory", side_effect=fixture_inventory),
            patch.object(stage, "patched_script", return_value=patched_gate),
        ):
            mocked.start()
            self.addCleanup(mocked.stop)
        self.actual_inventory = actual_inventory

    def assert_original_jars(self):
        self.assertEqual({p.name: stage.digest(p) for p in (self.root / "mods").glob("*.jar")
                          if p.name != stage.NAME}, self.original_jars)

    def assert_baseline_restored(self):
        self.assertEqual({name: stage.digest(self.root / name) for name in self.original},
                         self.original)
        self.assert_original_jars()
        self.assertEqual(len(list((self.root / "mods").glob("*.jar"))), stage.BASE_COUNT)
        self.assertFalse((self.root / "mods" / stage.NAME).exists())
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.actual_inventory(self.root, stage.BASE_COUNT)

    def tree_hashes(self):
        return {str(p.relative_to(self.root)): stage.digest(p)
                for p in self.root.rglob("*") if p.is_file()}

    @contextmanager
    def held_control_lock(self):
        # Separate process proves the lock excludes an independent server start.
        code = ("import fcntl,sys; f=open(sys.argv[1], 'a+b'); "
                "fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); sys.stdin.read()")
        holder = subprocess.Popen(
            [sys.executable, "-c", code, str(self.root / ".psa-control.lock")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertEqual(holder.stdout.readline(), b"held\n")
            yield
        finally:
            holder.stdin.close()
            try:
                holder.wait(timeout=5)
            except subprocess.TimeoutExpired:
                holder.kill()
                holder.wait(timeout=5)
            holder.stdout.close()
            holder.stderr.close()
            self.assertEqual(holder.returncode, 0)

    def test_stopped_round_trip_preserves_all_316_original_jars(self):
        stage.preflight(self.root, self.addon)
        stage.apply(self.root, self.addon)
        self.assertEqual(len(list((self.root / "mods").glob("*.jar"))), stage.TARGET_COUNT)
        self.assertEqual(stage.digest(self.root / "mods" / stage.NAME), sha(self.addon.read_bytes()))
        self.assert_original_jars()
        self.actual_inventory(self.root, stage.TARGET_COUNT)
        profile = json.loads((self.root / ".psa-forge-candidate.json").read_text())
        self.assertEqual(profile["top_level_mod_jars"], stage.TARGET_COUNT)
        self.assertEqual(profile["empty_pause_compatibility"], stage.DECLARATION)
        stage.rollback(self.root)
        self.assert_baseline_restored()

    def test_changed_baseline_and_addon_hash_are_rejected_without_mutation(self):
        (self.root / "server-control.sh").write_bytes(b"changed baseline\n")
        with self.assertRaisesRegex(ValueError, "Live baseline changed"):
            stage.preflight(self.root, self.addon)
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.assertFalse((self.root / "mods" / stage.NAME).exists())
        self.root.joinpath("server-control.sh").write_bytes(
            b"#!/bin/sh\nif [ -e running ]; then echo Running; else echo Stopped; fi\n")
        self.addon.write_bytes(b"wrong add-on")
        with self.assertRaisesRegex(ValueError, "Pinned empty pause add-on differs"):
            stage.preflight(self.root, self.addon)
        self.assert_baseline_restored()

    def test_changed_or_extra_mod_jar_is_rejected_before_mutation(self):
        target = self.root / "mods" / "base-000.jar"
        prior = target.read_bytes()
        target.write_bytes(b"changed mod")
        with self.assertRaisesRegex(ValueError, "Mod checksum differs"):
            stage.preflight(self.root, self.addon)
        target.write_bytes(prior)
        extra = self.root / "mods" / "unlisted.jar"
        extra.write_bytes(b"unlisted")
        with self.assertRaisesRegex(ValueError, "Mod JAR inventory differs"):
            stage.preflight(self.root, self.addon)
        extra.unlink()
        self.assert_baseline_restored()

    def test_running_server_is_rejected_before_backup_or_addon(self):
        (self.root / "running").touch()
        with self.assertRaisesRegex(ValueError, "Stop the owned server"):
            stage.apply(self.root, self.addon)
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.assertFalse((self.root / "mods" / stage.NAME).exists())
        self.assertEqual({name: stage.digest(self.root / name) for name in self.original},
                         self.original)
        self.assert_original_jars()

    def test_partial_backup_copy_failure_preserves_baseline(self):
        def fail_copy(_source, destination):
            Path(destination).write_bytes(b"partial backup")
            raise OSError("disk full during backup")

        with patch.object(stage.shutil, "copy2", side_effect=fail_copy):
            with self.assertRaisesRegex(OSError, "disk full"):
                stage.apply(self.root, self.addon)
        self.assert_baseline_restored()

    def test_atomic_stage_write_failure_restores_baseline(self):
        original_write = stage.atomic_write
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("atomic write interrupted")
            return original_write(*args, **kwargs)

        with patch.object(stage, "atomic_write", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "atomic write interrupted"):
                stage.apply(self.root, self.addon)
        self.assert_baseline_restored()

    def test_interrupted_rollback_keeps_backup_and_retries_safely(self):
        stage.apply(self.root, self.addon)
        original_write = stage.atomic_write
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("rollback interrupted")
            return original_write(*args, **kwargs)

        with patch.object(stage, "atomic_write", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "rollback interrupted"):
                stage.rollback(self.root)
        self.assertTrue((self.root / stage.BACKUP).is_dir())
        self.assertEqual(stage.digest(self.root / "mods" / stage.NAME), sha(self.addon.read_bytes()))
        self.assert_original_jars()
        stage.rollback(self.root)
        self.assert_baseline_restored()

    def test_lock_holder_rejects_apply_and_rollback_without_mutation(self):
        with self.held_control_lock():
            before = self.tree_hashes()
            with self.assertRaisesRegex(ValueError, "control lock"):
                stage.apply(self.root, self.addon)
            self.assertEqual(self.tree_hashes(), before)
        self.assert_baseline_restored()

        stage.apply(self.root, self.addon)
        with self.held_control_lock():
            before = self.tree_hashes()
            with self.assertRaisesRegex(ValueError, "control lock"):
                stage.rollback(self.root)
            self.assertEqual(self.tree_hashes(), before)
        self.assertTrue((self.root / stage.BACKUP).is_dir())
        stage.rollback(self.root)
        self.assert_baseline_restored()

    def test_rollback_rejects_tampered_gate_backup_addon_mod_and_extra_jar(self):
        stage.apply(self.root, self.addon)
        targets = (
            ("staged gate", self.root / "server-control.sh", "Staged or backup files changed"),
            ("backup", self.root / stage.BACKUP / "server-control.sh", "Staged or backup files changed"),
            ("add-on", self.root / "mods" / stage.NAME, "Staged add-on changed"),
            ("original mod", self.root / "mods" / "base-000.jar", "Original mod changed"),
        )
        for label, path, error in targets:
            with self.subTest(label=label):
                original = path.read_bytes()
                path.write_bytes(original + b"\n# changed\n")
                try:
                    before = self.tree_hashes()
                    with self.assertRaisesRegex(ValueError, error):
                        stage.rollback(self.root)
                    self.assertEqual(self.tree_hashes(), before)
                    self.assertTrue((self.root / stage.BACKUP).is_dir())
                finally:
                    path.write_bytes(original)
        extra = self.root / "mods" / "unlisted.jar"
        extra.write_bytes(b"another mod")
        try:
            before = self.tree_hashes()
            with self.assertRaisesRegex(ValueError, "Mod JAR inventory differs"):
                stage.rollback(self.root)
            self.assertEqual(self.tree_hashes(), before)
        finally:
            extra.unlink()
        self.assert_original_jars()
        stage.rollback(self.root)
        self.assert_baseline_restored()

    def test_apply_restore_failure_preserves_backup_for_rollback_retry(self):
        original_write = stage.atomic_write
        calls = 0

        def fail_stage_and_restore(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls in (2, 3):
                raise OSError("stage and restoration interrupted")
            return original_write(*args, **kwargs)

        with patch.object(stage, "atomic_write", side_effect=fail_stage_and_restore):
            with self.assertRaisesRegex(OSError, "stage and restoration interrupted"):
                stage.apply(self.root, self.addon)
        self.assertTrue((self.root / stage.BACKUP).is_dir())
        self.assertEqual(stage.digest(self.root / "mods" / stage.NAME), sha(self.addon.read_bytes()))
        self.assert_original_jars()
        self.assertEqual(len(list((self.root / "mods").glob("*.jar"))), stage.TARGET_COUNT)
        stage.rollback(self.root)
        self.assert_baseline_restored()


if __name__ == "__main__":
    unittest.main()
