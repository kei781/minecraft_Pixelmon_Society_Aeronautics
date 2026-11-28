#!/usr/bin/env python3
"""Guarded server-side add-on staging and rollback; never starts/stops Minecraft."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = {
    "server-control.sh": "7ce640acf92d3ee74367d498b84386ce3e5b6064eafce960565beca115b6c325",
    ".psa-forge-candidate.json": "1fda6ea72cf847d6db2a4c02633dbbe9349ee5ff1c8dcea9f3995ccc68e75804",
    ".psa-mods.sha256": "c1a6516dc4bc1d383aef05815248c3bb89af2d9b23308dbf3820be49747cb09f",
}
NAME = "PSA-Pixelmon-Ambient-Cry-0.1.0.jar"
ADDON_HASH = "435802ad81ae97b1f8c5cefb93c0ab79d06fdafe82a5b04ef798aefed72ba5fa"
DECLARATION = {"path": "mods/" + NAME, "sha256": ADDON_HASH,
               "server_only": True, "source": "compat/pixelmon-fps/server"}
BACKUP = ".psa-pixelmon-ambient-cry-backup"
PATCH = Path(__file__).resolve().parents[1] / "deployment/server-control-ambient-cry.patch"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Regular file required: " + str(path))


def inventory(root, wanted_count):
    mods = root / "mods"
    if root.is_symlink() or mods.is_symlink() or not mods.is_dir():
        raise ValueError("Regular server and mods directories required")
    lines = (root / ".psa-mods.sha256").read_text().splitlines()
    if len(lines) != wanted_count:
        raise ValueError("Unexpected checksum inventory length")
    checks = {}
    for line in lines:
        wanted, sep, name = line.partition("  ")
        if not sep or len(wanted) != 64 or not name.startswith("mods/") or name in checks:
            raise ValueError("Malformed mod checksum inventory")
        path = root / name
        if path.parent != mods:
            raise ValueError("Nested mod path not allowed")
        regular(path)
        if digest(path) != wanted:
            raise ValueError("Mod checksum differs: " + name)
        checks[name] = wanted
    actual = {"mods/" + p.name for p in mods.iterdir() if p.suffix == ".jar"}
    if actual != set(checks):
        raise ValueError("Mod JAR inventory differs from checksum list")
    return checks


def stopped(root):
    result = subprocess.run(["bash", str(root / "server-control.sh"), "status"],
                            cwd=root, capture_output=True, text=True, check=True)
    if result.stdout.strip() != "Stopped":
        raise ValueError("Stop the owned server before staging or rollback")


def patched_script(original):
    regular(PATCH)
    with tempfile.TemporaryDirectory(prefix="psa-fps-gate-") as scratch:
        target = Path(scratch) / "server-control.sh"
        target.write_bytes(original)
        subprocess.run(["patch", "-p1", "-i", str(PATCH)], cwd=scratch,
                       check=True, capture_output=True, text=True)
        return target.read_bytes()


def atomic_write(path, content, mode=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".psa-fps-", delete=False) as temp:
        temporary = Path(temp.name)
        temp.write(content)
    try:
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def preflight(root, addon):
    for name, wanted in BASE.items():
        path = root / name
        regular(path)
        if digest(path) != wanted:
            raise ValueError("Live baseline changed: " + name)
    checks = inventory(root, 315)
    profile = json.loads((root / ".psa-forge-candidate.json").read_text())
    if profile.get("top_level_mod_jars") != 315 or profile.get("pixelmon_ambient_cry_compatibility") is not None:
        raise ValueError("Expected 315-mod item-lock baseline")
    if checks.get("mods/PSA-Item-Lock-1.0.jar") != "7ea8a2f122a1e08f6a69119a7c7221091f2b897fc597d68c72818ae8f5890ef1":
        raise ValueError("Pinned item-lock missing")
    if checks.get("mods/PSA-Datapack-Sync-Compat-0.1.jar") != "02ef84d99f5cbd086624403160a6e0ba4cd2c87516874692f1e1cdcc4f5d948d":
        raise ValueError("Pinned datapack-sync missing")
    regular(addon)
    if addon.name != NAME or digest(addon) != ADDON_HASH:
        raise ValueError("Pinned ambient cry add-on differs")
    if (root / "mods" / NAME).exists() or (root / BACKUP).exists():
        raise ValueError("Add-on or backup already exists")
    new_gate = patched_script((root / "server-control.sh").read_bytes())
    profile["top_level_mod_jars"] = 316
    profile["pixelmon_ambient_cry_compatibility"] = DECLARATION
    new_profile = (json.dumps(profile, indent=2, ensure_ascii=False) + "\n").encode()
    new_checks = ((root / ".psa-mods.sha256").read_bytes()
                  + (ADDON_HASH + "  mods/" + NAME + "\n").encode())
    return {"server-control.sh": new_gate,
            ".psa-forge-candidate.json": new_profile,
            ".psa-mods.sha256": new_checks}


def apply(root, addon):
    prepared = preflight(root, addon)
    stopped(root)
    backup = root / BACKUP
    backup.mkdir(mode=0o700)
    try:
        for name in BASE:
            shutil.copy2(root / name, backup / name)
        shutil.copy2(addon, root / "mods" / NAME)
        for name, data in prepared.items():
            atomic_write(root / name, data, mode=(root / name).stat().st_mode & 0o777)
        inventory(root, 316)
        current = json.loads((root / ".psa-forge-candidate.json").read_text())
        if current["pixelmon_ambient_cry_compatibility"] != DECLARATION:
            raise ValueError("Staged declaration differs")
        (backup / "staged-sha256.json").write_text(json.dumps({n: digest(root / n) for n in BASE}, indent=2) + "\n")
    except BaseException:
        for name in BASE:
            saved = backup / name
            if saved.is_file():
                atomic_write(root / name, saved.read_bytes(), mode=saved.stat().st_mode & 0o777)
        (root / "mods" / NAME).unlink(missing_ok=True)
        shutil.rmtree(backup)
        raise
    print("Staged 316th server add-on with pinned gate. Start only after coordination.")


def rollback(root):
    stopped(root)
    backup = root / BACKUP
    if backup.is_symlink() or not backup.is_dir():
        raise ValueError("Owned backup missing")
    recorded = json.loads((backup / "staged-sha256.json").read_text())
    for name in BASE:
        regular(root / name)
        regular(backup / name)
        if digest(root / name) != recorded[name] or digest(backup / name) != BASE[name]:
            raise ValueError("Staged or backup files changed: " + name)
    addon = root / "mods" / NAME
    regular(addon)
    if digest(addon) != ADDON_HASH:
        raise ValueError("Staged add-on changed")
    inventory(root, 316)
    for name in BASE:
        atomic_write(root / name, (backup / name).read_bytes(), mode=(backup / name).stat().st_mode & 0o777)
    addon.unlink()
    inventory(root, 315)
    shutil.rmtree(backup)
    print("Restored exact 315-mod item-lock baseline. Start only after coordination.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight", metavar="ADDON_JAR")
    group.add_argument("--apply", metavar="ADDON_JAR")
    group.add_argument("--rollback", action="store_true")
    parser.add_argument("--server-root", required=True)
    args = parser.parse_args()
    root = Path(args.server_root).absolute()
    if args.rollback:
        rollback(root)
    elif args.preflight:
        preflight(root, Path(args.preflight))
        print("Exact 315-mod baseline and add-on verified; no changes made.")
    else:
        apply(root, Path(args.apply))


if __name__ == "__main__":
    main()
