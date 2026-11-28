"""Failure-path checks for the pinned Pixelmon FPS add-on installers."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def module(name, source):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / source)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


stage = module("fps_stage", "stage_pixelmon_ambient_cry.py")
client = module("fps_client", "install_pixelmon_field_visuals.py")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ServerStageFailureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "mods").mkdir()
        self.addon = self.root / "candidate" / stage.NAME
        self.addon.parent.mkdir()
        self.addon.write_bytes(b"ambient-addon")
        checks = []
        for i in range(315):
            name = f"base-{i:03}.jar"
            content = name.encode()
            (self.root / "mods" / name).write_bytes(content)
            checks.append(f"{sha(content)}  mods/{name}\n")
        original = {
            "server-control.sh": b"original gate\n",
            ".psa-forge-candidate.json": b'{"top_level_mod_jars":315}\n',
            ".psa-mods.sha256": "".join(checks).encode(),
        }
        for name, content in original.items():
            (self.root / name).write_bytes(content)
        self.original = original
        self.prepared = {
            "server-control.sh": b"staged 316 gate\n",
            ".psa-forge-candidate.json": (json.dumps({
                "top_level_mod_jars": 316,
                "pixelmon_ambient_cry_compatibility": stage.DECLARATION,
            }) + "\n").encode(),
            ".psa-mods.sha256": original[".psa-mods.sha256"]
            + f"{sha(b'ambient-addon')}  mods/{stage.NAME}\n".encode(),
        }
        self.patches = [
            patch.object(stage, "BASE", {name: sha(data) for name, data in original.items()}),
            patch.object(stage, "ADDON_HASH", sha(b"ambient-addon")),
            patch.object(stage, "preflight", return_value=self.prepared),
            patch.object(stage, "stopped"),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def test_partial_backup_copy_never_changes_baseline(self):
        def fail_copy(source, dest):
            Path(dest).write_bytes(b"partial")
            raise OSError("disk full")

        with patch.object(stage.shutil, "copy2", side_effect=fail_copy):
            with self.assertRaises(OSError):
                stage.apply(self.root, self.addon)
        for name, content in self.original.items():
            self.assertEqual((self.root / name).read_bytes(), content)
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.assertFalse((self.root / "mods" / stage.NAME).exists())

    def test_addon_destination_collision_keeps_other_file(self):
        destination = self.root / "mods" / stage.NAME

        def collide(_source, _destination):
            destination.write_bytes(b"another writer")
            raise FileExistsError("destination appeared")

        with patch.object(stage.os, "link", side_effect=collide):
            with self.assertRaises(FileExistsError):
                stage.apply(self.root, self.addon)
        self.assertEqual(destination.read_bytes(), b"another writer")
        for name, content in self.original.items():
            self.assertEqual((self.root / name).read_bytes(), content)
        self.assertFalse((self.root / stage.BACKUP).exists())

    def test_interrupted_rollback_can_resume(self):
        stage.apply(self.root, self.addon)
        write = stage.atomic_write
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("interrupted restore")
            return write(*args, **kwargs)

        with patch.object(stage, "atomic_write", side_effect=fail_second):
            with self.assertRaises(OSError):
                stage.rollback(self.root)
        self.assertTrue((self.root / stage.BACKUP).is_dir())
        stage.rollback(self.root)
        for name, content in self.original.items():
            self.assertEqual((self.root / name).read_bytes(), content)
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.assertFalse((self.root / "mods" / stage.NAME).exists())
        stage.inventory(self.root, 315)

    def test_staging_write_failure_restores_verified_baseline(self):
        write = stage.atomic_write
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("staging write interrupted")
            return write(*args, **kwargs)

        with patch.object(stage, "atomic_write", side_effect=fail_second):
            with self.assertRaises(OSError):
                stage.apply(self.root, self.addon)
        for name, content in self.original.items():
            self.assertEqual((self.root / name).read_bytes(), content)
        self.assertFalse((self.root / stage.BACKUP).exists())
        self.assertFalse((self.root / "mods" / stage.NAME).exists())
        stage.inventory(self.root, 315)

    def test_preflight_rejects_changed_baseline_before_inventory(self):
        self.patches[2].stop()
        (self.root / "server-control.sh").write_bytes(b"changed gate\n")
        with patch.object(stage, "inventory", side_effect=AssertionError("too late")):
            with self.assertRaisesRegex(ValueError, "Live baseline changed"):
                stage.preflight(self.root, self.addon)

    def test_symlink_is_not_regular_file(self):
        link = self.root / "link"
        link.symlink_to(self.root / "server-control.sh")
        with self.assertRaisesRegex(ValueError, "Regular file required"):
            stage.regular(link)


class ClientInstallFailureTests(unittest.TestCase):
    def test_destination_collision_preserves_other_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mods").mkdir()
            addon = root / client.ADDON[0]
            addon.write_bytes(b"candidate")
            dest = root / "mods" / client.ADDON[0]

            def collide(_source, _destination):
                dest.write_bytes(b"candidate")
                raise FileExistsError("destination appeared")

            with (patch.object(client, "ADDON", (client.ADDON[0], sha(b"candidate"))),
                  patch.object(client, "verify_game", return_value=[]),
                  patch.object(client.os, "link", side_effect=collide)):
                with self.assertRaises(FileExistsError):
                    client.install(root, addon)
            self.assertEqual(dest.read_bytes(), b"candidate")
            self.assertFalse((root / client.RECEIPT).exists())

    def test_receipt_write_failure_removes_only_new_addon(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mods").mkdir()
            original = root / "mods" / "original.jar"
            original.write_bytes(b"original")
            addon = root / client.ADDON[0]
            addon.write_bytes(b"candidate")
            receipt = root / client.RECEIPT
            write = Path.write_bytes

            def fail_receipt(path, payload):
                if path.name.startswith(".psa-fps-receipt-"):
                    write(path, payload[:10])
                    raise OSError("receipt disk failure")
                return write(path, payload)

            with (patch.object(client, "ADDON", (client.ADDON[0], sha(b"candidate"))),
                  patch.object(client, "verify_game", return_value=["original.jar"]),
                  patch.object(Path, "write_bytes", fail_receipt)):
                with self.assertRaises(OSError):
                    client.install(root, addon)
            self.assertEqual(original.read_bytes(), b"original")
            self.assertFalse((root / "mods" / client.ADDON[0]).exists())
            self.assertFalse(receipt.exists())
            self.assertFalse(list(root.glob(".psa-fps-receipt-*")))


if __name__ == "__main__":
    unittest.main()
