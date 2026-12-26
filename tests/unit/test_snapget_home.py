"""Exercise homepage navigation against real source and outgoing share controllers.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
import io
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from instant_sharing.home_activation import HomeActivation, request_home
from instant_sharing.home_window import HomeWindowApi, SnapGetHomeWindow
from instant_sharing.qr_trigger_handler import QRTriggerHandler
from instant_sharing.qr_trigger_mini_window_factory import QRTriggerMiniWindowFactory
from instant_sharing.share_source import ShareSourceService
from pc_common.clipboard_reader import ClipboardContent
from pc_common.telemetry.telemetry_client import init_telemetry


class Event:
    def __init__(self):
        self.callbacks = []

    def __iadd__(self, callback):
        self.callbacks.append(callback)
        return self

    def emit(self):
        for callback in self.callbacks:
            callback()


def native_window():
    return types.SimpleNamespace(
        events=types.SimpleNamespace(closed=Event()),
        show=Mock(), restore=Mock(), destroy=Mock(), create_file_dialog=Mock(return_value=None),
    )


class TestSnapGetHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_telemetry(
            device_id="test", session_id="test", revision="", log_level=50,
            root_trace_sample_rate=0, service_name="snapget-home-tests", log_handlers=[],
        )

    def setUp(self):
        self.sources = ShareSourceService(lambda: ClipboardContent("text/plain", text="Hello phone"))
        self.home = SnapGetHomeWindow(self.sources)
        self.native = native_window()
        self.home._window = self.native
        self.created = []
        self.handler = QRTriggerHandler(on_stash_created=self.created.append)
        self.home.attach_handler(self.handler)
        self.factory = QRTriggerMiniWindowFactory(
            self.handler, pc_port=8000, pc_tls_port=8443,
            present=self.home.show_share, on_dismissed=self.home.share_closed,
        )
        self.factory.start()
        self.api = HomeWindowApi(self.home)
        self.addCleanup(self.home.shutdown)
        self.addCleanup(self.factory.stop)
        self.addCleanup(lambda: [self.handler.cancel_stash(stash.stash_id) for stash in self.created])

    def share(self):
        self.api.choose_clipboard()
        self.api.confirm_share()
        return self.created[-1]

    def test_source_selection_requires_confirmation_before_qr_is_created(self):
        self.api.choose_clipboard()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.assertEqual(self.home.snapshot()["selection"]["text_preview"], "Hello phone")
        self.assertEqual(self.created, [])
        self.api.confirm_share()
        state = self.home.snapshot()
        self.assertEqual(state["kind"], "send")
        self.assertTrue(state["qr_image"].startswith("data:image/png;base64,"))
        self.assertEqual(self.handler.get_stash(self.created[0].stash_id).content, "Hello phone")

    def test_back_returns_home_and_invalidates_the_unclaimed_qr(self):
        stash = self.share()
        self.api.go_home()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.assertIsNone(self.home.snapshot()["selection"])
        self.assertTrue(stash.expired)
        self.assertEqual(self.handler.retrieve_stash_content(stash.stash_id)["_status"], 410)

    def test_cancel_returns_home_without_destroying_the_home_window(self):
        self.share()
        self.api.cancel()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.native.destroy.assert_not_called()

    def test_reopening_the_app_returns_home_and_cancels_the_active_qr(self):
        stash = self.share()
        self.home.open_home()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.assertTrue(stash.expired)
        self.native.show.assert_called()
        self.native.restore.assert_called()

    def test_confirming_a_share_from_a_worker_restores_the_cocoa_window_on_the_main_thread(self):
        self.api.choose_clipboard()
        scheduled = []
        restore_threads = []
        self.native.restore.side_effect = lambda: restore_threads.append(threading.current_thread())
        app_helper = types.SimpleNamespace(callAfter=scheduled.append)
        with patch("instant_sharing.home_window.sys.platform", "darwin"), \
             patch.dict("sys.modules", {"PyObjCTools.AppHelper": app_helper}):
            worker = threading.Thread(target=self.api.confirm_share)
            worker.start()
            worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.api.get_state()["phase"], "waiting")
        self.assertEqual(restore_threads, [])
        for callback in scheduled:
            callback()
        self.assertEqual(restore_threads, [threading.main_thread()])

    def test_clipboard_image_survives_until_download_then_cleans_up_on_return(self):
        output = io.BytesIO()
        Image.new("RGB", (2, 2), "red").save(output, format="PNG")
        self.sources._read_clipboard = lambda: ClipboardContent("image/png", image_bytes=output.getvalue())
        stash = self.share()
        path = Path(stash.files[0].file_path)
        self.assertTrue(path.is_file())
        status, data, content_type, _ = self.handler.retrieve_stash_file(stash.stash_id, 0)
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "image/png")
        self.assertEqual(data, output.getvalue())
        self.assertEqual(self.home.snapshot()["phase"], "claimed")
        self.api.go_home()
        self.assertFalse(path.exists())

    def test_closing_native_window_cancels_share_and_releases_clipboard_image(self):
        output = io.BytesIO()
        Image.new("RGB", (2, 2)).save(output, format="PNG")
        self.sources._read_clipboard = lambda: ClipboardContent("image/png", image_bytes=output.getvalue())
        stash = self.share()
        path = Path(stash.files[0].file_path)
        self.home._native_closed(self.native)
        self.assertTrue(stash.expired)
        self.assertFalse(path.exists())
        self.assertEqual(self.home.snapshot()["kind"], "home")

    def test_result_dismissal_returns_home(self):
        stash = self.share()
        self.factory._on_stash_claimed(stash.stash_id, "Phone")
        self.assertEqual(self.home.snapshot()["phase"], "claimed")
        self.api.dismiss()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.native.destroy.assert_not_called()

    def test_a_new_extension_share_replaces_and_cancels_the_previous_share(self):
        previous = self.share()
        self.handler.handle_trigger({"type": "text", "content": "From Share menu"})
        self.assertTrue(previous.expired)
        self.assertEqual(self.home.snapshot()["phase"], "waiting")
        self.assertFalse(self.created[-1].expired)

    def test_expiry_does_not_close_the_home_window(self):
        stash = self.share()
        self.handler._on_expiry_timer_fired(stash.stash_id)
        self.assertEqual(self.home.snapshot()["phase"], "expired")
        self.factory._windows[stash.stash_id].close()
        self.assertEqual(self.home.snapshot()["kind"], "home")
        self.native.destroy.assert_not_called()

    def test_canceling_native_file_picker_keeps_previous_selection(self):
        self.api.choose_clipboard()
        self.api.choose_files()
        self.assertEqual(self.home.snapshot()["selection"]["text_preview"], "Hello phone")
        self.assertEqual(self.created, [])

    def test_file_picker_selection_can_be_shared_and_downloaded(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "notes.txt"
            path.write_text("Hello")
            self.native.create_file_dialog.return_value = (str(path),)
            self.api.choose_files()
            selection = self.api.get_state()["selection"]
            self.assertEqual(selection["filenames"], ["notes.txt"])
            self.assertNotIn(temp, str(selection))
            self.api.confirm_share()
            state = self.api.get_state()
            self.assertEqual(state["phase"], "waiting")
            self.assertTrue(state["qr_image"].startswith("data:image/png;base64,"))
            self.assertEqual(state["filenames"], ["notes.txt"])
            result = self.handler.retrieve_stash_file(self.created[-1].stash_id, 0)
            self.assertEqual(result, (200, b"Hello", "text/plain", "notes.txt"))
            self.assertEqual(self.api.get_state()["phase"], "claimed")

    def test_picking_again_requires_returning_home(self):
        self.share()
        with self.assertRaisesRegex(RuntimeError, "Return to Home"):
            self.api.choose_clipboard()

    def test_still_starting_disables_native_source_actions(self):
        home = SnapGetHomeWindow()
        self.addCleanup(home.shutdown)
        self.assertFalse(home.snapshot()["ready"])
        with self.assertRaisesRegex(RuntimeError, "still starting"):
            HomeWindowApi(home).choose_clipboard()

    def test_late_close_event_cannot_close_a_reopened_homepage(self):
        old, new = native_window(), native_window()
        home = SnapGetHomeWindow()
        self.addCleanup(home.shutdown)
        with patch.dict("sys.modules", {"webview": types.SimpleNamespace(create_window=Mock(side_effect=[old, new]))}), \
             patch("instant_sharing.webview_window.frontend_url", return_value="/tmp/snapget.html"), \
             patch("instant_sharing.webview_window.acquire_activation_policy"), \
             patch("instant_sharing.webview_window.release_activation_policy"):
            home.show()
            home.close()
            home.show()
            old.events.closed.emit()
            self.assertIs(home._window, new)
            self.assertFalse(home._closed)


class TestHomeActivation(unittest.TestCase):
    def test_second_launch_request_brings_existing_instance_forward(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            shown = threading.Event()
            activation = HomeActivation(path, shown.set)
            with patch.object(activation, "_install_reopen_handler"):
                activation.start()
                try:
                    request_home(path)
                    self.assertTrue(shown.wait(2))
                finally:
                    activation.stop()
            self.assertFalse((path / "snapget-open-home.request").exists())


if __name__ == "__main__":
    unittest.main()
