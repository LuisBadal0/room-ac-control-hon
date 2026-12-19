# Security and privacy

## Password storage and authentication

**Remember me is off by default for new sign-ins.** Enabling it stores your actual
hOn email and password, together with program preferences, in
`%LOCALAPPDATA%\RoomACControl\state.dpapi`. Windows DPAPI encrypts this file for
your Windows user account. Session tokens are kept in memory, not saved to disk.
When the app used hOn's current sign-in (see below), Remember me also saves that
session's id in the same encrypted file, so the next start can continue the session
instead of sending the password again. **Sign out** removes it from this computer.

DPAPI is not protection against malware or other programs running as your
Windows user: those programs can decrypt the saved password. The password also
exists in process memory during authentication. Only enable automatic sign-in
on a Windows account you trust. Existing remembered accounts retain their
previous opt-in. **Sign out** removes saved credentials and resets Remember me;
it retains program preferences. If saved data cannot be decrypted, the app
requires sign-in rather than falling back to plaintext storage.

The room temperature history (one reading every ten minutes, for seven days: room
and outside temperature, humidity, target and whether the AC was on) is kept in
`%LOCALAPPDATA%\RoomACControl\history.dpapi`, encrypted the same way. It is
keyed by a hash of the account email and never sent anywhere.

Credentials are passed to the third-party **pyhOn** library, which authenticates
with hOn over HTTPS. You therefore trust both the app and its dependencies with
your credentials. The current integration uses password-based authentication;
it does not claim to implement token-only remembered sign-in.

pyhOn implements hOn's older sign-in, which goes first unless you choose the new one
in **Settings › Sign-in**. When it fails or lists no appliances, or when you chose the
new one, the app itself (`cloud_login.py`) uses the sign-in of the current hOn app, over HTTPS to
`api-iot.he.services`. Like the hOn app, it sends the email and password in the
request address; the app never logs that address. It then renews the session
with its id. If hOn ends the session while the app runs, the app sends the password
again on its own at most once an hour, and stops if hOn refuses it. After hOn says
it is limiting sign-ins, the app sends no password for 15 minutes, even if it is
restarted: the end of that pause is kept in `state.dpapi`.

The older sign-in sends the password each time the app signs in. With the new one
chosen, the older one is only used when the new one cannot be reached.

Room AC Control is not an official hOn app, and Haier has objected to unofficial
clients. No report of an account being banned for using one was found (checked
December 2026), but Haier could restrict access at any time.

## Private vulnerability reports

