"""The PostToolUse hook formats Python files edited by Claude Code or Codex."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "ruff_after_edit.py"
UNFORMATTED = "x = {  'a':1 }\n"
FORMATTED = 'x = {"a": 1}\n'


def run_hook(payload):
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


class RuffHookTest(unittest.TestCase):
    def setUp(self):
        self.files = []

    def tearDown(self):
        for path in self.files:
            path.unlink(missing_ok=True)

    def scratch(self, name):
        # The process id keeps two runs in one checkout from sharing a file.
        path = ROOT / "tests" / f"_hook_{name}_{os.getpid()}_tmp.py"
        path.write_text(UNFORMATTED, encoding="utf-8")
        self.files.append(path)
        return path

    def test_formats_the_file_claude_code_edits(self):
        path = self.scratch("claude")
        result = run_hook({"tool_name": "Edit", "tool_input": {"file_path": str(path)}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_text(encoding="utf-8"), FORMATTED)

    def test_formats_the_files_a_codex_patch_adds_and_updates(self):
        added = self.scratch("codex_added")
        updated = self.scratch("codex_updated")
        patch = (
            "*** Begin Patch\n"
            f"*** Add File: {added.name}\n+x\n"
            f"*** Update File: {updated.name}\n@@\n+y\n"
            "*** Delete File: gone.py\n"
            "*** End Patch"
        )
        result = run_hook({"cwd": str(ROOT / "tests"), "tool_name": "apply_patch", "tool_input": {"command": patch}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(added.read_text(encoding="utf-8"), FORMATTED)
        self.assertEqual(updated.read_text(encoding="utf-8"), FORMATTED)

    def test_ignores_files_outside_the_checked_folders(self):
        result = run_hook({"tool_name": "Write", "tool_input": {"file_path": str(ROOT / "README.md")}})
        self.assertEqual((result.returncode, result.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
