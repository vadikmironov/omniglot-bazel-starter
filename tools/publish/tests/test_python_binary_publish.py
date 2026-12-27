"""Starts the published Python application of this package from its tar.gz."""

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path


class PythonBinaryPublishTest(unittest.TestCase):
    def test_starts_with_its_own_python(self) -> None:
        windows = sys.platform == "win32"
        if not windows and shutil.which("unzip") is None:
            self.skipTest("the application needs unzip")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp).resolve()
            with tarfile.open(Path(__file__).parent / "_test_python_binary_publish_tar.tar.gz") as tar:
                tar.extractall(folder / "app", filter="tar")
            env = {"PATH": os.environ["PATH"], "TMPDIR": str(folder)}
            if windows:
                # A PATH without Python: the launcher starts any python.exe that it finds.
                root = os.environ["SYSTEMROOT"]
                env = {"PATH": rf"{root}\System32", "SYSTEMROOT": root, "TEMP": str(folder), "TMP": str(folder)}
            program = folder / "app" / ("fake_python_app" + (".exe" if windows else ".pyz"))
            output = subprocess.run(
                [program, "one", "two words"], env=env, check=True, stdout=subprocess.PIPE, text=True
            )

        app, python, *arguments = output.stdout.splitlines()
        self.assertEqual(arguments, ["one", "two words"])
        # On macOS, the application does not unpack itself into TMPDIR.
        runfiles = Path(app).parents[4]
        self.assertTrue(Path(python).is_relative_to(runfiles), f"{python} is not in {runfiles}")


if __name__ == "__main__":
    unittest.main()
