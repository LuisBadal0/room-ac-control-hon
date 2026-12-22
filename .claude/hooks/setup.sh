#!/usr/bin/env bash
# SessionStart hook for Claude Code (.claude/settings.json) and Codex
# (.codex/hooks.json): install the project's dependencies when a session starts,
# so local and cloud sessions (where ~/.claude and ~/.codex are not available)
# begin ready. Install from the lockfile. Start services here too if the project
# needs them; cloud environments cache files, not running processes.
#
# A new worktree has no .venv, and the other hooks need it, so this creates it first
# (about a minute). One without pip was interrupted halfway: creating it again completes
# it. Everything stays in .venv, which Git ignores.
set -u

SETUP_COMMAND="{ .venv/Scripts/python.exe -m pip --version || py -3 -m venv .venv; } && .venv/Scripts/python.exe tools/install_dependencies.py --dev"

[ -z "$SETUP_COMMAND" ] && exit 0

# The repository root, wherever the session started.
cd "$(dirname "$0")/../.." || exit 0

if [ ! -x .venv/Scripts/python.exe ] && ! command -v py > /dev/null; then
  echo "This checkout has no .venv, and the Python launcher (py) to create it is missing. The format hook and the checks before you stop fail without it. On Windows, install Python 3.11 or newer with Tkinter, then run these two commands:"
  echo '.\tools\Setup.ps1'
  echo '.venv\Scripts\python.exe tools/install_dependencies.py --dev'
  echo "The locked dependencies are for Windows only: on another system, tell the owner that the checks could not run."
  exit 0
fi

if ! output=$(bash -c "$SETUP_COMMAND" 2>&1); then
  # Printed to stdout so the agent sees it as session context.
  echo "Project setup failed ($SETUP_COMMAND). Fix it before other work:"
  printf '%s\n' "$output" | tail -n 30
fi
exit 0
