# Verify upgrades stop installed SnapGet processes before replacing the bundle.
# Author: GPT-5
# Created: 2026-12-02

import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "dt_image_search/scripts"


@unittest.skipUnless(sys.platform == "darwin", "Uses macOS process tools")
class TestSnapGetPreinstall(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.agents = self.root / "agents"
        self.agents.mkdir()
        self.executable = self.root / "SnapGet.app/Contents/MacOS/SnapGet"
        self.dev_executable = self.root / "SnapGet-dev.app/Contents/MacOS/SnapGet-dev"
        self.environment = {
            **os.environ,
            "FIXTURE_AGENTS": str(self.agents),
        }
        self.script = self.root / "preinstall"
        script = (SCRIPTS / "pkg_scripts/preinstall").read_text(encoding="utf-8")
        script = script.replace(
            'PREINSTALL_LOG="/tmp/instantshare-pkg-preinstall.log"',
            f"PREINSTALL_LOG={shlex.quote(str(self.root / 'preinstall.log'))}",
        ).replace(
            "'^/Applications/SnapGet(-dev)?[.]app/Contents/MacOS/SnapGet(-dev)?([[:space:]]|$)'",
            shlex.quote(
                "^(" + re.escape(str(self.executable)) + "|"
                + re.escape(str(self.dev_executable)) + ")([[:space:]]|$)"
            ),
        ).replace(
            "/bin/ps -axo uid=", "fixture_users"
        ).replace(
            "/bin/launchctl", "fixture_launchctl"
        ).replace(
            "/bin/sleep 1", "/bin/sleep 0.01"
        )
        self.stubs = """
fixture_users() { printf '0\\n501\\n502\\n'; }
fixture_launchctl() {
    local user_id="${2#gui/}"
    user_id="${user_id%%/*}"
    if [[ "$1" == "print" ]]; then
        [[ -f "$FIXTURE_AGENTS/$user_id" ]]
    else
        [[ "${FIXTURE_BOOTOUT_FAIL:-0}" == "0" ]] || return 5
        /bin/rm "$FIXTURE_AGENTS/$user_id"
    fi
}
"""
        self.script.write_text(self.stubs + script, encoding="utf-8")

    def start_receiver(self, name: str = "SnapGet", ignore_term: bool = False):
        executable = self.executable if name == "SnapGet" else self.root / name
        handler = (
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            if ignore_term else
            "def stop(*args):\n"
            "    sys.exit(25 if list(pathlib.Path(os.environ['FIXTURE_AGENTS']).iterdir()) else 0)\n"
            "signal.signal(signal.SIGTERM, stop)\n"
        )
        process = subprocess.Popen(
            [
                str(executable), "-u", "-c",
                "import os, pathlib, signal, sys, time\n"
                + handler
                + "print('ready', flush=True)\ntime.sleep(60)\n",
            ],
            executable=sys.executable,
            env={**self.environment, "PYTHONHOME": sys.base_prefix},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop_fixture, process)
        ready = process.stdout.readline().strip()
        self.assertEqual(ready, "ready", process.stderr.read() if not ready else "")
        return process

    @staticmethod
    def stop_fixture(process) -> None:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)

    def install(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["/bin/bash", str(self.script)],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_unloads_all_agents_before_stopping_receivers(self) -> None:
        for uid in (501, 502):
            (self.agents / str(uid)).touch()
        receivers = [
            self.start_receiver(), self.start_receiver(),
            self.start_receiver(name="SnapGet-dev.app/Contents/MacOS/SnapGet-dev"),
        ]
        other_app = self.start_receiver(name="AuSearch")

        result = self.install()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(list(self.agents.iterdir()), [])
        for receiver in receivers:
            self.assertEqual(receiver.wait(timeout=5), 0)
        self.assertIsNone(other_app.poll())

    def test_fresh_install_without_agent_or_process_succeeds(self) -> None:
        result = self.install()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_stops_manually_opened_receiver_without_agent(self) -> None:
        receiver = self.start_receiver()

        result = self.install()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(receiver.wait(timeout=5), 0)

    def test_unresponsive_receiver_is_force_stopped(self) -> None:
        receiver = self.start_receiver(ignore_term=True)

        result = self.install()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(receiver.wait(timeout=5), -signal.SIGKILL)

    def test_unload_failure_cancels_installation(self) -> None:
        (self.agents / "501").touch()
        receiver = self.start_receiver()
        self.environment["FIXTURE_BOOTOUT_FAIL"] = "1"

        result = self.install()

        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.agents / "501").exists())
        self.assertIsNone(receiver.poll())

    def test_process_remaining_after_signals_cancels_installation(self) -> None:
        receiver = self.start_receiver()
        self.script.write_text(
            "fixture_pkill() { return 0; }\n"
            + self.script.read_text().replace("/usr/bin/pkill", "fixture_pkill"),
            encoding="utf-8",
        )

        result = self.install()

        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(receiver.poll())

    def test_process_query_failure_cancels_installation(self) -> None:
        self.script.write_text(
            "fixture_pgrep() { return 2; }\n"
            + self.script.read_text().replace("/usr/bin/pgrep", "fixture_pgrep"),
            encoding="utf-8",
        )

        result = self.install()

        self.assertNotEqual(result.returncode, 0)


class TestSnapGetPackageScripts(unittest.TestCase):
    def test_package_contains_executable_preinstall_and_postinstall(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pkgbuild = root / "pkgbuild"
            pkgbuild.write_text(
                f"#!{sys.executable}\n"
                "import os, pathlib, sys\n"
                "scripts = pathlib.Path(sys.argv[sys.argv.index('--scripts') + 1])\n"
                "for name in ('preinstall', 'postinstall'):\n"
                "    script = scripts / name\n"
                "    assert script.is_file() and os.access(script, os.X_OK)\n"
                "app = pathlib.Path(sys.argv[sys.argv.index('--component') + 1])\n"
                "assert (scripts / 'app-bundle-name').read_text().strip() == app.stem\n"
                "pathlib.Path(sys.argv[-1]).touch()\n",
                encoding="utf-8",
            )
            pkgbuild.chmod(0o755)

            for app_name in ("SnapGet", "SnapGet-dev"):
                with self.subTest(app_name=app_name):
                    app = root / f"{app_name}.app"
                    app.mkdir()
                    result = subprocess.run(
                        ["/bin/bash", str(SCRIPTS / "package_pkg.sh"),
                         "--app-path", str(app), "--identity", "Fixture Installer"],
                        env={**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"]},
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )

                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertTrue(app.with_suffix(".pkg").exists())


if __name__ == "__main__":
    unittest.main()
