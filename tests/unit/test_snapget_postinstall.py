# Verify installed SnapGet launch logs are writable before launchd starts the app.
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
from unittest.mock import patch

import pc_common.model.dts_fs as dts_fs
from pc_common.build_flavor import DesktopApp


ROOT = Path(__file__).resolve().parents[2]
LABEL = "net.boldman.ausearch.instantshare"


@unittest.skipUnless(sys.platform == "darwin", "Uses macOS plutil")
class TestSnapGetPostinstall(unittest.TestCase):
    app_name = "SnapGet"
    build_type = "prod"

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.user_home = self.root / "User Home & Data"
        self.app_path = self.root / f"{self.app_name}.app"
        self.source = self.app_path / "Contents/Resources" / f"{LABEL}.plist"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(
            (ROOT / "dt_image_search/resources" / f"{LABEL}.plist").read_bytes()
        )
        self.destination = self.user_home / "Library/LaunchAgents" / f"{LABEL}.plist"
        with patch.object(dts_fs.Path, "home", return_value=self.user_home), \
             patch.object(dts_fs.sys, "platform", "darwin"), \
             patch.object(dts_fs, "get_build_type", return_value=self.build_type), \
             patch.object(dts_fs, "get_desktop_app", return_value=DesktopApp.SNAP_GET):
            self.log_dir = (
                dts_fs.get_app_data_base_path() / dts_fs.get_app_private_name() / "logs"
            )
        self.log_file = self.log_dir / "launchagent.log"
        self.environment = {
            **os.environ,
            "FIXTURE_HOME": str(self.user_home),
            "FIXTURE_LOG_FILE": str(self.log_file),
            "FIXTURE_APPLICATIONS": str(self.root),
        }

        # Keep real filesystem and plist operations; substitute OS identity and launchd.
        launch_check = self.root / "launch_check.py"
        launch_check.write_text(
            "import os, pathlib, plistlib, sys\n"
            "config = plistlib.loads(pathlib.Path(sys.argv[1]).read_bytes())\n"
            "expected = pathlib.Path(os.environ['FIXTURE_LOG_FILE'])\n"
            "assert config['StandardOutPath'] == str(expected)\n"
            "assert config['StandardErrorPath'] == str(expected)\n"
            "assert expected.is_absolute()\n"
            "with expected.open('a') as stream:\n"
            "    stream.write('started\\n')\n",
            encoding="utf-8",
        )
        stubs = f"""
fixture_stat() {{ echo fixture; }}
fixture_dscl() {{ echo "NFSHomeDirectory: $FIXTURE_HOME"; }}
fixture_chown() {{ :; }}
fixture_id() {{ echo 501; }}
fixture_sudo() {{
    [[ "$1" == "-u" && "$2" == "fixture" ]] || return 1
    [[ "${{FIXTURE_DENY_MKDIR:-0}}" == "0" ]] || return 1
    shift 2
    "$@"
}}
fixture_launchctl() {{
    [[ "$1" == "bootout" ]] && return 5
    {shlex.quote(sys.executable)} {shlex.quote(str(launch_check))} "$3"
}}
"""
        script = (ROOT / "dt_image_search/scripts/pkg_scripts/postinstall").read_text(
            encoding="utf-8"
        )
        replacements = {
            'POSTINSTALL_LOG="/tmp/instantshare-pkg-postinstall.log"':
                f"POSTINSTALL_LOG={shlex.quote(str(self.root / 'postinstall.log'))}",
            'APP_PATH="/Applications/$APP_BUNDLE_NAME.app"':
                'APP_PATH="$FIXTURE_APPLICATIONS/$APP_BUNDLE_NAME.app"',
            'CONSOLE_USER=""': 'CONSOLE_USER="fixture"',
            'stat -f "%Su" /dev/console': "fixture_stat",
            "/usr/bin/dscl": "fixture_dscl",
            "/usr/sbin/chown": "fixture_chown",
            "/usr/bin/id": "fixture_id",
            "/usr/bin/sudo": "fixture_sudo",
            "/bin/launchctl": "fixture_launchctl",
        }
        for original, replacement in replacements.items():
            script = script.replace(original, replacement)
        self.script = self.root / "postinstall"
        self.script.write_text(stubs + script, encoding="utf-8")
        (self.root / "app-bundle-name").write_text(self.app_name + "\n", encoding="utf-8")

    def install(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["/bin/bash", str(self.script)],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_install_and_reinstall_use_runtime_log_directory(self) -> None:
        for _ in range(2):
            result = self.install()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        self.assertEqual(self.log_file.read_text(), "started\nstarted\n")
        installed = plistlib.loads(self.destination.read_bytes())
        self.assertEqual(
            installed["ProgramArguments"],
            [str(self.app_path / "Contents/MacOS" / self.app_name), "--background"],
        )
        self.assertEqual(self.log_dir.stat().st_uid, os.getuid())
        bundled = plistlib.loads(self.source.read_bytes())
        self.assertEqual(
            bundled["StandardOutPath"], "__SNAPGET_LOG_DIR__/launchagent.log"
        )

    def test_directory_creation_failure_prevents_bootstrap(self) -> None:
        self.environment["FIXTURE_DENY_MKDIR"] = "1"

        result = self.install()

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.log_file.exists())

    def test_invalid_bundle_name_prevents_installation(self) -> None:
        (self.root / "app-bundle-name").write_text("../Other\n", encoding="utf-8")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.destination.exists())


class TestSnapGetDevPostinstall(TestSnapGetPostinstall):
    app_name = "SnapGet-dev"
    build_type = "dev"


if __name__ == "__main__":
    unittest.main()
