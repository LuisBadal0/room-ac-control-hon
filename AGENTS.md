# Agent instructions

## Workflow

- Never commit to `main`. Branch from `main` as `feature/`, `fix/`, `chore/` or
  `docs/` plus a lowercase, hyphenated name. Keep one focused change per branch.
- Open a pull request using the template (Changes, Checks, Version). Merge only
  when the owner asks; merges are squash merges.
- Releases are batched. A PR that changes what users get adds a bullet under
  **Unreleased** in `CHANGELOG.md` and keeps the version.
- Release only when the owner asks: a release PR on `chore/release-x.y.z`,
  titled `Release x.y.z (vx.y.z)`, bumps the four version files (below) and
  renames **Unreleased** to `[x.y.z] - YYYY-MM-DD`, with a new, empty
  **Unreleased** above it. Merging it builds; after the owner approves the
  `release` environment run, CI signs the update manifest (`update-v2.json`)
  and publishes the release, with the notes from `tools/release_notes.py`
  (checked by `tests/test_version.py`).
- Never commit secrets, account data or build output.
- Keep credentials, account data, generated runtimes and local previews out of
  Git. Keep real secrets outside the project folder. The deny rules in
  `.claude/settings.json` stop Claude's file tools and simple shell reads
  (`cat`, `head`, `tail`) of secret files, but a script or a search such as
  `grep -r` can still open them, and Codex has no such rules.

## Verification

- Before saying a change is done, use the `verify` skill
  (`.claude/skills/verify/SKILL.md`): run the fast checks, then run the project
  and use the change as a user would. The skill lists the order of the checks
  and which smoke check matches each module. Report what you ran and what it
  showed in the PR's **Checks** section, including what was not verified.
- Never say a check passed without running it in this session and showing
  its output.
- For a bug, first reproduce it with a test that fails, then fix it and show
  the same test passing.
- Prefer tests that use the feature end to end. For code with clear rules
  (parsing, encoding, money, migrations), add property tests.
- Never skip a failing or flaky test, add sleeps, or retry until it passes. If
  you cannot find the cause, say so.
- A change never loosens its own checks: don't weaken, skip or delete tests,
  or change CI, hooks or `REVIEW.md`, to make it pass. Changes to CI, hooks and
  `REVIEW.md` get their own PR. New tests for the change belong in the same PR,
  and so do updates to tests for behaviour it changes on purpose; **Checks**
  says why each existing test changed.
- After three failed rounds of fixing the same problem, stop and ask the owner.
- Reviews follow `REVIEW.md`. Before opening a pull request that changes logic in
  code, CI, hooks or scripts, run `/code-review high` once, on the finished diff,
  plus `/security-review` when it touches credentials, network code, the updater,
  packaging or CI. Fix each finding, or say in **Checks** why it stays, then rerun
  the tests. Review again only when a fix changed the approach.
- Don't review documentation, text, version bumps or files copied unchanged from
  the project template. Say in **Checks** that the review was skipped, and why.
- Hooks in `.claude/settings.json` (Claude Code) and `.codex/hooks.json`
  (Codex) run the same scripts: `.claude/hooks/setup.sh` creates `.venv` if it
  is missing and installs the dev dependencies when a session starts,
  `.claude/hooks/ruff_after_edit.py` runs ruff format then ruff check after each
  edit to a Python file in `src`, `tests` or `tools`, and
  `.claude/hooks/run-checks.sh` runs ruff, mypy and the unit tests before the
  agent stops with uncommitted changes or commits it hasn't pushed, sending it
  back if they fail. Codex asks to trust the hooks the first time (`/hooks`).
  After changing a hook, run `bash .claude/hooks/test-hooks.sh` and the unit
  tests.
  `.claude/settings.json` also denies Claude the usual ways to force-push; never
  force-push in another way either.

## Project

Room AC Control for hOn is a Windows desktop controller for air conditioners
connected to hOn accounts, including supported Haier units: set the room
temperature, switch modes, run comfort presets and keep the latest AC status
on the computer. `Start Room AC Control.cmd` is the main launcher for source
and portable versions; the application code and runtime artwork live in
`src/room_ac_control/`, setup, launch and build scripts in `tools/`, the
Windows bundle recipe, build requirements and WiX installer recipes in
`packaging/`, offline regression and Windows UI checks in `tests/`, and the
user guide, preview and asset provenance in `docs/`. `runtime/RoomACControl/`,
`releases/` and `.venv/` are generated or local and stay out of Git.

## Commands

| Task  | Command |
|-------|---------|
| Setup | `.\tools\Setup.ps1`, then `.venv\Scripts\python.exe tools/install_dependencies.py --dev` |
| Run   | `.venv\Scripts\python.exe -m room_ac_control --preview dashboard` |
| Test  | `.venv\Scripts\python.exe -m ruff format src tests tools`, `.venv\Scripts\python.exe -m ruff check src tests tools`, `.venv\Scripts\python.exe -m mypy`, `.venv\Scripts\python.exe -m unittest discover -s tests -v`, `.venv\Scripts\python.exe tests/run_smoke.py` |
| Build | `tools/Build.ps1` |

Save a picture of the offline preview with
`.venv\Scripts\python.exe tools/preview_capture.py <file.png>` (`--screen login`,
`--room 1`, `--theme dark`, `--language pt-PT`).

CI measures coverage over the unit tests and smoke checks together and fails
below `fail_under` in `pyproject.toml` (see CONTRIBUTING.md for the local
commands). To measure it locally, run both suites under coverage and combine
them: `.venv\Scripts\python.exe -m coverage run -m unittest discover -s tests`,
`.venv\Scripts\python.exe -m coverage run tests/run_smoke.py`,
`.venv\Scripts\python.exe -m coverage combine` and
`.venv\Scripts\python.exe -m coverage report`.

Update a locked Python dependency with
`.venv\Scripts\python.exe tools/update_lock.py <name>==<version>`;
`tests/test_dependency_pins.py` checks that `requirements.txt` matches
`requirements.lock`.

## Version files

`pyproject.toml`, `src/room_ac_control/__init__.py`,
`packaging/version_info.txt` and `README.md`; `tests/test_version.py` checks
them.

## Project rules

- `tests/test_pyhon_contract.py` checks the app against pyhOn with a public,
  anonymized archive in `tests/fixtures/pyhon/`; never add archives from a real
  account.
- Verify AC controls with offline fixtures; do not send real AC commands in
  tests.
- The update-signing key is a secret of the `release` environment (required
  reviewer: the owner; `main` only), read only by the `sign` job, which can
  only read the repository; the `release` job publishes and never sees the key.
- `tools/update_lock.py` refuses releases newer than 14 days.
