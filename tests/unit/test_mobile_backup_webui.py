"""Verify web backup commands against the real pairing and storage services.

Author: Codex
Created: 2026-11-29
"""
import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient
from PIL import Image

from dt_image_search.bm_context import BMContext
from dt_image_search.index_server.app import create_app
from dt_image_search.mobile.mobile_pairing_service import MobilePairingService
from dt_image_search.mobile.mobile_pairing_session import MobilePlatform
from dt_image_search.mobile.mobile_transfer_service import (
    MOBILE_TRANSFER_ASSET_PROOF_PURPOSE,
    MOBILE_TRANSFER_COMPLETE_PROOF_PURPOSE,
    MOBILE_TRANSFER_SCHEMA,
    MOBILE_TRANSFER_START_PROOF_PURPOSE,
)
from dt_image_search.mobile.mobile_trust_proof import derive_trust_proof_b64
from dt_image_search.mobile.transport.lan_http_adapter import LanHttpEndpointInfo
from dt_image_search.mobile.transport.usb_ws_adapter import UsbTransportState
from dt_image_search.model.dts_db import create_db_conn
from pc_common.model.dts_fs import get_app_private_name
from pc_common.telemetry.telemetry_client import init_telemetry


class TestMobileBackupWebUI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.destination = self.root / "backups"
        self.destination.mkdir()
        environment = patch.dict(os.environ, {
            f"BM_DATA_PATH_{get_app_private_name()}": directory.name, "IS_TESTING": "true",
        })
        environment.start()
        self.addCleanup(environment.stop)
        init_telemetry(
            device_id="test", session_id="test", revision="", log_level=50,
            root_trace_sample_rate=0, service_name="backup-webui-tests", log_handlers=[],
        )
        transport = MagicMock()
        transport.start_lan.return_value = LanHttpEndpointInfo(
            endpoint_url="http://127.0.0.1:50123/api/mobile/pairing/claim",
            endpoint_urls=("http://127.0.0.1:50123/api/mobile/pairing/claim",),
        )
        transport.start_usb.return_value = UsbTransportState.READY
        transport.start_aoa.return_value = UsbTransportState.READY
        transport.usb_state = UsbTransportState.READY
        transport.usb_last_probe_error = None
        transport.aoa_last_probe_error = None
        patcher = patch.object(MobilePairingService, "_build_transport_manager", return_value=transport)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.queued_folders = []
        worker = patch("dt_image_search.browse.folder_service.add_index_worker", side_effect=lambda **kwargs: self.queued_folders.append(kwargs["folder"]))
        worker.start()
        self.addCleanup(worker.stop)
        watcher = patch("dt_image_search.browse.folder_service.watch_folder")
        watcher.start()
        self.addCleanup(watcher.stop)
        ctx = BMContext(1, "", "test-model", "test", True, "https://example.invalid")
        self.app = create_app(ctx, "backup-token")
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.headers = {"X-Auth-Token": "backup-token"}

    def get(self):
        return self.client.get("/mobile-backup", headers=self.headers).json()

    def post(self, path, body=None):
        return self.client.post("/mobile-backup" + path, json=body, headers=self.headers)

    def start(self, folder_id=None):
        response = self.post("/pairing", {"destination_parent": str(self.destination), "folder_id": folder_id})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["pairing"]

    def claim(self, device="phone-one", token=None):
        coordinator = self.app.state.mobile_backup
        token = token or coordinator._draft.token_for(MobilePlatform.IOS)
        status, result = coordinator._pairing.handle_pairing_request({
            "schema": "dtis.mobile-pairing.v1",
            "sid": coordinator._draft.session_id,
            "opt": token.one_time_passcode,
            "platform": "ios",
            "device_uuid": device,
            "device_name": f"iPhone {device}",
            "client_nonce": "webui-test",
        })
        return status, result

    def transfer_payload(self, purpose=MOBILE_TRANSFER_START_PROOF_PURPOSE):
        pairing = self.get()["pairing"]
        with create_db_conn() as conn:
            row = conn.execute("SELECT device_uuid, trust_key_b64 FROM mobile_devices LIMIT 1").fetchone()
        return {
            "schema": MOBILE_TRANSFER_SCHEMA, "session_id": pairing["session_id"],
            "device_uuid": row["device_uuid"],
            "trust_proof": derive_trust_proof_b64(
                trust_key_b64=row["trust_key_b64"], purpose=purpose, schema=MOBILE_TRANSFER_SCHEMA,
                session_id=pairing["session_id"], device_uuid=row["device_uuid"],
            ),
        }

    def test_all_backup_commands_require_authentication(self):
        for method, path in [
            ("get", ""), ("post", "/pairing"), ("post", "/pairing/old/refresh"),
            ("delete", "/pairing/old"), ("post", "/pairing/old/decision"),
            ("post", "/sessions/old/stop"), ("get", "/usb-support"), ("post", "/usb-support/install"),
        ]:
            with self.subTest(path=path):
                response = getattr(self.client, method)("/mobile-backup" + path)
                self.assertEqual(response.status_code, 401)
        self.assertIsNone(self.app.state.mobile_backup)

    def test_pairing_returns_real_qr_and_survives_page_reload(self):
        pairing = self.start()
        encoded = pairing["qr_image"].split(",", 1)[1]
        with Image.open(BytesIO(base64.b64decode(encoded))) as image:
            self.assertEqual(image.format, "PNG")
        restored = self.get()["pairing"]
        self.assertEqual(restored["session_id"], pairing["session_id"])
        self.assertEqual(restored["qr_image"], pairing["qr_image"])
        self.assertNotIn("trust_key", str(self.get()))

    def test_invalid_destination_does_not_open_pairing(self):
        response = self.post("/pairing", {"destination_parent": str(self.root / "missing")})
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.get()["pairing"])

    def test_duplicate_and_stale_commands_cannot_replace_live_pairing(self):
        pairing = self.start()
        self.assertEqual(self.post("/pairing", {"destination_parent": str(self.destination)}).status_code, 409)
        self.assertEqual(self.post("/pairing/old/refresh").status_code, 409)
        self.assertEqual(self.get()["pairing"]["session_id"], pairing["session_id"])

    def test_expired_qr_can_be_refreshed_and_old_qr_is_rejected(self):
        pairing = self.start()
        old_token = self.app.state.mobile_backup._draft.token_for(MobilePlatform.IOS)
        future = datetime.now(timezone.utc) + timedelta(minutes=16)
        with patch("dt_image_search.mobile.mobile_pairing_session._utc_now", return_value=future):
            self.assertEqual(self.get()["pairing"]["state"], "expired")
        response = self.post(f"/pairing/{pairing['session_id']}/refresh")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["pairing"]["qr_image"], pairing["qr_image"])
        self.assertEqual(self.claim(token=old_token)[0], 403)
        self.assertEqual(self.claim()[0], 200)
        self.assertEqual(self.post(f"/pairing/{pairing['session_id']}/refresh").status_code, 409)

    def test_cancel_invalidates_qr_and_allows_new_session(self):
        pairing = self.start()
        response = self.client.delete(f"/mobile-backup/pairing/{pairing['session_id']}", headers=self.headers)
        self.assertEqual(response.status_code, 204)
        self.assertIsNone(self.get()["pairing"])
        self.assertNotEqual(self.start()["session_id"], pairing["session_id"])

    def test_real_transfer_reports_counts_saves_photo_and_queues_index(self):
        self.start()
        self.assertEqual(self.claim()[0], 200)
        transfer = self.app.state.mobile_backup._pairing._transfer_service
        payload = self.transfer_payload()
        self.assertEqual(transfer.handle_start_request({**payload, "total_assets": 1})[0], 200)
        image_bytes = BytesIO()
        Image.new("RGB", (3, 3)).save(image_bytes, "PNG")
        content = image_bytes.getvalue()
        status, stored = transfer.handle_asset_upload(
            metadata_payload={
                **self.transfer_payload(MOBILE_TRANSFER_ASSET_PROOF_PURPOSE),
                "asset_id": "asset-one", "filename": "photo.png", "media_type": "image",
                "created_at": "2026-11-29T10:00:00+00:00", "updated_at": "2026-11-29T10:00:00+00:00",
            },
            body_stream=BytesIO(content), content_length=len(content),
        )
        self.assertEqual(status, 200, stored)
        snapshot = self.get()
        self.assertEqual(snapshot["folders"][0]["status"], "transferring")
        self.assertEqual(snapshot["folders"][0]["transferred_count"], 1)
        folder = snapshot["folders"][0]
        self.assertEqual((Path(folder["folder_path"]) / stored["local_relative_path"]).read_bytes(), content)
        self.assertEqual([str(entry.id) for entry in self.queued_folders], [folder["folder_id"]])
        self.assertEqual(transfer.handle_complete_request({
            **self.transfer_payload(MOBILE_TRANSFER_COMPLETE_PROOF_PURPOSE),
            "transferred_count": 1, "failed_count": 0,
        })[0], 200)
        snapshot = self.get()
        self.assertEqual(snapshot["folders"][0]["status"], "completed")
        self.assertIsNotNone(snapshot["folders"][0]["last_backup_at"])
        self.assertNotIn("trust_key", str(snapshot))
        self.start(folder["folder_id"])
        self.assertEqual(self.claim()[0], 200)
        self.assertEqual(self.get()["folders"][0]["folder_path"], folder["folder_path"])

    def test_stop_paired_backup_blocks_further_mobile_transfer(self):
        pairing = self.start()
        self.assertEqual(self.claim()[0], 200)
        payload = self.transfer_payload()
        self.assertEqual(self.post("/pairing", {"destination_parent": str(self.destination)}).status_code, 409)
        response = self.post(f"/sessions/{pairing['session_id']}/stop")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["folders"][0]["status"], "stopped_by_mobile")
        transfer = self.app.state.mobile_backup._pairing._transfer_service
        self.assertEqual(transfer.handle_start_request({**payload, "total_assets": 1})[0], 403)
        self.start()

    def test_replacement_phone_requires_explicit_decision(self):
        for decision in ("continue_in_selected_folder", "backup_in_new_folder", "cancel"):
            with self.subTest(decision=decision):
                if self.get()["pairing"]:
                    current = self.get()["pairing"]["session_id"]
                    self.client.delete(f"/mobile-backup/pairing/{current}", headers=self.headers)
                pairing = self.start()
                device = f"original-{decision}"
                self.assertEqual(self.claim(device)[0], 200)
                self.post(f"/sessions/{pairing['session_id']}/stop")
                folder = next(folder for folder in self.get()["folders"] if folder["device_name"] == f"iPhone {device}")
                pairing = self.start(folder["folder_id"])
                status, result = self.claim(f"replacement-{decision}")
                self.assertEqual(status, 200)
                self.assertEqual(result["backup_state"], "pairing_mismatched")
                deadline = time.monotonic() + 2
                while self.get()["pairing"]["mismatch"] is None and time.monotonic() < deadline:
                    threading.Event().wait(0.01)
                self.assertIsNotNone(self.get()["pairing"]["mismatch"])
                response = self.post(f"/pairing/{pairing['session_id']}/decision", {"decision": decision})
                self.assertEqual(response.status_code, 200)
                deadline = time.monotonic() + 2
                while self.get()["pairing"]["state"] == "pairing_mismatched" and time.monotonic() < deadline:
                    threading.Event().wait(0.01)
                state = self.get()["pairing"]["state"]
                self.assertEqual(state, "pairing_stopped" if decision == "cancel" else "accepted")
                if decision == "continue_in_selected_folder":
                    self.assertEqual(self.get()["pairing"]["folder_path"], folder["folder_path"])
                elif decision == "backup_in_new_folder":
                    self.assertNotEqual(self.get()["pairing"]["folder_path"], folder["folder_path"])
                if state == "accepted":
                    self.post(f"/sessions/{pairing['session_id']}/stop")


if __name__ == "__main__":
    unittest.main()
