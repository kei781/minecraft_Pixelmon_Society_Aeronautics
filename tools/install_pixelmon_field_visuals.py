#!/usr/bin/env python3
"""Install or remove the pinned client add-on in a stopped v22 Prism game directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

PIXELMON = ("Pixelmon-1.20.1-9.2.3-universal.jar",
            "8f2777f5a7cd2b5fc48ac3f5531d434af4120c7d40adc9929d5a3737c404246a")
RENDER = ("PSA-Pixelmon-Render-Compat-0.2.0.jar",
          "61ecf134a3cec353171d31eb076e650512bbf6ae6b21f92a24976b968e028997")
ADDON = ("PSA-Pixelmon-Field-Visuals-0.3.0.jar",
         "22d26af57846cdbe4d974508508693b09bb539160360664ef372886c9b237399")
RECEIPT = ".psa-pixelmon-field-visuals-install.json"
MANIFEST_SHA256 = "f1bf4434e2baa5d6940c3cefc172c9c6d6fd33b1b449fe5d1d36a291ed890316"


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Regular file required: " + str(path))


def verify_game(game, installed):
    mods = game / "mods"
    if game.is_symlink() or mods.is_symlink() or not mods.is_dir():
        raise ValueError("Regular Prism minecraft game directory required")
    names = sorted(p.name for p in mods.iterdir() if p.suffix.lower() == ".jar")
    manifest_path = Path(__file__).with_name("pixelmon-v22-mods-sha256.json")
    regular(manifest_path)
    if digest(manifest_path) != MANIFEST_SHA256:
        raise ValueError("Pinned v22 manifest differs")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    originals = manifest["mods"]
    if manifest["pack_sha256"] != "6e40efba54709938b155f033ff5b7ba82f116d6cc50784e8c2680e8ca8de2563":
        raise ValueError("Wrong v22 pack manifest")
    if names != sorted([*originals, *([ADDON[0]] if installed else [])]):
        raise ValueError("Client mod inventory differs from v22")
    for name, wanted in originals.items():
        path = mods / name
        regular(path)
        if digest(path) != wanted:
            raise ValueError("Pinned v22 mod differs: " + name)
    if originals[PIXELMON[0]] != PIXELMON[1] or originals[RENDER[0]] != RENDER[1]:
        raise ValueError("Pinned Pixelmon or render compatibility differs")
    graphics = game / "config/pixelmon/graphics.yml"
    if graphics.exists():
        regular(graphics)
        value = [s.strip() for s in graphics.read_text().splitlines()
                 if s.strip().startswith("global-animation-toggle:")]
        if value != ["global-animation-toggle: true"]:
            raise ValueError("Pixelmon global animations must remain enabled")
    return names


def install(game, addon):
    names = verify_game(game, False)
    dest = game / "mods" / ADDON[0]
    receipt = game / RECEIPT
    if dest.exists() or dest.is_symlink() or receipt.exists() or receipt.is_symlink():
        raise ValueError("Add-on or receipt already exists; nothing replaced")
    regular(addon)
    if digest(addon) != ADDON[1]:
        raise ValueError("Client add-on hash mismatch")
    original = {"addon": ADDON[0], "sha256": ADDON[1], "original_mod_count": 356,
                "original_mod_filenames": names, "pixelmon_sha256": PIXELMON[1],
                "render_compat_sha256": RENDER[1]}
    with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".psa-fps-", delete=False) as tmp:
        temp = Path(tmp.name)
        with addon.open("rb") as source:
            shutil.copyfileobj(source, tmp)
    linked = False
    temp_receipt = None
    try:
        if digest(temp) != ADDON[1]:
            raise ValueError("Copied add-on differs")
        fd, receipt_name = tempfile.mkstemp(dir=game, prefix=".psa-fps-receipt-")
        os.close(fd)
        temp_receipt = Path(receipt_name)
        temp_receipt.write_bytes((json.dumps(original, indent=2) + "\n").encode("utf-8"))
        os.link(temp, dest)  # Never overwrite an existing mod.
        linked = True
        os.link(temp_receipt, receipt)  # Publish a complete receipt without replacement.
    except BaseException:
        if linked and dest.is_file() and not dest.is_symlink() and digest(dest) == ADDON[1]:
            dest.unlink()
        raise
    finally:
        temp.unlink(missing_ok=True)
        if temp_receipt is not None:
            temp_receipt.unlink(missing_ok=True)
    print("Installed one client add-on; 356 original JARs preserved. Restart Minecraft.")


def rollback(game):
    names = verify_game(game, True)
    dest = game / "mods" / ADDON[0]
    receipt = game / RECEIPT
    regular(dest)
    regular(receipt)
    state = json.loads(receipt.read_text(encoding="utf-8"))
    if state.get("sha256") != ADDON[1] or state.get("addon") != ADDON[0] or digest(dest) != ADDON[1]:
        raise ValueError("Installed add-on/receipt differs; refusing removal")
    if sorted(n for n in names if n != ADDON[0]) != state.get("original_mod_filenames"):
        raise ValueError("Original mod inventory changed; refusing removal")
    dest.unlink()
    receipt.unlink()
    print("Removed client add-on; original 356 JARs remain. Restart Minecraft.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--install", metavar="ADDON_JAR")
    group.add_argument("--rollback", action="store_true")
    parser.add_argument("--game-dir", required=True, help="Prism instance's minecraft directory")
    args = parser.parse_args()
    game = Path(args.game_dir).absolute()
    if args.install:
        install(game, Path(args.install))
    else:
        rollback(game)


if __name__ == "__main__":
    main()
