"""Compile and run the Minecraft-free field visual settings contract on JDK 17."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "compat/pixelmon-fps/client/FieldVisualSettings.java"
CHECK = ROOT / "tests/java/FieldVisualSettingsCheck.java"


class FieldVisualSettingsTest(unittest.TestCase):
    def test_jdk17_settings_contract(self):
        java_home = os.environ.get("JAVA_HOME")
        java = str(Path(java_home) / "bin/java") if java_home else shutil.which("java")
        javac = str(Path(java_home) / "bin/javac") if java_home else shutil.which("javac")
        self.assertTrue(java and javac, "JDK 17 is required; the test must not skip")
        version = subprocess.run([javac, "-version"], capture_output=True, text=True, check=True)
        self.assertTrue(version.stdout.strip().startswith("javac 17."), version.stdout + version.stderr)
        with tempfile.TemporaryDirectory(prefix="psa-field-settings-check-") as scratch:
            subprocess.run([javac, "--release", "17", "-d", scratch, str(SETTINGS), str(CHECK)], check=True)
            result = subprocess.run(
                [java, "-cp", scratch, "dev.psa.pixelmonfps.client.FieldVisualSettingsCheck",
                 str(Path(scratch) / "fixture")],
                capture_output=True, text=True, check=True,
            )
        self.assertEqual(result.stdout.strip(), "FIELD_VISUAL_SETTINGS_OK")


if __name__ == "__main__":
    unittest.main()
