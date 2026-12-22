"""The SessionStart hook prepares .venv, also in a new worktree that has none.

A copy of the hook runs in a made-up project with a stand-in for the Python launcher, so
nothing is installed."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "setup.sh"
GIT_BASH = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
INSTALL = "python tools/install_dependencies.py --dev"

# Stands in for the environment's Python: records its arguments and fails when asked to.
PYTHON = """#!/bin/bash
[ "$*" != "-m pip --version" ] || exit 0
echo "python $*" >> calls
[ ! -f broken ] || { echo "Could not reach pypi.org"; exit 1; }
"""
# What an interrupted `py -3 -m venv .venv` leaves: Python without pip.
UNFINISHED = """#!/bin/bash
echo "No module named pip"
exit 1
"""
# Stands in for `py`: creates .venv as `py -3 -m venv .venv` does.
LAUNCHER = """#!/bin/bash
echo "py $*" >> calls
mkdir -p .venv/Scripts
cp python-stand-in .venv/Scripts/python.exe
chmod +x .venv/Scripts/python.exe
"""


@unittest.skipUnless(sys.platform == "win32" and GIT_BASH.exists(), "The project's environment is for Windows")
class SetupHookTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "my project"
        (self.project / ".claude" / "hooks").mkdir(parents=True)
        shutil.copy(HOOK, self.project / ".claude" / "hooks")
        self.write("python-stand-in", PYTHON)

    def write(self, name, text):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def run_hook(self, launcher=True):
        """The hook's output, which the agent reads, and the commands it ran."""
        self.write("bin/unrelated", "")
        if launcher:
            self.write("bin/py", LAUNCHER)
        # Only the stand-in and Git Bash's own tools: never this computer's Python.
        script = 'PATH="$PWD/bin:/usr/bin"; bash .claude/hooks/setup.sh'
        result = subprocess.run(
            [str(GIT_BASH), "--noprofile", "--norc", "-c", script],
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.project / "calls"
        return result.stdout, calls.read_text().splitlines() if calls.exists() else []

    def test_a_new_worktree_gets_its_environment(self):
        output, calls = self.run_hook()
        self.assertEqual(calls, ["py -3 -m venv .venv", INSTALL])
        self.assertEqual(output, "")

    def test_an_existing_environment_is_kept_and_updated(self):
        self.write(".venv/Scripts/python.exe", PYTHON)
        output, calls = self.run_hook()
        self.assertEqual(calls, [INSTALL])
        self.assertEqual(output, "")

    def test_an_unfinished_environment_is_completed(self):
        self.write(".venv/Scripts/python.exe", UNFINISHED)
        output, calls = self.run_hook()
        self.assertEqual(calls, ["py -3 -m venv .venv", INSTALL])
        self.assertEqual(output, "")

    def test_without_python_the_agent_is_told_how_to_prepare(self):
        """With the documented commands, which run in PowerShell too."""
        output, calls = self.run_hook(launcher=False)
        self.assertEqual(calls, [])
        self.assertIn(r".\tools\Setup.ps1", output)
        self.assertIn(r".venv\Scripts\python.exe tools/install_dependencies.py --dev", output)

    def test_a_failed_install_is_reported_with_its_output(self):
        self.write("broken", "")
        output, calls = self.run_hook()
        self.assertEqual(calls, ["py -3 -m venv .venv", INSTALL])
        self.assertIn("Project setup failed", output)
        self.assertIn("Could not reach pypi.org", output)


if __name__ == "__main__":
    unittest.main()
