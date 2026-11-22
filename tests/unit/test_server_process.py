# Unit tests for ServerProcess: spawn/handshake/restart-once semantics.
import io
import threading
import unittest
from unittest.mock import patch, MagicMock

from dt_image_search.shell.server_process import ServerProcess


class _FakeProc:
    def __init__(self, stdout_text):
        self.stdout = io.StringIO(stdout_text)
        self._wait_rc = 0
        self.terminated = False

    def wait(self):
        return self._wait_rc

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True


class TestServerProcess(unittest.TestCase):
    def _run_with_procs(self, procs):
        """Start ServerProcess with a queue of fake procs; returns (spawns, ready_port, exited, stop)."""
        spawns = []
        ready_port = []
        exited = threading.Event()
        procs_iter = iter(procs)

        def fake_popen(args, **kwargs):
            proc = next(procs_iter)
            spawns.append(args)
            return proc

        server = ServerProcess(on_ready=ready_port.append, on_exit=exited.set, python_exe="py")
        with patch('dt_image_search.shell.server_process.subprocess.Popen', fake_popen):
            server.start()
            for _ in range(100):
                if exited.is_set():
                    break
                threading.Event().wait(0.01)
        return server, spawns, ready_port, exited

    def test_parses_ready_line(self):
        server, spawns, ready_port, exited = self._run_with_procs([
            _FakeProc("some log\nDTS_READY 5173\n"),
            _FakeProc("DTS_READY 5174\n"),
        ])
        self.assertEqual(ready_port, [5173, 5174])  # announced again after restart
        self.assertEqual(exited.is_set(), True)  # EOF → restart → second EOF → exit
        self.assertEqual(len(spawns), 2)  # exactly one restart
        self.assertIn("--auth-token", spawns[0])
        self.assertEqual(server.token, spawns[0][spawns[0].index("--auth-token") + 1])

    def test_stops_restarting_after_first_failure(self):
        server, spawns, _, exited = self._run_with_procs([
            _FakeProc(""), _FakeProc(""), _FakeProc(""),
        ])
        self.assertEqual(len(spawns), 2)  # never a third spawn
        self.assertEqual(exited.is_set(), True)

    def test_ignores_invalid_ready_announcements_without_losing_supervision(self):
        _, spawns, ports, exited = self._run_with_procs([
            _FakeProc("DTS_READY broken\nDTS_READY 0\nDTS_READY 70000\nDTS_READY 5173\n"),
            _FakeProc(""),
        ])
        self.assertEqual(ports, [5173])
        self.assertEqual(len(spawns), 2)
        self.assertTrue(exited.is_set())

    def test_stop_terminates_without_restart(self):
        proc = _FakeProc("")
        # keep the reader blocked on an endless stream
        class _Endless(io.StringIO):
            def readline(self):
                threading.Event().wait(0.05)
                return ""
        proc.stdout = _Endless()
        spawns = []

        def fake_popen(args, **kwargs):
            spawns.append(args)
            return proc

        exited = threading.Event()
        server = ServerProcess(on_exit=exited.set, python_exe="py")
        with patch('dt_image_search.shell.server_process.subprocess.Popen', fake_popen):
            server.start()
            server.stop()
        self.assertTrue(proc.terminated)
        self.assertEqual(len(spawns), 1)  # no restart after explicit stop
        self.assertFalse(exited.is_set())  # explicit shutdown must not destroy the window again


class TestChildCommand(unittest.TestCase):
    def test_dev_mode_uses_python_dash_m(self):
        server = ServerProcess(python_exe="/venv/python")
        cmd = server.child_command()
        self.assertEqual(cmd, ["/venv/python", "-m", "dt_image_search.index_server", "--auth-token", server.token])

    def test_source_mode_passes_explicit_backend_port(self):
        server = ServerProcess(python_exe="/venv/python", extra_args=["--port", "8000"])
        self.assertEqual(server.child_command(), [
            "/venv/python", "-m", "dt_image_search.index_server",
            "--auth-token", server.token, "--port", "8000",
        ])

    def test_frozen_mode_uses_sibling_executable_and_bundle_static_dir(self):
        fake_meipass = "/fake/bundle/_internal"
        with patch('dt_image_search.shell.server_process.sys') as fake_sys:
            fake_sys.frozen = True
            fake_sys.executable = "/fake/bundle/AuSearch"
            fake_sys.platform = "darwin"
            fake_sys._MEIPASS = fake_meipass
            server = ServerProcess()
            cmd = server.child_command()
        self.assertEqual(cmd, ["/fake/bundle/AuSearchIndexServer", "--auth-token", server.token, "--static-dir", f"{fake_meipass}/webui/dist"])

    def test_frozen_mode_passes_explicit_backend_port(self):
        with patch('dt_image_search.shell.server_process.sys') as fake_sys:
            fake_sys.frozen = True
            fake_sys.executable = "/fake/bundle/AuSearch-dev"
            fake_sys.platform = "darwin"
            fake_sys._MEIPASS = "/fake/bundle/_internal"
            server = ServerProcess(extra_args=["--port", "8000"])
            cmd = server.child_command()
        self.assertEqual(cmd, [
            "/fake/bundle/AuSearchIndexServer", "--auth-token", server.token,
            "--static-dir", "/fake/bundle/_internal/webui/dist", "--port", "8000",
        ])


if __name__ == "__main__":
    unittest.main()
