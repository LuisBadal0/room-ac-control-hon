"""Offline checks for how the release workflow keeps and uses the update-signing key.

Nothing here signs, publishes or reads a real key: the shell parts of the signing step run
under bash with a stand-in for openssl and a fake key."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github" / "workflows" / "windows.yml").read_text(encoding="utf-8")


def jobs():
    """Each job's name and its block of the workflow."""
    parts = re.split(r"^  ([\w-]+):\n", WORKFLOW.split("\njobs:\n", 1)[1], flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def step_script(job, name):
    """The shell script of one step of a job."""
    step = jobs()[job].split(f"- name: {name}\n", 1)[1]
    script = step.split("        run: |\n", 1)[1]
    lines = []
    for line in script.splitlines():
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)) + "\n"


def bash():
    """Git's bash on Windows (not WSL's launcher), or bash elsewhere; None if missing."""
    if sys.platform == "win32":
        found = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        return str(found) if found.exists() else None
    return shutil.which("bash")


class SigningJobTests(unittest.TestCase):
    def test_only_a_read_only_job_reads_the_signing_key(self):
        """The job holding the key cannot publish, and the one that publishes never sees it."""
        found = jobs()
        self.assertEqual([name for name, block in found.items() if "secrets." in block], ["sign"])
        sign = found["sign"]
        self.assertIn("    environment: release\n", sign)
        permissions = re.search(r"    permissions:\n((?:      .*\n)+)", sign).group(1)
        self.assertEqual(permissions.split(), ["contents:", "read"])
        writers = [name for name, block in found.items() if re.search(r"^      [\w-]+: write$", block, re.MULTILINE)]
        self.assertEqual(writers, ["release"])
        self.assertIn("needs: [decide, sign]", found["release"])
        self.assertNotIn("environment:", found["release"])
        self.assertIn("gh release create", found["release"])
        # The key's job calls no GitHub API; checks against other releases happen where it publishes.
        self.assertNotIn("GH_TOKEN", sign)
        self.assertIn("releases/latest", found["release"])

    def test_the_retired_key_is_gone_and_the_bridge_manifest_is_pinned(self):
        self.assertNotIn("LEGACY", WORKFLOW)
        for name in ("BRIDGE_MANIFEST_SHA256", "BRIDGE_SIGNATURE_SHA256"):
            self.assertRegex(WORKFLOW, rf"\n          {name}: [0-9a-f]{{64}}\n")


@unittest.skipUnless(bash(), "Needs bash, as the release runner has")
class SigningScriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def run_script(self, script, **environment):
        return subprocess.run(
            [bash(), "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            cwd=self.root,
            env={**os.environ, "RUNNER_TEMP": self.root.as_posix(), **environment},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_the_key_file_is_removed_even_when_signing_fails(self):
        script = step_script("sign", "Sign the in-app update manifest")
        # Everything up to the sign function, then one signature that openssl refuses.
        setup = script[: script.index("\n}\n", script.index("sign() {")) + 3]
        stand_in = 'openssl() { cp "$4" "$RUNNER_TEMP/key-openssl-saw"; return 1; }\n'
        (self.root / "update-v2.json").write_text("{}")
        result = self.run_script(
            stand_in + setup + "sign update-v2.json\n", UPDATE_SIGNING_KEY="fake key for this test"
        )
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "key-openssl-saw").read_text(), "fake key for this test\n")
        self.assertFalse((self.root / "update-signing-key.pem").exists())

    def test_the_bridge_manifest_must_match_its_pinned_hashes(self):
        script = step_script("release", "Check the in-app update manifests")
        check = script[script.index("printf '%s  %s\\n'") :]
        release = self.root / "release"
        release.mkdir()
        (release / "update.json").write_bytes(b'{"version": "0.13.2"}')
        (release / "update.json.sig").write_bytes(b"signature")
        pinned = {
            "BRIDGE_MANIFEST_SHA256": hashlib.sha256(b'{"version": "0.13.2"}').hexdigest(),
            "BRIDGE_SIGNATURE_SHA256": hashlib.sha256(b"signature").hexdigest(),
        }
        self.assertEqual(self.run_script(check, **pinned).returncode, 0)
        (release / "update.json").write_bytes(b'{"version": "9.9.9"}')
        self.assertNotEqual(self.run_script(check, **pinned).returncode, 0)


class IgnoredFileTests(unittest.TestCase):
    def test_key_and_certificate_files_are_never_committed(self):
        patterns = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in ("*.key", "*.pem", "*.pfx", "*.p12", "*.ppk", "private/"):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)


if __name__ == "__main__":
    unittest.main()
