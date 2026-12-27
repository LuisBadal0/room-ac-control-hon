# Build and release verification

## Run reviewed source

Check out the commit you intend to review, install trusted Python for Windows
with Tkinter, and run `tools/Setup.ps1`. This installs the complete
`requirements.lock` with `--require-hashes --only-binary=:all:` before installing
the local project with `--no-deps --no-build-isolation`. The launcher uses the
same verified setup when no portable runtime exists. Python 3.13.13 is used for
the portable build; the dependency lock is for Windows.

`requirements.txt` is package metadata, not the complete installation lock.
Plain `pip install -e .` does not enforce the hashes. The setup helper replaces
installed dependency copies when the lock changes, and verifies dependency
consistency. Python and pip are supplied by your Python installation and are
not covered by the project lock.

## Build a portable executable

Run `tools/Build.ps1`. It installs both runtime and packaging locks, tests the
frozen runtime offline, and writes a ZIP plus `SHA256SUMS.txt` to `releases/`.
`Setup.ps1` alone does not build an executable.

## Build the installers

`tools/build_installers.py` (run by `Build.ps1` when the .NET SDK is installed,
and by CI) unpacks the portable ZIP's app folder and packages exactly those
files into `Room-AC-Control-for-hOn-<version>-Windows-x64.msi` and a WiX bundle,
`...-Windows-x64-Setup.exe`, that installs the same MSI. Both are per-user
installs into `%LOCALAPPDATA%\Programs\Room AC Control` with no elevation, so the
app keeps its `runtime\RoomACControl` layout and its signed in-app updates.
The WiX Toolset is the .NET local tool pinned in `.config/dotnet-tools.json`
(`dotnet tool restore`), and its UI, Util and BootstrapperApplications
extensions are pinned to the same version. It stays on WiX 5.x: WiX 7 will not
build until its Open Source Maintenance Fee EULA is accepted, which this
project does not do, so Dependabot ignores WiX 6 and newer. The recipes are in
`packaging/installer/`: `RoomACControl.wxs` (the MSI), `InstallerUI.wxs` (its pages, with the
desktop-shortcut checkbox), `Setup.wxs` (the bundle) and `SetupTheme.xml`/`.wxl`
(its window, adapted from WiX's HyperlinkTheme). The MSI's page artwork (`dialog.bmp`,
`banner.bmp`) and the Setup.exe logo are drawn from the app icon at build time. Keep their `UpgradeCode`s unchanged, or new installers
will no longer upgrade old ones. `SHA256SUMS.txt` lists the ZIP, MSI and
Setup.exe. The installers are not Authenticode-signed.

The runtime's `BUILD-MANIFEST.json` contains the Git commit, whether the source
checkout had changes, hashes of tracked source files, Python/dependency versions,
the executable hash and its Authenticode status. Published CI builds require a
clean checkout. A dirty local build is explicitly identified. Builds from a
source ZIP without Git metadata cannot generate this provenance manifest;
use a Git checkout to build the portable release.

Compare the downloaded ZIP's SHA-256 with the release's `SHA256SUMS.txt` using
`Get-FileHash -Algorithm SHA256`. This detects an altered download, provided the
checksum came from a trusted source. It does not independently authenticate the
publisher or prove correspondence to the source. Inspect the executable with
`Get-AuthenticodeSignature` to check its signature status.

## CI and attestations

`.github/workflows/windows.yml` is the active Windows CI workflow. It runs
offline tests and UI checks beside portable packaging for pull requests and
pushes to `main`; its `build` check passes only when both did, and nothing is
signed or published without it. The workflow uses immutable action commit IDs, hash-verified installs,
and read-only permissions for PR builds. Only the release job, which runs on
`main` once the maintainer has approved signing, uses temporary write
permissions for attestations and release assets. Editing workflows through the
CLI requires a credential permitted to manage them; the GitHub web editor is
also supported. The workflow file stores no credentials; the sign job reads
the update-signing key from the `UPDATE_SIGNING_KEY` secret of the `release`
environment, which only `main` can use and which waits for the maintainer's
approval. That job only signs: it can only read the repository, calls no GitHub
API and deletes the key file however its step ends. The release job, which
publishes, never sees the key. No other job, and no pull request run, can read it.
Re-running only a failed release job publishes the build and manifest that were
already approved and signed in that run, without asking again.

When a merge to `main` changes the app version, CI builds it and waits for the
maintainer to approve the release run, which attests and publishes `v<version>`
with the ZIP, the MSI, the Setup.exe and `SHA256SUMS.txt`. Merges that keep the
current version only build, also when that version has no release yet. If its
release run failed and can't be re-run, run the workflow by hand on `main`
(Actions → Windows build → Run workflow): it publishes the current version if it
has no release yet, after the same approval.
Existing published assets are retained; they are not retroactively attested or
replaced. For a newly attested ZIP (the MSI and Setup.exe verify the same way):

```powershell
gh attestation verify .\Room-AC-Control-for-hOn-<version>-Windows-x64.zip --repo LuisBadal0/room-ac-control-hon
```

Verification should identify this repository and the workflow's source commit.
Failing verification means provenance has not been established. CI runner
images, the Python installation and build tooling remain trusted inputs; this
project does not claim byte-identical reproducible Windows binaries.

## In-app update signing

Each release also publishes signed update manifests: JSON with the version, the
tag, and the name, size and SHA-256 of the ZIP, the MSI and Setup.exe, each with
an RSA-PSS SHA-256 signature (`.sig`). The sign job signs in the `release`
environment and stops when the key is missing; the release job checks both
manifests before publishing, one release at a time. There are two manifests,
because the first update key was retired in 0.13.2 after it was exposed:

- `update-v2.json`, read by the app from 0.13.2. It is signed with the
  `UPDATE_SIGNING_KEY` secret and verified against `packaging/update-signing-key.pub`
  at the release commit and at the latest release, the key installed copies trust.
- `update.json`, read by older apps, which trust only the retired key. It always
  describes 0.13.2: that release signed it once with the retired key, and every
  later release republishes the same two files, checked against SHA-256 hashes
  fixed in the workflow. A signature check would prove nothing here, because
  the retired key was exposed. So an older app updates to 0.13.2 first, then
  from there to the latest release. The retired key is no longer needed and is
  not kept in CI.

The app embeds the public key (`room_ac_control.updates.PUBLIC_KEY`, kept equal
to the file by `tests/test_updates.py`) and verifies with `awscrt`, which it
already ships, so no extra dependency is needed. To check a release by hand:

```bash
openssl pkey -pubin -in packaging/update-signing-key.pub -out key.spki.pub
openssl dgst -sha256 -verify key.spki.pub -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:32 -signature update-v2.json.sig update-v2.json
```

To rotate the key again, use the same pattern: a new manifest name read by a
bridge release that embeds the new key, while the current manifest, signed with
the current key, keeps pointing older apps at that bridge release. The offline test
fixtures in `tests/fixtures` are signed with a throwaway key; regenerate them with
`tests/fixtures/make_update_fixtures.py`.

## Optional Authenticode signing

Use a trusted code-signing certificate with a private key in the current user's
Windows certificate store. Set `ROOM_AC_SIGNING_CERT_THUMBPRINT` for the build
process; optionally set `ROOM_AC_TIMESTAMP_SERVER` to your certificate provider's
approved HTTPS timestamp endpoint. `tools/Sign-Executable.ps1` signs before the
ZIP/checksum is produced and requires a valid signature. Without a certificate,
the build remains unsigned and reports `NotSigned`; it does not manufacture a
self-signed certificate or change Windows trust settings. The signing path
requires verification with your actual certificate before a signed release.

Never commit certificates, private keys, credentials or signing secrets. No
certificate or secret is embedded in the workflow.
