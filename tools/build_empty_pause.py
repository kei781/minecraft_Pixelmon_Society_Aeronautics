#!/usr/bin/env python3
"""Build the dedicated-server pause module from pinned Minecraft/Forge inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from build_pixelmon_render import compile_java, package_jar

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compat/empty-pause"
SERVER_NAME = "server-1.20.1-20230612.114412-srg.jar"
SERVER_SHA256 = "cba463381db0c98d6da71ab879c8eee4e66146cb1af5449cf1525f159f56bba2"
FORGE_RELATIVE = "net/minecraftforge/forge/1.20.1-47.4.20/forge-1.20.1-47.4.20-universal.jar"
FORGE_SHA256 = "3b203ea6105326b8a6d7bea8327c2793dbffbaa8e574c9c6626fe6d787591874"
NAME = "PSA-Empty-Server-Pause-0.1.0.jar"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checked(path, name, digest):
    if path.is_symlink() or not path.is_file() or path.name != name or sha256(path) != digest:
        raise ValueError("Pinned input differs: " + str(path))
    return path


def build(libraries, server_jar, java_home, output):
    libraries, server_jar, java_home, output = map(Path, (libraries, server_jar, java_home, output))
    checked(server_jar, SERVER_NAME, SERVER_SHA256)
    forge = checked(libraries / FORGE_RELATIVE, Path(FORGE_RELATIVE).name, FORGE_SHA256)
    javac = java_home / "bin/javac"
    if not os.access(javac, os.X_OK):
        raise ValueError("Java 17 compiler required")
    version = subprocess.check_output([str(javac), "-version"], text=True).strip()
    if not version.startswith("javac 17."):
        raise ValueError("Java 17 compiler required")
    paths = [server_jar, forge, *sorted(p for p in libraries.rglob("*.jar") if p != forge)]
    classpath = os.pathsep.join(map(str, paths))
    with tempfile.TemporaryDirectory(prefix="psa-empty-pause-build-") as scratch:
        classes = Path(scratch) / "classes"
        compile_java(javac, sorted(SOURCE.rglob("*.java")), classpath, classes, scratch)
        built = package_jar(classes, SOURCE / "resources", output,
                            prefix="dev/psa/emptypause/", config="psa-empty-pause.mixins.json")
    return {"output": str(output), "sha256": built["sha256"], "entries": built["entries"],
            "compiler": version, "server_sha256": SERVER_SHA256, "forge_sha256": FORGE_SHA256,
            "source_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in sorted(SOURCE.rglob("*")) if p.is_file()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libraries", type=Path, required=True)
    parser.add_argument("--server-jar", type=Path, required=True)
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.libraries, args.server_jar, args.java_home, args.output), indent=2))


if __name__ == "__main__":
    main()
