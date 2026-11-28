#!/usr/bin/env python3
"""Build the disposable client FPS observer; never include it in player exports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from build_pixelmon_render import (CLIENT, CLIENT_SHA256, classpath_inventory,
                                   compile_java, package_jar, verify_inputs)
from build_pixelmon_fps import PIXELMON_NAME, PIXELMON_SHA256, OCULUS_NAME, OCULUS_SHA256

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tests/forge-pixelmon-fps-probe"


def build(libraries, pixelmon, oculus, java_home, output):
    libraries, pixelmon, oculus, java_home, output = map(
        Path, (libraries, pixelmon, oculus, java_home, output))
    if pixelmon.name != PIXELMON_NAME or oculus.name != OCULUS_NAME:
        raise ValueError("Exact Pixelmon and Oculus input names required")
    verify_inputs(pixelmon.parent, {PIXELMON_NAME: PIXELMON_SHA256})
    verify_inputs(oculus.parent, {OCULUS_NAME: OCULUS_SHA256})
    client = verify_inputs(libraries, {CLIENT: CLIENT_SHA256})[0]
    javac = java_home / ("bin/javac.exe" if os.name == "nt" else "bin/javac")
    import subprocess
    if not subprocess.check_output([str(javac), "-version"], text=True).strip().startswith("javac 17."):
        raise ValueError("Java 17 compiler required")
    paths, inventory = classpath_inventory(libraries,
            [client, *sorted(libraries.rglob("*.jar"))], [pixelmon, oculus])
    with tempfile.TemporaryDirectory(prefix="psa-fps-probe-build-") as scratch:
        classes = Path(scratch) / "classes"
        compile_java(javac, sorted(SOURCE.rglob("*.java")),
                     os.pathsep.join(map(str, paths)), classes, scratch)
        result = package_jar(classes, SOURCE / "resources", output,
                             prefix="dev/psa/pixelmonfpsprobe/",
                             config="psa-pixelmon-fps-probe.mixins.json")
    result.update(disposable_probe=True, never_player_export=True, classpath=inventory,
                  source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in sorted(SOURCE.rglob("*")) if p.is_file()})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("libraries", "pixelmon", "oculus", "java-home", "output"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.libraries, args.pixelmon, args.oculus,
                           args.java_home, args.output), indent=2))
