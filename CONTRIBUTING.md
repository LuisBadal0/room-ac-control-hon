# Contributing

## Set up

Use Windows and Python 3.11 or newer; Python 3.13 is used for the portable
build. Run `tools/Setup.ps1`, then install the developer checks once with
`.venv\Scripts\python.exe tools/install_dependencies.py --dev` (hash-verified
from `packaging/requirements-dev.lock`).

## Run

`.venv\Scripts\python.exe -m room_ac_control --preview dashboard` runs a preview
with fictional rooms. To look at a visible change,
`.venv\Scripts\python.exe tools/preview_capture.py preview.png` opens the
offline preview with fictional rooms, saves a picture of the window and closes
it (see `--help` for the login screen, the second room, the dark theme and
Portuguese).

## Test

Before submitting a change, format with
`.venv\Scripts\python.exe -m ruff format src tests tools`, then run
`.venv\Scripts\python.exe -m ruff check src tests tools`,
`.venv\Scripts\python.exe -m mypy` (it checks the cloud, saved-state and update
modules listed in `pyproject.toml`) and
`.venv\Scripts\python.exe -m unittest discover -s tests -v`. Run the UI checks
with `.venv\Scripts\python.exe tests/run_smoke.py`; it runs every
`tests/*_smoke.py` script and fails if any fails. They use offline fixtures or
disposable credentials. Never make automated tests operate a real AC or read a
user's saved account.

To measure test coverage, run both suites under coverage and combine them:
`.venv\Scripts\python.exe -m coverage run -m unittest discover -s tests`, then
`.venv\Scripts\python.exe -m coverage run tests/run_smoke.py`,
`.venv\Scripts\python.exe -m coverage combine` and
`.venv\Scripts\python.exe -m coverage report`. CI does the same and fails below the `fail_under` value in
`pyproject.toml`.

`tests/test_pyhon_contract.py` runs a public, anonymized hOn archive
(`tests/fixtures/pyhon/`) through pyhOn and the app; when it fails after a
pyhOn update, the update changed something the app depends on.

## Code layout

Keep cloud work on the worker thread and UI changes on Tk's main thread.
Preserve reported state separately from pending edits. Preview mode, login and
status refresh must not send AC commands. Validate saved settings against
current device capabilities before applying them.

The cloud side is split by job: `ac_model.py` reads what an AC reports and
supports (the device snapshot, controls, sensors and alerts), `ac_commands.py`
sends power, settings and preset commands, and `controller.py` holds
`Controller`: the session, refresh, timers and weather. `controller` still
re-exports the model and command names.

Updates are split the same way: `update_release.py` reads the signed manifest
and downloads, unpacks and self-tests a release; `update_install.py` finds how
this copy was installed and starts the helper that swaps folders or runs the
installer; `updates.py` holds `Updater` and re-exports the rest, so
`updates.<name>` (and patching it in tests) keeps working.

The main window lives in `src/room_ac_control/dashboard/`. `app.py` holds
`App`: building the window, device state, staged edits and the event loop.
`App` inherits the rest from mixins:

- `session.py`: sign-in, the connected dashboard and sign-out;
- `status.py`: manual and automatic refresh, commands and discarding edits;
- `window.py`: minimize, restore, close, the notification-area icon and
  failures (the icon itself is `tray.py`, and its Ambient right-click menu is
  `tray_menu.py`);
- `canvas.py`: drawing;
- `controls.py`: pointer and menu input;
- `schedule_actions.py`: timers and schedules;
- `preferences.py`: language, appearance and updates.

The fixed grid values are in `layout.py`. Put new dashboard code in the mixin
for its area rather than back in `app.py`.

All functions lives in `src/room_ac_control/functions_view/`:

- `view.py`: the `FunctionsView` window, header, search, tabs, scrolling and
  footer;
- one mixin per tab: `settings_tab.py`, `everyday_tab.py`, `maintenance_tab.py`
  and `schedules_tab.py`, with the Everyday use preset sheet in
  `preset_sheet.py`;
- `sheets.py`: bottom sheets shared with the dashboard;
- `model.py`: tab, preset and search logic without Tk.

Many views import inside methods. `tests/test_imports.py` resolves every
import, so a wrong relative path fails without opening the screen.

## Dependencies

Use the hash-verified setup/build scripts rather than unverified
`pip install -e .`. Dependency changes must update all transitive pins and
approved wheel hashes in `requirements.lock`,
`packaging/requirements-build.lock` and, for developer tools,
`packaging/requirements-dev.lock`. Review hashes against the official package
index and test in a fresh Windows virtual environment. Action changes must use
full upstream commit SHAs. See [build verification](docs/BUILD_VERIFICATION.md).

Dependabot (`.github/dependabot.yml`) opens weekly pull requests for GitHub
Actions and the pins in `requirements.txt`, and monthly ones for the WiX tool,
which stays on 5.x: WiX 7 requires accepting its Open Source Maintenance Fee
EULA, which this project does not do. Each update waits 14 days after a
release. A Python bump from Dependabot changes only `requirements.txt`, so
`tests/test_dependency_pins.py` fails until the locks match: check out its
branch and run
`.venv\Scripts\python.exe tools/update_lock.py <name>==<version>`, which writes
the SHA-256 of every PyPI wheel for that version into each lock that pins it.
Add any new transitive dependency by hand, then run `tools/Setup.ps1` and the
tests.

