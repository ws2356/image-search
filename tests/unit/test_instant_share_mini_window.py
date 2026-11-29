"""Verify receive and send behavior through real controllers and native UI edges.

Author: Codex (GPT-5)
Updated: 2026-11-30
"""
from __future__ import annotations

import base64
import io
import unittest
import uuid
from unittest.mock import Mock, patch

from PIL import Image

from dt_image_search.tools.dts_event_bus import default_bus
from instant_sharing.contracts import SessionState
from instant_sharing.delivery import InstantShareDeliveryService
from instant_sharing.mdns import ConnectionConfig
from instant_sharing.mini_window import InstantShareMiniWindow, MiniWindowPhase
from instant_sharing.mini_window_factory import InstantShareMiniWindowFactory
from instant_sharing.orchestrator import INSTANT_SHARE_LIFECYCLE_EVENT, InstantShareReceiverOrchestrator
from instant_sharing.errors import InstantShareError
from instant_sharing.transfer_server import TransferHandler
from instant_sharing.trust_server import TrustSessionRegistry
from instant_sharing.runtime import InstantShareRuntime
from instant_sharing.qr_trigger_handler import QRTriggerHandler
from instant_sharing.qr_trigger_mini_window import build_qr_url, render_qr_data_url
from instant_sharing.qr_trigger_mini_window_factory import QRTriggerMiniWindowFactory
from instant_sharing.session import InstantShareSessionRegistry
from instant_sharing.webview_window import WindowApi, WebviewWindow
from pc_common.clipboard import NativeClipboardWriter


def connection_config():
    return ConnectionConfig.from_dict({
        "session_id": str(uuid.uuid4()), "mobile_port": 8443, "mobile_ip_list": ["192.168.1.60"],
        "correlation_id": str(uuid.uuid4()), "flow_id": "instant_share", "payload_class": "text",
        "target_intent": "clipboard_only", "trust_mode": "first_share",
    })


class TestReceiveViewModel(unittest.TestCase):
    def setUp(self):
        self.window = InstantShareMiniWindow()
        self.addCleanup(self.window.close)

    def test_protocol_states_map_to_view_phases(self):
        for state, expected in {
            "bootstrapped": "connecting", "queued": "connecting", "unknown": "connecting",
            "NEGOTIATING": "negotiating", "displaying_pin": "displaying_pin",
            "transferring": "transferring", "delivering": "delivering", "done": "success",
            "failed": "failed", "timed_out": "timed_out", "aborted": "aborted", "busy": "busy",
        }.items():
            with self.subTest(state=state):
                self.assertEqual(self.window.build_phase(state).value, expected)

    def test_batch_progress_keeps_counts_when_later_event_omits_them(self):
        self.window.apply_session_event(state="transferring", image_count=4, received_count=2)
        self.window.apply_session_event(state="delivering")
        self.assertEqual(self.window.snapshot()["download_progress"], 0.5)
        self.assertEqual(self.window.snapshot()["received_count"], 2)

    def test_pin_does_not_erase_session_metadata(self):
        self.window.apply_session_event(state="negotiating", device_name="Phone", payload_class="image", image_count=3)
        self.window.show_pin("012345")
        state = self.window.snapshot()
        self.assertEqual((state["pin_code"], state["device_name"], state["image_count"]), ("012345", "Phone", 3))
        self.assertEqual(state["phase"], "displaying_pin")

    def test_success_keeps_received_content_available(self):
        self.window.apply_session_event(state="transferring", text_content="<script>hello</script>")
        self.window.apply_session_event(state="done")
        state = self.window.snapshot()
        self.assertEqual(state["text_content"], "<script>hello</script>")
        self.assertEqual(state["download_progress"], 1)
        self.assertIsNone(self.window._auto_close_timer)

    def test_error_retains_error_message(self):
        self.window.apply_session_event(state="failed", error_message="Connection lost")
        self.assertEqual(self.window.snapshot()["error_message"], "Connection lost")
        self.assertIsNotNone(self.window._auto_close_timer)

    def test_late_pin_cannot_replace_terminal_result(self):
        self.window.apply_session_event(state="done", text_content="received")
        self.window.show_pin("123456")
        self.assertEqual(self.window.snapshot()["phase"], "success")

    def test_late_progress_cannot_replace_terminal_result(self):
        self.window.apply_session_event(state="done", text_content="received")
        self.window.apply_session_event(state="transferring")
        self.assertEqual(self.window.snapshot()["phase"], "success")

    def test_native_actions_use_only_current_python_payload(self):
        self.window.apply_session_event(state="done", text_content="safe text", file_path="/tmp/received.png")
        with patch("instant_sharing.webview_window.NativeClipboardWriter") as clipboard:
            WindowApi(self.window).copy_text()
            clipboard.return_value.write_text.assert_called_once_with("safe text")
        with patch("dt_image_search.shell.pywebview_api.ShellApi.reveal") as reveal:
            WindowApi(self.window).reveal_file()
            reveal.assert_called_once_with("/tmp/received.png")


