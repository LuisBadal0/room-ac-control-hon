# Project workflow

Create a new branch before implementing each feature or fix:

- `feature/<descriptive-name>` for new features.
- `fix/<descriptive-name>` for bug fixes.

Use lowercase names with hyphens. Keep each branch focused on its change and
do not implement changes directly on `main`. Publish changes on their branch
and open a pull request for review; merge only when the user requests it.

Install the developer checks with
`.venv\Scripts\python.exe tools/install_dependencies.py --dev`. Before pushing, run
`.venv\Scripts\python.exe -m ruff format src tests tools`,
`.venv\Scripts\python.exe -m ruff check src tests tools` and
`.venv\Scripts\python.exe -m mypy`; CI runs all three. CI also measures coverage
over the unit tests and smoke checks together and fails below `fail_under` in
`pyproject.toml` (see CONTRIBUTING.md for the local commands).
`tests/test_pyhon_contract.py` checks the app against pyhOn with a public,
anonymized archive in `tests/fixtures/pyhon/`; never add archives from a real account.

Build with `tools/Build.ps1` (portable ZIP, then the MSI and Setup.exe via
`tools/build_installers.py`, which needs the .NET SDK). Run tests with
`.venv\Scripts\python.exe -m unittest discover -s tests -v`. Run the UI smoke checks with
`.venv\Scripts\python.exe tests/run_smoke.py`. Save a picture of the offline
preview with `.venv\Scripts\python.exe tools/preview_capture.py <file.png>`
(`--screen login`, `--room 1`, `--theme dark`, `--language pt-PT`). The
`.claude/skills/verify` skill lists the order of these checks and which smoke
check matches each module; follow it before saying a change is done.
Agent hooks run in Claude Code (`.claude/settings.json`) and Codex (`.codex/hooks.json`):
`.claude/hooks/setup.sh` installs the dev dependencies when a session starts,
`.claude/hooks/ruff_after_edit.py` runs ruff format, then ruff check, after every edit to
a Python file in `src`, `tests` or `tools`, and `.claude/hooks/run-checks.sh` runs ruff,
mypy and the unit tests before the agent stops, sending it back if they fail. Codex asks
to trust the project's hooks the first time (`/hooks`). `REVIEW.md`
says what a review looks for; run `/code-review` before opening a pull request. The app version
lives in `pyproject.toml`, `src/room_ac_control/__init__.py`,
`packaging/version_info.txt` and `README.md`; `tests/test_version.py` checks them.
Releases are batched, and this overrides the global rule that every user-facing
pull request bumps the version. A user-facing pull request adds a bullet under
**Unreleased** in `CHANGELOG.md` and keeps the version. A separate release pull
request (`chore/release-x.y.z`, titled `Release x.y.z (vx.y.z)`) bumps the version,
choosing MAJOR, MINOR or PATCH from everything under **Unreleased**, and renames that
section to `[x.y.z] - YYYY-MM-DD` with a new empty **Unreleased** above it. Release
only when the user asks. CI publishes the section as the release notes
(`tools/release_notes.py`, checked by `tests/test_version.py`), after the owner
approves the `release` environment run. The update-signing key is a secret of
that environment (required reviewer: the owner; `main` only), read only by the
`sign` job, which can only read the repository; the `release` job publishes and
never sees the key.

Update a locked Python dependency with
`.venv\Scripts\python.exe tools/update_lock.py <name>==<version>` (it refuses
releases newer than 14 days); `tests/test_dependency_pins.py` checks that
`requirements.txt` matches `requirements.lock`.

Keep credentials, account data, generated runtimes and local previews out of Git. Keep real
credentials outside the project folder too: `.claude/settings.json` stops Claude's file
tools and simple shell reads (`cat`, `head`, `tail`) of secret files, but a script or a
search can still open them, and Codex has no such rules.
Verify AC controls with offline fixtures; do not send real AC commands in tests.
