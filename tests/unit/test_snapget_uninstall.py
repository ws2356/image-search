# Verify bundled uninstall removes only SnapGet and its login agent.
# Author: GPT-5
# Created: 2026-12-02

import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RESOURCE = ROOT / "dt_image_search/resources/Uninstall SnapGet.command"
LABEL = "net.boldman.ausearch.instantshare"


@unittest.skipUnless(sys.platform == "darwin", "Uses macOS Bash 3 and PlistBuddy")
class TestSnapGetUninstall(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "User Home & Data"
        self.applications = self.root / "Applications"
        self.app = self.applications / "SnapGet.app"
        self.script = self.app / "Contents/Resources/Uninstall SnapGet.command"
        self.script.parent.mkdir(parents=True)
        self.info = self.app / "Contents/Info.plist"
        self.info.write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "vip.wansong.dtimagesearch.instantshare",
        }))
        self.agent = self.home / "Library/LaunchAgents" / f"{LABEL}.plist"
        self.agent.parent.mkdir(parents=True)
        self.agent.touch()
        self.loaded = self.root / "agent-loaded"
        self.loaded.touch()
        self.data = self.home / "Library/Application Support/net.boldman/imagesearch/SnapGet"
        self.data.mkdir(parents=True)
        (self.data / "retained.txt").write_text("keep", encoding="utf-8")
        self.other_app = self.applications / "AuSearch.app"
        self.other_app.mkdir()
        self.calls = self.root / "calls"
        self.environment = {
            **os.environ,
            "SUDO_USER": "",
            "FIXTURE_HOME": str(self.home),
            "FIXTURE_APP": str(self.app),
            "FIXTURE_AGENT": str(self.agent),
            "FIXTURE_LOADED": str(self.loaded),
            "FIXTURE_CALLS": str(self.calls),
            "FIXTURE_CURRENT_UID": "735",
            "FIXTURE_BOOTOUT_FAIL": "0",
            "FIXTURE_DENY_SUDO": "0",
        }
        # Keep real filesystem deletion and plist validation inside the temporary tree.
        stubs = """
fixture_id() {
    if [[ "$1" == "-un" ]]; then
        echo fixture
    elif [[ "$#" -eq 1 ]]; then
        echo "$FIXTURE_CURRENT_UID"
    else
        [[ "$2" == "fixture" ]] || return 1
        echo 735
    fi
}
fixture_stat() { echo fixture; }
fixture_dscl() { echo "NFSHomeDirectory: $FIXTURE_HOME"; }
fixture_sudo() {
    echo "sudo $*" >> "$FIXTURE_CALLS"
    [[ "$FIXTURE_DENY_SUDO" == "0" ]] || return 1
    [[ "$1" == "-v" ]] && return 0
    [[ ! -e "$FIXTURE_LOADED" && ! -e "$FIXTURE_AGENT" ]] || return 1
    "$@"
}
fixture_launchctl() {
    echo "launchctl $*" >> "$FIXTURE_CALLS"
    [[ "$2" == "gui/735/net.boldman.ausearch.instantshare" ]] || return 2
    if [[ "$1" == "print" ]]; then
        [[ -e "$FIXTURE_LOADED" ]]
    else
        [[ -d "$FIXTURE_APP" && -f "$FIXTURE_AGENT" ]] || return 3
        [[ "$FIXTURE_BOOTOUT_FAIL" == "0" && -e "$FIXTURE_LOADED" ]] || return 5
        /bin/rm "$FIXTURE_LOADED"
    fi
}
"""
        script = RESOURCE.read_text(encoding="utf-8")
        replacements = {
            "/usr/bin/id": "fixture_id",
            "/usr/bin/stat": "fixture_stat",
            "/usr/bin/dscl": "fixture_dscl",
            "/usr/bin/sudo": "fixture_sudo",
            "/bin/launchctl": "fixture_launchctl",
            '"/Applications/"*': shlex.quote(str(self.applications) + "/") + "*",
        }
        for original, replacement in replacements.items():
            script = script.replace(original, replacement)
        self.script.write_text(stubs + script, encoding="utf-8")

    def uninstall(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["/bin/bash", str(self.script)],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def assert_uninstalled(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.app.exists())
        self.assertFalse(self.agent.exists())
        self.assertFalse(self.loaded.exists())
        self.assertTrue(self.other_app.is_dir())
        self.assertEqual((self.data / "retained.txt").read_text(), "keep")

    def test_uninstall_uses_dynamic_uid_and_preserves_data(self) -> None:
        self.assert_uninstalled(self.uninstall())
        calls = self.calls.read_text().splitlines()
        self.assertEqual(calls[0], "sudo -v")
        self.assertEqual(calls[1], f"launchctl bootout gui/735/{LABEL}")
        self.assertEqual(calls[2], f"sudo /bin/rm -rf -- {self.app}")

    def test_sudo_invocation_uses_original_user(self) -> None:
        self.environment.update(FIXTURE_CURRENT_UID="0", SUDO_USER="fixture")
        self.assert_uninstalled(self.uninstall())
        self.assertNotIn("sudo ", self.calls.read_text())

    def test_root_invocation_uses_console_user(self) -> None:
        self.environment["FIXTURE_CURRENT_UID"] = "0"
        self.assert_uninstalled(self.uninstall())

    def test_missing_agent_job_and_plist_are_allowed(self) -> None:
        self.loaded.unlink()
        self.agent.unlink()
        # A stopped job can fail bootout without a plist on disk.
        script = self.script.read_text().replace(
            '[[ -d "$FIXTURE_APP" && -f "$FIXTURE_AGENT" ]] || return 3',
            '[[ -d "$FIXTURE_APP" ]] || return 3',
        )
        self.script.write_text(script, encoding="utf-8")
        self.assert_uninstalled(self.uninstall())

    def test_bootout_failure_with_loaded_agent_keeps_files(self) -> None:
        self.environment["FIXTURE_BOOTOUT_FAIL"] = "1"
        result = self.uninstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.app.exists())
        self.assertTrue(self.agent.exists())
        self.assertTrue(self.loaded.exists())

    def test_sudo_cancellation_keeps_agent_running_and_files(self) -> None:
        self.environment["FIXTURE_DENY_SUDO"] = "1"
        result = self.uninstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.app.exists())
        self.assertTrue(self.agent.exists())
        self.assertTrue(self.loaded.exists())
        self.assertEqual(self.calls.read_text().strip(), "sudo -v")

    def test_user_app_does_not_request_sudo(self) -> None:
        user_app = self.home / "Applications/SnapGet.app"
        user_app.parent.mkdir()
        self.app.rename(user_app)
        self.app = user_app
        self.script = user_app / "Contents/Resources/Uninstall SnapGet.command"
        self.environment["FIXTURE_APP"] = str(user_app)
        self.assert_uninstalled(self.uninstall())
        self.assertNotIn("sudo ", self.calls.read_text())

    def test_wrong_bundle_identity_keeps_files(self) -> None:
        self.info.write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "vip.wansong.dtimagesearch",
        }))
        result = self.uninstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.app.exists())
        self.assertTrue(self.agent.exists())
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