GitHub private vulnerability reporting is enabled for this repository. Submit
reports directly through the [private security report form](https://github.com/LuisBadal0/room-ac-control-hon/security/advisories/new).
The repository owner is [LuisBadal0](https://github.com/LuisBadal0).

Never post passwords, tokens, device serial numbers, saved state files or raw
cloud responses in public issues. A private report should explain the affected
version, reproduction steps and impact using dummy credentials where possible.
Do not send your real password or encrypted state file even in a private report.

## Dependency and binary verification

Supported setup/build scripts install a complete Windows dependency lock with
SHA-256 verification and wheels only. They install local source separately with
dependency resolution and isolated build downloads disabled. See
[build verification](docs/BUILD_VERIFICATION.md). Python, pip, Windows and the
upstream packages themselves remain part of the trust boundary. Hashes ensure
approved artifacts are used; they do not prove those artifacts are harmless.

Portable releases include `SHA256SUMS.txt` and a `BUILD-MANIFEST.json` describing
the source commit, source hashes, dependency versions and signature status.
A local manifest/checksum is publisher-provided information, not an independent
proof that a binary corresponds to its source. Older releases are unsigned and
have no build attestation. New local builds also remain unsigned unless a valid
code-signing certificate is supplied.

The active Windows workflow pins actions to full commit SHAs and attests each
release's ZIP, MSI and Setup.exe with GitHub build provenance. A PR build or
local build does not create a release attestation. Verify an attested release
file with `gh attestation verify <file> --repo LuisBadal0/room-ac-control-hon`.
Attestation establishes build provenance, not a complete security audit or
byte-for-byte reproducibility.

## Diagnostics and network behavior

Diagnostics are limited to the last 100 events in memory: UTC timestamps,
predefined event codes and approved error categories. They contain no exception
messages/tracebacks, email, password, tokens, device names/identifiers, local
paths, authentication URLs or raw cloud payloads. They are cleared on exit.
Potentially sensitive third-party logging is suppressed without globally
disabling application logging.

Use **Export diagnostics** on the login screen or **Diagnostics** in the Updates window
to choose a local JSON file. Nothing is automatically written or uploaded.
Review the report before sharing; event times reveal when failures happened.

The app uses the hOn cloud for authentication, status and control. Like the hOn
app, it also asks hOn's weather service for the forecast at the location saved
with the AC, identifying the AC by its MAC address, at most every 15 minutes
while signed in. Only the forecast values are kept, in memory; the place name and
coordinates in the answer are discarded. It runs no
local network server, opens no router ports and collects no telemetry.

The app, portable or installed, also contacts GitHub to check for updates:
shortly after it starts and about once a day, unless **Check for updates
automatically** is turned off in the Updates window. A check downloads only
`update-v2.json` and its signature from this repository's latest release. It sends
no account, device or usage information beyond what any HTTPS request reveals
(IP address and a fixed `RoomACControl-Updater` user agent). An update is
installed only after the person clicks **Update**, and only if:

- `update-v2.json` verifies with RSA-PSS SHA-256 against the public key built into
  the app. The private key exists only as the `UPDATE_SIGNING_KEY` secret of the
  `release` environment (only `main`, after the maintainer approves the run)
  and an offline backup kept by the maintainer. In CI only the `sign` job reads
  it. That job can only read the repository and deletes the key file however
  its step ends; the `release` job, which publishes, never sees the key.
  Versions before 0.13.2 read `update.json`, signed with a key retired after it
  was exposed and no longer kept in CI; it only ever offers them 0.13.2. Every
  release republishes 0.13.2's copy unchanged, checked against SHA-256 hashes
  fixed in the workflow.
- its version is newer than the installed one, so a signed older release cannot
  downgrade the app;
- every downloaded file matches the size and SHA-256 signed in `update-v2.json`.
  A portable copy downloads the ZIP. A copy installed with the MSI downloads
  the MSI, and one installed with Setup.exe downloads the MSI and Setup.exe.
- the new version passes its own `--self-test`, including the updater's
  signature check, before anything is replaced. A portable copy unpacks the
  ZIP next to the current version, refusing unsafe paths. An installed copy
  unpacks the app from the MSI into a scratch folder with `msiexec /a`, which
  installs and registers nothing.

Two small helpers in `%LOCALAPPDATA%\RoomACControl\updates` finish the update
after the app has exited. Paths reach them only through environment variables.

- `apply-update.cmd`, for a portable copy, renames `runtime\RoomACControl` to
  `RoomACControl.old` and the new copy into place, then starts it. If an old
  copy from an earlier update cannot be removed, the current one goes to
  `RoomACControl.old-<number>` instead. If either rename fails, it restores the
  previous folder. The next start removes the copies set aside.
- `install-update.cmd`, for an installed copy, runs the verified installer
  silently: `msiexec /i` for an MSI install, or Setup.exe with `/quiet`. Both
  are per-user and need no administrator rights. Windows Installer rolls back
  a failed installation, so the previous version stays. Just before running
  the installer, the helper checks its SHA-256 against the signed manifest
  again (with `certutil`, or PowerShell's `Get-FileHash` if that is blocked),
  because that folder is the user's to write to, and runs nothing if the file
  changed or cannot be checked. On a PC that blocks both tools, the app asks
  for the update to be downloaded from the releases page instead. This catches
  a file replaced or damaged after the download; it is no defence against a
  program already running as the same user, which could change the helper
  itself. The installer's log,
  `install.log`, stays in that folder after a failure and is removed after the
  next successful update. It lists local paths, so review it before sharing.

Someone who controls both the signing key and the release page could ship a
malicious update. The key is not kept apart from the maintainer's GitHub
account: it is a secret of the `release` environment, so whoever takes over that
account could change the workflow on `main`, approve a release run and publish a
signed update. In-app updates are therefore only as safe as that account's
sign-in. Source checkouts and the offline preview never check or install
updates.

Menus, timer previews, status refresh and offline tests do not operate the AC.
Live **Set** and **Stop** timer buttons, and the **Schedules** window, create,
update, pause or cancel schedules in hOn's authenticated cloud scheduling
service. Scheduled commands include the
AC identifier and selected settings; they are held by hOn and survive closing
the application or signing out. Timer status and returned command payloads
stay in process memory and are excluded from diagnostics. Use **Stop** to
cancel a saved timer. The PC does not run a local timer scheduler. See the
[user guide](docs/USER_GUIDE.md).

## Supported versions

Only the latest release receives security fixes.
