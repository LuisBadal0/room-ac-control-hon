"""PostToolUse hook for Claude Code and Codex: format and lint Python files right after
they are edited.

Reads the hook payload on stdin. Claude Code names the edited file in `file_path`; a
Codex `apply_patch` names its files in "*** Add File:", "*** Update File:" and
"*** Move to:" lines, relative to the session's `cwd`. For each .py file under src/,
tests/ or tools/ it runs `ruff format` and then `ruff check`. Lint errors go to stderr
with exit code 2, which the agent gets back so it fixes them before moving on.
Anything else (other files, ruff missing) exits 0 and stays silent.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKED = ("src", "tests", "tools")


PATCH_FILE_LINES = ("*** Add File: ", "*** Update File: ", "*** Move to: ")


def edited_files(payload):
    """The files the tool call changed."""
    data = payload.get("tool_input") or {}
    raw = data.get("file_path") or (payload.get("tool_response") or {}).get("filePath")
    if raw:
        return [Path(raw)]
    if payload.get("tool_name") != "apply_patch":
        return []
    cwd = Path(payload.get("cwd") or ROOT)
    patch = data.get("command") or ""
    return [
        cwd / line[len(prefix) :].strip()
        for line in patch.splitlines()
        for prefix in PATCH_FILE_LINES
        if line.startswith(prefix)
    ]


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    status = 0
    for path in edited_files(payload):
        status = max(status, check_file(path.resolve()))
    return status


def check_file(path):
    if path.suffix != ".py" or not path.is_file():
        return 0
    try:
        relative = path.relative_to(ROOT)
    except ValueError:
        return 0
    if relative.parts[0] not in CHECKED:
        return 0
    ruff = [sys.executable, "-m", "ruff"]
    try:
        subprocess.run([*ruff, "format", "--quiet", str(relative)], cwd=ROOT, check=False)
        result = subprocess.run(
            [*ruff, "check", "--output-format", "concise", str(relative)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    except OSError:
        return 0
    if result.returncode == 1:
        print(f"ruff check found problems in {relative}:\n{result.stdout.strip()}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