class TestReceiveLifecycle(unittest.TestCase):
    def setUp(self):
        # The real event bus, orchestrator, registry and view models stay in use.
        self.native_show = patch.object(WebviewWindow, "show").start()
        self.addCleanup(patch.stopall)
        self.registry = InstantShareSessionRegistry()
        self.orchestrator = InstantShareReceiverOrchestrator(
            session_registry=self.registry, delivery_service=InstantShareDeliveryService(),
        )
        self.factory = InstantShareMiniWindowFactory(
            abort_session=lambda sid: self.orchestrator.abort_session(session_id=sid),
        )
        self.factory.start()
        self.addCleanup(self.factory.stop)

    def test_pin_arriving_first_is_available_to_initial_page_snapshot(self):
        self.factory.show_pin("123456", "session-1")
        self.assertEqual(self.factory._windows["session-1"].snapshot()["pin_code"], "123456")
        self.assertEqual(len(self.factory._windows), 1)

    def test_real_orchestrator_progress_updates_same_window(self):
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        window = self.factory._windows[config.session_id]
        self.orchestrator.handle_trust_handshake_received(session_id=config.session_id, correlation_id=config.correlation_id)
        self.assertIs(self.factory._windows[config.session_id], window)
        self.assertEqual(window.snapshot()["phase"], "negotiating")

    def test_cancel_during_pin_negotiation_aborts_real_session(self):
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        self.orchestrator.handle_trust_handshake_received(session_id=config.session_id, correlation_id=config.correlation_id)
        window = self.factory._windows[config.session_id]
        WindowApi(window).cancel()
        self.assertEqual(self.registry.require_session(config.session_id).state, SessionState.ABORTED)
        self.assertNotIn(config.session_id, self.factory._windows)

    def test_dismissed_window_does_not_reopen_on_progress(self):
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        self.factory._windows[config.session_id].close()
        self.orchestrator.handle_trust_handshake_received(session_id=config.session_id, correlation_id=config.correlation_id)
        self.assertNotIn(config.session_id, self.factory._windows)

    def test_stopped_factory_ignores_late_pin_and_events(self):
        self.factory.stop()
        self.factory.show_pin("123456", "late")
        self.factory._on_lifecycle_event(state="queued", session_id="late")
        self.assertEqual(self.factory._windows, {})

    def test_aborted_session_cannot_write_a_late_upload_to_clipboard(self):
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        self.orchestrator.abort_session(session_id=config.session_id)
        clipboard = Mock()
        transfer = TransferHandler(
            session_registry=self.registry,
            delivery_service=InstantShareDeliveryService(clipboard_writer=clipboard),
        )
        with self.assertRaises(InstantShareError) as raised:
            transfer.receive_text(
                session_id=config.session_id, correlation_id=config.correlation_id,
                body=b'{"text_utf8":"late payload"}',
            )
        self.assertEqual(raised.exception.error_code.value, "USER_ABORTED")
        clipboard.write_text.assert_not_called()

    def test_aborted_session_cannot_save_a_late_image(self):
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        self.orchestrator.abort_session(session_id=config.session_id)
        transfer = TransferHandler(
            session_registry=self.registry, delivery_service=InstantShareDeliveryService(),
        )
        with self.assertRaises(InstantShareError) as raised:
            transfer.receive_image(
                session_id=config.session_id, correlation_id=config.correlation_id,
                body=b"image", content_type="image/png", filename="late.png",
            )
        self.assertEqual(raised.exception.error_code.value, "USER_ABORTED")

    def make_runtime(self):
        # Keep real runtime wiring; replace only OS identity and app-storage edges.
        import tempfile
        from pathlib import Path
        from instant_sharing.sender_validation import SenderIdentity

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        with patch("instant_sharing.runtime.initialize_device_identity"), \
             patch("instant_sharing.runtime.get_app_data_path", return_value=root), \
             patch("instant_sharing.unix_socket_server._group_container_socket_path", return_value=root / "is.sock"):
            return InstantShareRuntime(
                session_registry=self.registry, orchestrator=self.orchestrator,
                trust_session_registry=TrustSessionRegistry(), device_id_provider=lambda: "test-device",
                sender_identity=SenderIdentity.from_config_dir(root, device_id="test-device"),
            )

    def test_runtime_cancel_invalidates_pending_trust(self):
        runtime = self.make_runtime()
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        runtime.trust_session_registry.create_session(
            session_id=config.session_id, correlation_id=config.correlation_id,
        )
        runtime.abort_session(config.session_id)
        self.assertEqual(self.registry.require_session(config.session_id).state, SessionState.ABORTED)
        self.assertIsNone(runtime.trust_session_registry.get_session(config.session_id))

    def test_repeated_cancel_is_harmless(self):
        runtime = self.make_runtime()
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        runtime.abort_session(config.session_id)
        runtime.abort_session(config.session_id)
        self.assertEqual(self.registry.require_session(config.session_id).state, SessionState.ABORTED)

    def test_cancel_after_transfer_finishes_keeps_success_and_closes_window(self):
        runtime = self.make_runtime()
        config = connection_config()
        self.orchestrator.handle_connection_config(config)
        window = self.factory._windows[config.session_id]
        self.registry.transition(config.session_id, SessionState.TRANSFERRING)
        self.registry.transition(config.session_id, SessionState.DELIVERING)
        self.registry.transition(config.session_id, SessionState.DONE)
        self.factory._abort_session = runtime.abort_session
        WindowApi(window).cancel()
        self.assertEqual(self.registry.require_session(config.session_id).state, SessionState.DONE)
        self.assertNotIn(config.session_id, self.factory._windows)


