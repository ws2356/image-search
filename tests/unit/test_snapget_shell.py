"""Protect SnapGet startup, native backend selection, and shutdown boundaries.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from instant_sharing.webview_window import WebviewWindow, frontend_url
from pc_common.build_flavor import clear_build_type_cache
from pc_common.native_webview import native_gui

ROOT = Path(__file__).resolve().parents[2]


class Event:
    def __init__(self):
        self.callbacks = []

    def __iadd__(self, callback):
        self.callbacks.append(callback)
        return self

    def emit(self):
        for callback in list(self.callbacks):
            callback()


class TestNativeWindow(unittest.TestCase):
    def test_window_create_failure_releases_activation_and_closes_once(self):
        callback = Mock()
        window = WebviewWindow("SnapGet", on_closed=callback)
        webview = types.SimpleNamespace(create_window=Mock(side_effect=RuntimeError("No GUI")))
        with patch.dict(sys.modules, {"webview": webview}), \
             patch("instant_sharing.webview_window.frontend_url", return_value="/tmp/snapget.html"), \
             patch("instant_sharing.webview_window.acquire_activation_policy") as acquire, \
             patch("instant_sharing.webview_window.release_activation_policy") as release:
            with self.assertRaises(RuntimeError):
                window.show()
            window.close()
        acquire.assert_called_once()
        release.assert_called_once()
        callback.assert_called_once()

    def test_native_close_is_idempotent_and_disposes_the_timer(self):
        closed = Event()
        native = types.SimpleNamespace(events=types.SimpleNamespace(closed=closed),
                                       show=Mock(), destroy=Mock(side_effect=closed.emit))
        window = WebviewWindow("SnapGet")
        with patch.dict(sys.modules, {"webview": types.SimpleNamespace(create_window=Mock(return_value=native))}), \
             patch("instant_sharing.webview_window.frontend_url", return_value="/tmp/snapget.html"), \
             patch("instant_sharing.webview_window.acquire_activation_policy"), \
             patch("instant_sharing.webview_window.release_activation_policy") as release:
            window.show()
            window._schedule_auto_close(60)
            window.close()
            window.close()
        self.assertIsNone(window._auto_close_timer)
        native.destroy.assert_called_once()
        release.assert_called_once()

    def test_new_window_is_presented_once_before_later_state_updates(self):
        native = types.SimpleNamespace(events=types.SimpleNamespace(closed=Event()), show=Mock(), destroy=Mock())
        window = WebviewWindow("SnapGet")
        with patch.dict(sys.modules, {"webview": types.SimpleNamespace(create_window=Mock(return_value=native))}), \
             patch("instant_sharing.webview_window.frontend_url", return_value="/tmp/snapget.html"), \
             patch("instant_sharing.webview_window.acquire_activation_policy"), \
             patch("instant_sharing.webview_window.release_activation_policy"):
            window.show()
            native.show.assert_called_once()
            window.show()
            native.show.assert_called_once()
            window.close()

    def test_window_closed_during_creation_is_not_presented(self):
        native = types.SimpleNamespace(events=types.SimpleNamespace(closed=Event()), show=Mock(), destroy=Mock())
        window = WebviewWindow("SnapGet")

        def create_window(*args, **kwargs):
            window.close()
            return native

        with patch.dict(sys.modules, {"webview": types.SimpleNamespace(create_window=create_window)}), \
             patch("instant_sharing.webview_window.frontend_url", return_value="/tmp/snapget.html"), \
             patch("instant_sharing.webview_window.acquire_activation_policy"), \
             patch("instant_sharing.webview_window.release_activation_policy") as release:
            window.show()
        native.show.assert_not_called()
        native.destroy.assert_called_once()
        release.assert_called_once()

    def test_native_backends_never_select_qt(self):
        for platform, engine in [("darwin", "cocoa"), ("win32", "edgechromium"), ("linux", "gtk")]:
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                self.assertEqual(native_gui(), engine)

    def test_development_webui_requires_an_explicit_loopback_url(self):
        with patch.dict(os.environ, {"SNAPGET_WEBUI_URL": "http://127.0.0.1:5173"}), patch.object(sys, "frozen", False, create=True):
            self.assertEqual(frontend_url(), "http://127.0.0.1:5173/snapget.html")
        with patch.dict(os.environ, {"SNAPGET_WEBUI_URL": "https://example.com"}):
            with self.assertRaises(ValueError):
                frontend_url()

    def test_source_dev_defaults_to_port_8100_without_built_assets(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch("instant_sharing.webview_window.get_build_type", return_value="dev"), \
             patch("instant_sharing.webview_window.get_app_data_path", return_value=Path(temp)), \
             patch.object(sys, "_MEIPASS", temp, create=True), \
             patch.object(sys, "frozen", False, create=True), \
             patch.dict(os.environ, {"SNAPGET_WEBUI_URL": "http://localhost:5173"}):
            self.assertEqual(frontend_url(), "http://127.0.0.1:8100/snapget.html")

    def test_packaged_dev_uses_build_metadata_without_bundled_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "build_vars").write_text('{"build_type": "dev"}', encoding="utf-8")
            with patch("pc_common.build_flavor.files", return_value=root), \
                 patch("instant_sharing.webview_window.get_app_data_path", return_value=root), \
                 patch.object(sys, "_MEIPASS", temp, create=True), \
                 patch.object(sys, "frozen", True, create=True), \
                 patch.dict(os.environ):
                os.environ.pop("DTIS_BUILD_TYPE", None)
                clear_build_type_cache()
                try:
                    self.assertEqual(frontend_url(), "http://127.0.0.1:8100/snapget.html")
                finally:
                    clear_build_type_cache()

    def test_packaged_dev_uses_registered_vite_port(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            address = root / "webui-dev.json"
            address.write_text('{"url": "http://127.0.0.1:8102", "pid": 123}', encoding="utf-8")
            with patch("instant_sharing.webview_window.get_build_type", return_value="dev"), \
                 patch("instant_sharing.webview_window.get_app_data_path", return_value=root), \
                 patch.object(sys, "frozen", True, create=True):
                self.assertEqual(frontend_url(), "http://127.0.0.1:8102/snapget.html")
                address.write_text('{"url": "http://127.0.0.1:8103", "pid": 124}', encoding="utf-8")
                self.assertEqual(frontend_url(), "http://127.0.0.1:8103/snapget.html")

    def test_packaged_dev_rejects_registered_remote_url(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "webui-dev.json").write_text('{"url": "http://example.com"}', encoding="utf-8")
            with patch("instant_sharing.webview_window.get_build_type", return_value="dev"), \
                 patch("instant_sharing.webview_window.get_app_data_path", return_value=root), \
                 patch.object(sys, "frozen", True, create=True):
                with self.assertRaises(ValueError):
                    frontend_url()

    def test_packaged_prod_uses_bundled_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            page = Path(temp) / "webui" / "dist" / "snapget.html"
            page.parent.mkdir(parents=True)
            page.write_text("<html></html>")
            with patch.object(sys, "_MEIPASS", temp, create=True), patch.object(sys, "frozen", True, create=True), \
                 patch("instant_sharing.webview_window.get_build_type", return_value="prod"), \
                 patch.dict(os.environ, {"SNAPGET_WEBUI_URL": "http://localhost:5173"}):
                self.assertEqual(frontend_url(), str(page))

    def test_source_prod_uses_shared_webui_at_repository_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            page = root / "webui" / "dist" / "snapget.html"
            page.parent.mkdir(parents=True)
            page.write_text("<html></html>")
            with patch("instant_sharing.webview_window.__file__", str(root / "instant_sharing" / "webview_window.py")), \
                 patch("instant_sharing.webview_window.get_build_type", return_value="prod"), \
                 patch.object(sys, "frozen", False, create=True), \
                 patch.dict(os.environ, {"SNAPGET_WEBUI_URL": ""}):
                self.assertEqual(frontend_url(), str(page))

    def test_packaged_prod_requires_bundled_assets(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(sys, "_MEIPASS", temp, create=True), \
             patch.object(sys, "frozen", True, create=True), \
             patch("instant_sharing.webview_window.get_build_type", return_value="prod"), \
             patch.dict(os.environ, {"SNAPGET_WEBUI_URL": "http://localhost:8100"}):
            with self.assertRaises(FileNotFoundError):
                frontend_url()

    def test_entrypoints_import_when_every_qt_binding_is_blocked(self):
        code = '''
import importlib.abc
import sys
class NoQt(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'PySide6', 'PyQt5', 'PyQt6', 'qtpy', 'shiboken6'}:
            raise AssertionError('Qt imported: ' + fullname)
sys.meta_path.insert(0, NoQt())
import instant_sharing
import dt_image_search.__main__
import dt_image_search.scripts.instant_share_agent_main
assert not any(name.startswith(('PySide', 'PyQt')) for name in sys.modules)
'''
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


class TestSnapGetEntrypoint(unittest.TestCase):
    def run_main(self, *, start_ok=True, gui_failure=False, background=False):
        from dt_image_search.scripts import instant_share_agent_main as entry

        ready = threading.Event()
        closed = Event()
        closing = Event()
        host = types.SimpleNamespace(events=types.SimpleNamespace(closed=closed, closing=closing),
                                     destroy=Mock(side_effect=closed.emit))
        webview = types.SimpleNamespace(create_window=Mock(return_value=host))

        def run_gui(callback, **options):
            if gui_failure:
                raise RuntimeError("GUI unavailable")
            callback()
            if not ready.wait(5):
                raise AssertionError("Receiver did not start")
            host.destroy()

        webview.start = Mock(side_effect=run_gui)
        runtime = Mock()
        runtime.start.side_effect = lambda: ready.set() or start_ok
        runtime.http_server.port = 8000
        runtime.tls_server.port = 8443
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ), \
             patch.dict(sys.modules, {"webview": webview}), \
             patch.object(sys, "argv", ["snapget"] + (["--background"] if background else [])), \
             patch.object(entry, "frontend_url", return_value="/tmp/snapget.html"), \
             patch.object(entry, "get_app_data_path", return_value=Path(temp)), \
             patch.object(entry, "acquire_instance_lock", return_value=object()), \
             patch.object(entry, "release_instance_lock") as release, \
             patch.multiple(entry, init_desktop_telemetry=Mock(), _install_crash_hooks=Mock(), \
                            _log_agent_startup=Mock(), log=Mock(), flush_telemetry=Mock(), \
                            flush_telemetry_for_fatal=Mock(), hide_dock_icon=Mock(), HomeActivation=Mock()), \
             patch.object(entry, "SnapGetHomeWindow") as home, \
             patch.object(entry, "InstantShareRuntime", return_value=runtime), \
             patch.object(entry, "InstantShareMiniWindowFactory") as receive, \
             patch.object(entry, "QRTriggerMiniWindowFactory") as qr:
            if gui_failure:
                with self.assertRaisesRegex(RuntimeError, "GUI unavailable"):
                    entry.main()
                code = None
            else:
                code = entry.main()
        return code, runtime, webview, release, receive, qr, home

    def test_hidden_host_keeps_receivers_alive_and_shutdown_cleans_up(self):
        code, runtime, webview, release, receive, qr, home = self.run_main()
        self.assertEqual(code, 0)
        self.assertTrue(webview.create_window.call_args.kwargs["hidden"])
        self.assertEqual(webview.start.call_args.kwargs["gui"], native_gui())
        runtime.stop.assert_called_once()
        receive.return_value.stop.assert_called_once()
        qr.return_value.stop.assert_called_once()
        release.assert_called_once()
        home.return_value.show.assert_called_once()

    def test_background_launch_keeps_homepage_hidden(self):
        code, runtime, webview, release, receive, qr, home = self.run_main(background=True)
        self.assertEqual(code, 0)
        home.return_value.show.assert_not_called()
        runtime.start.assert_called_once()

    def test_partial_runtime_start_failure_still_cleans_up(self):
        code, runtime, webview, release, receive, qr, home = self.run_main(start_ok=False)
        self.assertEqual(code, 1)
        runtime.stop.assert_called_once()
        receive.return_value.stop.assert_called_once()
        qr.assert_not_called()
        release.assert_called_once()

    def test_gui_start_failure_releases_instance_lock(self):
        _, runtime, _, release, _, _, _ = self.run_main(gui_failure=True)
        runtime.start.assert_not_called()
        release.assert_called_once()


if __name__ == "__main__":
    unittest.main()
