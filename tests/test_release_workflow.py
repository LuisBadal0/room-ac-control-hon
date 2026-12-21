"""Offline checks for when the release workflow publishes, and how it keeps and uses the
update-signing key.

Nothing here signs, publishes, calls GitHub or reads a real key: the shell parts of the
steps run under bash with stand-ins for gh and openssl, and a fake key."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import tomllib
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
class ScriptTestCase(unittest.TestCase):
    """Runs a step's shell script in a temporary folder."""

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


class DecideTests(ScriptTestCase):
    """Which runs on main ask to publish a release."""

    # `gh release view` finds only $RELEASED. `gh api` answers with previous.toml, or as gh
    # does on an error: the response's JSON on stdout, a message on stderr, and exit code 1.
    GH = """gh() {
      echo "$*" >> "$RUNNER_TEMP/gh-calls"
      case "$1" in
        release) [ "$2 $3" = "view $RELEASED" ] ;;
        api)
          [ -f "$RUNNER_TEMP/previous.toml" ] && cat "$RUNNER_TEMP/previous.toml" && return
          echo '{"message": "Not Found", "status": "404"}'
          echo "gh: Not Found (HTTP 404)" >&2
          return 1 ;;
        *) echo "Unexpected gh $*" >&2; return 1 ;;
      esac
    }
    """

    def decide(self, version="1.2.0", previous=None, released="", event="push"):
        """The step's outputs and its log, for a run that built `version`."""
        release = self.root / "release"
        release.mkdir()
        (release / f"Room-AC-Control-for-hOn-{version}-Windows-x64.zip").touch()
        if previous is not None:
            (self.root / "previous.toml").write_text(previous, encoding="utf-8", newline="\n")
        output = self.root / "output"
        result = self.run_script(
            textwrap.dedent(self.GH) + step_script("decide", "Decide whether to publish"),
            GITHUB_OUTPUT=output.as_posix(),
            GH_REPO="owner/repo",
            RELEASED=released,
            EVENT=event,
            BEFORE="0123abc" if event == "push" else "",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split("=", 1) for line in output.read_text().splitlines()), result.stdout

    def gh_calls(self):
        return (self.root / "gh-calls").read_text().splitlines()

    @staticmethod
    def project(version):
        return f'[project]\nname = "app"\nversion = "{version}"\n\n[tool.other]\nversion = "9.9.9"\n'

    def test_a_push_that_changes_the_version_publishes_it(self):
        outputs, log = self.decide(previous=self.project("1.1.0"))
        self.assertEqual(outputs, {"publish": "true", "tag": "v1.2.0"})
        self.assertNotIn("::warning::", log)
        asked = [call for call in self.gh_calls() if call.startswith("api ")]
        self.assertEqual(len(asked), 1)
        self.assertIn("repos/owner/repo/contents/pyproject.toml?ref=0123abc", asked[0])

    def test_a_later_push_does_not_publish_a_version_still_without_a_release(self):
        """The version's own run failed, or still waits for approval."""
        outputs, log = self.decide(previous=self.project("1.2.0"))
        self.assertEqual(outputs, {"publish": "false", "tag": "v1.2.0"})
        self.assertIn("::notice::", log)

    def test_the_previous_version_is_read_from_this_projects_file(self):
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        version = tomllib.loads(project)["project"]["version"]
        outputs, _ = self.decide(version=version, previous=project)
        self.assertEqual(outputs, {"publish": "false", "tag": f"v{version}"})

    def test_a_released_version_is_not_published_again(self):
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event=event):
                outputs, _ = self.decide(previous=self.project("1.1.0"), released="v1.2.0", event=event)
                self.assertEqual(outputs, {"publish": "false", "tag": "v1.2.0"})
                shutil.rmtree(self.root / "release")
                (self.root / "output").unlink()

    def test_an_unreadable_previous_version_publishes_with_a_warning(self):
        outputs, log = self.decide(previous=None)
        self.assertEqual(outputs, {"publish": "true", "tag": "v1.2.0"})
        self.assertIn("::warning::", log)

    def test_a_run_by_hand_publishes_a_version_without_a_release(self):
        outputs, log = self.decide(previous=self.project("1.2.0"), event="workflow_dispatch")
        self.assertEqual(outputs, {"publish": "true", "tag": "v1.2.0"})
        self.assertIn("::warning::Run by hand", log)

    def test_only_main_decides_and_only_from_a_push_or_a_run_by_hand(self):
        condition = re.search(r"^    if: (.*)$", jobs()["decide"], re.MULTILINE).group(1)
        self.assertEqual(
            condition,
            "github.ref == 'refs/heads/main' && "
            "(github.event_name == 'push' || github.event_name == 'workflow_dispatch')",
        )
        for name in ("sign", "release"):
            self.assertIn("    if: needs.decide.outputs.publish == 'true'\n", jobs()[name])


class SigningScriptTests(ScriptTestCase):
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
