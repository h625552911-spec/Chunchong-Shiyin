# SPDX-License-Identifier: MPL-2.0
"""Use a placeholder notice and no interpreter: never accept terms for the caller."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.name == "nt", "Windows batch launchers")
class PortableConditionsTest(unittest.TestCase):
    def test_first_run_and_stdio(self):
        with tempfile.TemporaryDirectory(prefix="terms & space ") as tmp:
            root = Path(tmp)
            for name in ("accept-runtime-terms.bat", "start-mcp.bat", "ocs.bat"):
                shutil.copyfile(Path(__file__).resolve().parents[1] / name, root / name)
            for name in ("python/LICENSE.txt", "licenses/python-runtime/Windows-crtlicense.txt",
                         "WINDOWS-RUNTIME.txt"):
                p = root / name
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_text("INERT TEST FIXTURE", encoding="ascii")

            def run(*args, answer=b""):
                return subprocess.run(["cmd.exe", "/d", "/c", *args], cwd=root, input=answer,
                                      capture_output=True, timeout=8)

            entry = "accept-runtime-terms.bat"
            for command in (("ocs.bat", "list"), ("start-mcp.bat",)):
                result = run(*command, answer=b"Y")
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(entry.encode(), result.stderr)
            self.assertEqual(run(entry, answer=b"N").returncode, 2)
            self.assertFalse((root / "data").exists())
            result = run(entry, answer=b"Y")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"INERT TEST FIXTURE", result.stdout)
            self.assertEqual(run(entry, "--check").returncode, 0)
            self.assertEqual(run(entry).stdout, b"")
            (root / "data/windows-runtime-v1.accepted").write_bytes(b"")
            self.assertEqual(run(entry, "--check").returncode, 2)
            (root / "WINDOWS-RUNTIME.txt").unlink()
            self.assertEqual(run(entry, answer=b"Y").returncode, 1)