class TestOutgoingLifecycle(unittest.TestCase):
    def setUp(self):
        patch.object(WebviewWindow, "show").start()
        self.addCleanup(patch.stopall)
        self.created = []
        self.expired = []
        self.claimed = []
        self.handler = QRTriggerHandler(
            on_stash_created=lambda stash: self.created.append(stash.stash_id),
            on_stash_expired=self.expired.append,
            on_stash_claimed=lambda sid, peer: self.claimed.append((sid, peer)),
        )
        self.factory = QRTriggerMiniWindowFactory(self.handler, pc_port=8000, pc_tls_port=8443)
        self.factory.start()
        self.addCleanup(self.factory.stop)
        self.stash_id = self.handler.handle_trigger({"type": "text", "content": "hello"})["stash_id"]
        self.addCleanup(self.handler.cancel_stash, self.stash_id)

    def test_start_is_idempotent_and_preserves_previous_callback(self):
        self.factory.start()
        self.assertEqual(self.created, [self.stash_id])
        self.assertEqual(len(self.factory._windows), 1)

    def test_qr_state_hides_payload_and_removes_qr_on_expiry(self):
        window = self.factory._windows[self.stash_id]
        self.assertTrue(window.snapshot()["qr_image"].startswith("data:image/png;base64,"))
        self.assertNotIn("content", window.snapshot())
        self.handler._on_expiry_timer_fired(self.stash_id)
        self.assertEqual(window.snapshot()["phase"], "expired")
        self.assertEqual(window.snapshot()["qr_image"], "")
        self.assertEqual(self.expired, [self.stash_id])

    def test_cancel_invalidates_real_stash(self):
        WindowApi(self.factory._windows[self.stash_id]).cancel()
        self.assertTrue(self.handler.get_stash(self.stash_id).expired)
        self.assertNotIn(self.stash_id, self.factory._windows)

    def test_claimed_window_still_disposed_on_factory_stop(self):
        window = self.factory._windows[self.stash_id]
        self.factory._on_stash_claimed(self.stash_id, "Phone")
        self.assertEqual(window.snapshot()["peer_device_name"], "Phone")
        self.assertEqual(self.claimed, [(self.stash_id, "Phone")])
        self.factory.stop()
        self.assertTrue(window._closed)
        self.assertIsNone(window._auto_close_timer)

    def test_stop_restores_original_callbacks(self):
        self.factory.stop()
        self.handler._on_stash_claimed("restored", "Phone")
        self.assertEqual(self.claimed, [("restored", "Phone")])


class TestNativeBoundaries(unittest.TestCase):
    def test_qr_contract_matches_mobile_url(self):
        self.assertEqual(build_qr_url(ips=["192.168.1.2", "10.0.0.2"], port=8000, tls_port=8443,
                                     session_id="session-1", opt_code="012345"),
                         "https://dl.boldman.net/share?ips=192.168.1.2,10.0.0.2&p=8000&sp=8443&sid=session-1&opt=012345")

    def test_qr_data_url_is_a_decodable_png(self):
        data = base64.b64decode(render_qr_data_url("hello").split(",", 1)[1])
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.width, image.height)

    def test_native_clipboard_validates_image_before_writing(self):
        with patch("pc_common.clipboard._write_linux_clipboard") as write, patch("sys.platform", "linux"):
            with self.assertRaises(OSError):
                NativeClipboardWriter().write_image_bytes(b"invalid")
            write.assert_not_called()

    def test_native_clipboard_converts_to_png_at_linux_boundary(self):
        image = io.BytesIO()
        Image.new("RGB", (2, 2)).save(image, format="JPEG")
        with patch("pc_common.clipboard._write_linux_clipboard") as write, patch("sys.platform", "linux"):
            NativeClipboardWriter().write_image_bytes(image.getvalue())
            data, mime = write.call_args.args
            self.assertEqual(mime, "image/png")
            self.assertTrue(data.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