## Verify

Before opening a pull request, run the change as a user would and write what
you ran and saw in **Checks**. For agents this is the `verify` skill in
`.claude/skills/verify/`. The hooks run the same scripts in Claude Code
(`.claude/settings.json`) and Codex (`.codex/hooks.json`):
`.claude/hooks/setup.sh` creates `.venv` if it is missing and installs
dependencies when an agent session starts, `.claude/hooks/ruff_after_edit.py`
formats and lints each edited Python file, and `.claude/hooks/run-checks.sh`
runs the fast checks whenever the agent finishes with uncommitted changes or
commits it hasn't pushed, sending it back to fix failures (CI checks what is
pushed, once it has a pull request). Codex asks you to trust the project's hooks
the first time, and again after they change (`/hooks`). On Windows both run the shell scripts with Git Bash, which must
be installed, and the format hook with the project's `.venv` Python. Agents
sometimes write files with shell commands, which aren't formatted on edit, so
`run-checks.sh` also runs `ruff format --check`. `bash
.claude/hooks/test-hooks.sh` tests `run-checks.sh`; the unit tests cover the
other two. Reviews follow [REVIEW.md](REVIEW.md); add a rule there when a bug
reaches a release. Change it, CI or hooks in their own pull request. Tests for a
change go in the same pull request as the change.

## Branches and pull requests

- Branch from `main`: `feature/<name>`, `fix/<name>`, `chore/<name>` or
  `docs/<name>`, lowercase and hyphenated. One focused change per branch.
- Open a pull request and fill in the template: **Changes**, **Checks** and
  **Version**. CI must pass. Pull requests are squash-merged and the branch is
  deleted.
- If users will notice the change, add a bullet under **Unreleased** in
  `CHANGELOG.md`, written for them, under **Added**, **Changed**, **Fixed** or
  **Removed**. Leave the version alone.

## Versions and releases

The version follows semantic versioning and lives in `pyproject.toml`,
`src/room_ac_control/__init__.py`, `packaging/version_info.txt` and
`README.md`; `tests/test_version.py` checks they match.

Releases are batched. Every pull request that changes what users get adds a
bullet under **Unreleased** in `CHANGELOG.md`, written for people using the app,
and leaves the version alone. When the maintainer decides to release, a
separate pull request on `chore/release-x.y.z`, titled `Release x.y.z (vx.y.z)`,
does the rest:

- It bumps the version. Any breaking change makes it MAJOR, any new feature
  MINOR, and fixes alone PATCH.
- It renames **Unreleased** to `[x.y.z] - YYYY-MM-DD` and adds a new empty
  **Unreleased** above it.

Merging it publishes one release with all of those changes, once the maintainer
approves the `release` environment run, which signs the update manifest and
publishes. CI turns the section into the GitHub release notes
(`tools/release_notes.py`), followed by GitHub's list of merged pull requests.
The build fails if the current version has no dated section with at least one
bullet.

Only the push to `main` that changes the version publishes it: pull requests
merged while a release waits for approval, or after its run failed, only build.
If the release run fails, re-run its failed jobs, or all jobs when more than a
day has passed, as the signed manifest is kept for one day. If it can no longer
be re-run, or needs a fix merged first, run **Windows build** by hand on `main`
(Actions → Run workflow), after cancelling the earlier run if it still waits
for approval. That publishes `main` as it is then, if the current version has no
release yet and after the same approval, so check first that the version's notes
still describe it.

For a local build run `tools/Build.ps1` and inspect the app, the runtime
self-test report, the ZIP and, when the .NET SDK is installed, the MSI and
Setup.exe from `tools/build_installers.py`. Test an installer with
`msiexec /i <file>.msi /qn` and remove it with `msiexec /x <file>.msi /qn`; both
are per-user and leave your saved settings alone.

## CI

CI is active in `.github/workflows/windows.yml`. Pull requests run the offline
checks (`tests`) and the Windows packaging (`package`) at the same time, then
try the new installers on a clean computer (`installer-update`). The `build`
check, which `main` requires, passes only when `tests` and `package` both
passed. Both pin the exact Python version the app ships with. `installer-update`
uses the 3.13 already on the runner, which starts about 45 seconds sooner.
Workflow changes require GitHub workflow
permissions; actions must remain pinned to full upstream commit SHAs.

## What not to commit

Do not commit credentials, device serial numbers, cloud payload dumps, personal
screenshots, local shortcuts, virtual environments or generated binaries. Issue
reports should describe steps to reproduce and sanitize any logs or
screenshots.

Keep real credentials outside the project folder. `.claude/settings.json`
denies Claude Code the obvious ways of reading secret files (its file tools and
commands like `cat`), but a script or a search can still open them, and Codex
has no such rules. On macOS, Linux and WSL2, Claude Code's sandbox can enforce
this for every command (`sandbox.filesystem.denyRead`); on native Windows it
doesn't run.
