import os
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from instant_sharing.contracts import SessionState
from instant_sharing.runtime import InstantShareRuntime


class _ClipboardRecorder:
    def __init__(self):
        self.texts = []
        self.images = []

    def write_text(self, text: str) -> None:
        self.texts.append(text)

    def write_image_bytes(self, image_bytes: bytes) -> None:
        self.images.append(image_bytes)


def _connection_config_payload():
    return {
        "session_id": str(uuid.uuid4()),
        "mobile_port": 8443,
        "mobile_ip_list": ["192.168.1.20", "fe80::10"],
        "correlation_id": str(uuid.uuid4()),
        "flow_id": "instant_share",
        "payload_class": "text",
        "target_intent": "clipboard_only",
        "trust_mode": "first_share",
    }


class TestInstantShareRuntime(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config_dir = Path(directory.name)
        socket_path = self.config_dir / "is.sock"
        socket_location = patch(
            "instant_sharing.unix_socket_server._group_container_socket_path",
            return_value=socket_path,
        )
        socket_location.start()
        self.addCleanup(socket_location.stop)
        data_location = patch("instant_sharing.runtime.get_app_data_path", return_value=self.config_dir)
        data_location.start()
        self.addCleanup(data_location.stop)

    def test_runtime_start_respects_feature_flag(self):
        disabled_runtime = InstantShareRuntime(
            is_enabled=lambda: False,
            clipboard_writer=_ClipboardRecorder(),
            config_dir=self.config_dir,
            desktop_name_provider=lambda: "SnapGet Runtime Test",
        )
        self.addCleanup(disabled_runtime.stop)

        self.assertFalse(disabled_runtime.start())
        self.assertFalse(disabled_runtime.is_running)

    def test_runtime_start_and_stop_manage_ble_daemon(self):
        heartbeat_event = threading.Event()
        runtime = InstantShareRuntime(
            is_enabled=lambda: True,
            clipboard_writer=_ClipboardRecorder(),
            heartbeat=heartbeat_event.set,
            poll_interval_seconds=0.01,
            config_dir=self.config_dir,
            desktop_name_provider=lambda: "SnapGet Runtime Test",
        )
        self.addCleanup(runtime.stop)

        self.assertTrue(runtime.start())
        self.assertTrue(heartbeat_event.wait(timeout=1.0))
        self.assertTrue(runtime.is_running)

        runtime.stop()

        self.assertFalse(runtime.is_running)

    def test_runtime_bootstraps_connection_config_into_queued_session(self):
        runtime = InstantShareRuntime(
            is_enabled=lambda: False,
            clipboard_writer=_ClipboardRecorder(),
            config_dir=self.config_dir,
            desktop_name_provider=lambda: "SnapGet Runtime Test",
        )
        self.addCleanup(runtime.stop)

        session = runtime.bootstrap_connection_config(_connection_config_payload())
        session_id = session.connection_config.session_id

        self.assertEqual(session.state, SessionState.QUEUED)
        self.assertEqual(runtime.ble_service.active_connection_config.session_id, session_id)
        self.assertEqual(runtime.session_registry.require_session(session_id).state, SessionState.QUEUED)

    def test_runtime_stays_alive_offline_and_reports_pending_discovery(self):
        runtime = InstantShareRuntime(
            is_enabled=lambda: True,
            clipboard_writer=_ClipboardRecorder(),
            config_dir=self.config_dir,
            desktop_name_provider=lambda: "SnapGet Runtime Test",
        )
        self.addCleanup(runtime.stop)
        with patch("instant_sharing.lan_discovery.psutil.net_if_addrs", return_value={}), \
             patch("instant_sharing.runtime.log") as runtime_log:
            try:
                self.assertTrue(runtime.start())
                self.assertTrue(runtime.is_running)
                self.assertTrue(runtime.mdns_advertiser.is_running)
                self.assertFalse(runtime.mdns_advertiser.is_advertising)
                attributes = runtime_log.call_args.kwargs["attributes"]
                self.assertTrue(attributes["instant_share.mdns_worker_started"])
                self.assertFalse(attributes["instant_share.mdns_ok"])
            finally:
                runtime.stop()


if __name__ == "__main__":
    unittest.main()
