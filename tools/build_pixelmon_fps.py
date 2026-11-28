#!/usr/bin/env python3
"""Build the separate client visuals and server ambient-cry add-ons from pinned inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from build_pixelmon_render import (CLIENT, CLIENT_SHA256, classpath_inventory,
                                   compile_java, package_jar, verify_inputs)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compat/pixelmon-fps"
PIXELMON_NAME = "Pixelmon-1.20.1-9.2.3-universal.jar"
PIXELMON_SHA256 = "8f2777f5a7cd2b5fc48ac3f5531d434af4120c7d40adc9929d5a3737c404246a"
OCULUS_NAME = "oculus-mc1.20.1-1.8.0.jar"
OCULUS_SHA256 = "0945df0cba0f62b3901dd80c3268e5311b770ece78c78037a45db12ac0425fef"


def build(libraries, pixelmon, oculus, java_home, output_dir):
    libraries, pixelmon, oculus, java_home, output_dir = map(Path, (libraries, pixelmon, oculus, java_home, output_dir))
    if pixelmon.name != PIXELMON_NAME:
        raise ValueError("Exact Pixelmon 9.2.3 filename required")
    verify_inputs(pixelmon.parent, {PIXELMON_NAME: PIXELMON_SHA256})
    if oculus.name != OCULUS_NAME:
        raise ValueError("Exact Oculus 1.8.0 filename required")
    verify_inputs(oculus.parent, {OCULUS_NAME: OCULUS_SHA256})
    client = verify_inputs(libraries, {CLIENT: CLIENT_SHA256})[0]
    javac = java_home / "bin/javac"
    if not os.access(javac, os.X_OK):
        raise ValueError("Java 17 compiler required")
    import subprocess
    if not subprocess.check_output([str(javac), "-version"], text=True).strip().startswith("javac 17."):
        raise ValueError("Java 17 compiler required")
    paths, inventory = classpath_inventory(libraries, [client, *sorted(libraries.rglob("*.jar"))], [pixelmon, oculus])
    classpath = os.pathsep.join(map(str, paths))
    result = {"pixelmon_sha256": PIXELMON_SHA256, "oculus_sha256": OCULUS_SHA256,
              "minecraft_client_sha256": CLIENT_SHA256,
              "compiler": "javac 17", "classpath": inventory, "outputs": {}}
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="psa-pixelmon-fps-build-") as scratch:
        for side, name, config in (
            ("client", "PSA-Pixelmon-Field-Visuals-0.1.0.jar", "psa-pixelmon-field-visuals.mixins.json"),
            ("server", "PSA-Pixelmon-Ambient-Cry-0.1.0.jar", "psa-pixelmon-ambient-cry.mixins.json"),
        ):
            classes = Path(scratch) / (side + "-classes")
            compile_java(javac, sorted((SOURCE / side).rglob("*.java")), classpath, classes, scratch)
            result["outputs"][side] = package_jar(
                classes, SOURCE / side / "resources", output_dir / name,
                prefix="dev/psa/pixelmonfps/" + side + "/", config=config)
            result["outputs"][side]["name"] = name
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libraries", required=True)
    parser.add_argument("--pixelmon", required=True)
    parser.add_argument("--oculus", required=True)
    parser.add_argument("--java-home", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--receipt", required=True)
    args = parser.parse_args()
    receipt = Path(args.receipt)
    if receipt.exists() or receipt.is_symlink():
        raise ValueError("Fresh receipt required")
    result = build(args.libraries, args.pixelmon, args.oculus, args.java_home, args.output_dir)
    result["source_sha256"] = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(SOURCE.rglob("*")) if path.is_file()
    }
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({side: data["sha256"] for side, data in result["outputs"].items()}))


if __name__ == "__main__":
    main()
