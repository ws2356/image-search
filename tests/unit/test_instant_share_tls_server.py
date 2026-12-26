"""Tests for app-layer signature auth on the instant-share TLS server endpoints.

These tests exercise `_build_tls_app` with FastAPI's TestClient (no real TLS) to
verify that all `/transfer/*` endpoints require and validate the signature headers.
"""

from __future__ import annotations

import base64
import io
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from cryptography import x509 as crypto_x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import datetime
import ipaddress
import uuid
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from instant_sharing.contracts import (
    FEATURES_PATH,
    FEATURE_MOBILE_TO_PC_FILE_UPLOAD,
    TRANSFER_DOWNLOAD_PATH,
    TRANSFER_IMAGE_PATH,
    TRANSFER_FILE_PATH,
    TRANSFER_MANIFEST_PATH,
    TRANSFER_TEXT_PATH,
    TRUST_HANDSHAKE_PATH,
    PayloadClass,
    SessionState,
    TrustMode,
)
from instant_sharing.https_bootstrap import _Deps, _build_app
from instant_sharing.https_tls_server import _build_tls_app
from instant_sharing.qr_trigger_handler import QRTriggerHandler
from instant_sharing.trust_server import TrustSessionRegistry
from instant_sharing.delivery import InstantShareDeliveryService
from instant_sharing.orchestrator import InstantShareReceiverOrchestrator
from instant_sharing.session import InstantShareSessionRegistry
from instant_sharing.transfer_server import TransferHandler


class _FakeResult:
    def __init__(self, **kwargs: object) -> None:
        self._kwargs = kwargs

    def as_dict(self) -> dict[str, object]:
        return dict(self._kwargs)


class _FakeTransferHandler:
    def receive_text(self, **kwargs: object) -> _FakeResult:
        return _FakeResult(output_file_path="")

    def receive_image(self, **kwargs: object) -> _FakeResult:
        return _FakeResult(output_file_path="")


def _base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _generate_mobile_cert(device_uuid: str) -> tuple[ec.EllipticCurvePrivateKey, str]:
    """Generate a P-256 ECDSA key + self-signed cert with a device UUID extension."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    subject = issuer = crypto_x509.Name([
        crypto_x509.NameAttribute(NameOID.COMMON_NAME, "iPhone"),
    ])
    device_id_oid = crypto_x509.ObjectIdentifier("2.25.37020860436019521")
    extensions = [
        crypto_x509.SubjectAlternativeName([crypto_x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]),
        crypto_x509.UnrecognizedExtension(
            device_id_oid,
            device_uuid.encode("utf-8"),
        ),
    ]
    now = datetime.datetime.utcnow()
    cert = (
        crypto_x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(1)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(extensions[0], critical=False)
        .add_extension(extensions[1], critical=False)
        .sign(private_key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
    return private_key, cert_pem


class TestTLSServerSignatureAuth(unittest.TestCase):
    DEVICE_UUID = "ios-device-uuid-1234"
    SESSION_ID = "11111111-1111-1111-1111-111111111111"

    def setUp(self) -> None:
        self.private_key, self.cert_pem = _generate_mobile_cert(self.DEVICE_UUID)
        self.signature = _base64url_encode(
            self.private_key.sign(
                self.SESSION_ID.encode("utf-8"),
                ec.ECDSA(hashes.SHA256()),
            )
        )
        self.transfer_handler = _FakeTransferHandler()
        self.deps = _Deps(
            trust_session_registry=TrustSessionRegistry(),
            transfer_handler=self.transfer_handler,
            session_registry=MagicMock(),
            orchestrator=MagicMock(),
        )

    def _headers(self, *, session_id: str | None = None, signature: str | None = None) -> dict[str, str]:
        return {
            "X-Session-Id": session_id if session_id is not None else self.SESSION_ID,
            "X-Peer-Device-Id": self.DEVICE_UUID,
            "X-Session-Signature": signature if signature is not None else self.signature,
            "X-Session-Signature-Alg": "ecdsa-sha256",
        }

    def _patch_cert(self):
        return patch(
            "instant_sharing.security.load_peer_certificate",
            return_value=self.cert_pem,
        )

    def test_transfer_text_without_signature_headers_returns_401(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client:
            resp = client.post(TRANSFER_TEXT_PATH, json={"text_utf8": "hello"})
        self.assertEqual(resp.status_code, 401)

    def test_transfer_text_with_valid_signature_succeeds(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client, self._patch_cert():
            resp = client.post(
                TRANSFER_TEXT_PATH,
                json={"text_utf8": "hello"},
                headers=self._headers(),
            )
        self.assertEqual(resp.status_code, 200)

    def test_transfer_image_with_invalid_signature_returns_401(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client, self._patch_cert():
            resp = client.post(
                TRANSFER_IMAGE_PATH,
                content=b"\x89PNG\r\n\x1a\n",
                headers={
                    **self._headers(),
                    "Content-Type": "image/png",
                    "X-Session-Signature": _base64url_encode(b"\x00" * 64),
                },
            )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["error_code"], "SESSION_SIGNATURE_INVALID")

    def test_transfer_file_requires_a_valid_signature(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client, self._patch_cert():
            missing = client.post(TRANSFER_FILE_PATH, content=b"file")
            invalid = client.post(TRANSFER_FILE_PATH, content=b"file", headers=self._headers(signature="invalid"))
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(invalid.status_code, 401)

    def test_streamed_file_batch_is_saved_even_when_images_use_clipboard(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            registry = InstantShareSessionRegistry()
            delivery = InstantShareDeliveryService(image_delivery_mode="clipboard", downloads_dir=Path(directory))
            deps = _Deps(
                trust_session_registry=TrustSessionRegistry(), session_registry=registry,
                transfer_handler=TransferHandler(session_registry=registry, delivery_service=delivery),
                orchestrator=InstantShareReceiverOrchestrator(session_registry=registry, delivery_service=delivery),
            )
            with TestClient(_build_tls_app(deps)) as client, self._patch_cert():
                headers = {**self._headers(), "X-File-Count": "2", "X-Instant-Share-Filename": "document.txt"}
                for content in (b"original document", b""):
                    response = client.post(TRANSFER_FILE_PATH, content=content, headers=headers)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertTrue(response.json()["accepted"])
                excess = client.post(TRANSFER_FILE_PATH, content=b"excess", headers=headers)
                self.assertEqual(excess.json()["error_code"], "TRANSFER_LIMIT_EXCEEDED")
                self.assertEqual((Path(directory) / "document.txt").read_bytes(), b"original document")
                self.assertEqual((Path(directory) / "document-2.txt").read_bytes(), b"")

    def test_binary_uploads_preserve_bytes_for_first_share_and_trusted_revisit(self) -> None:
        binary = bytes(range(256)) * 1024
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
            zipped.writestr("payload.bin", binary)
        cases = (
            ("video.mp4", "video/mp4", b"\x00\x00\x00\x18ftypmp42" + binary),
            ("archive.zip", "application/zip", archive.getvalue()),
            ("unknown.bin", "application/octet-stream", binary),
        )
        for trust_mode in (TrustMode.FIRST_SHARE, TrustMode.TRUSTED_DIRECT):
            with self.subTest(trust_mode=trust_mode), tempfile.TemporaryDirectory() as directory:
                registry = InstantShareSessionRegistry()
                trusts = TrustSessionRegistry()
                delivery = InstantShareDeliveryService(
                    image_delivery_mode="clipboard", downloads_dir=Path(directory),
                )
                deps = _Deps(
                    trust_session_registry=trusts,
                    session_registry=registry,
                    transfer_handler=TransferHandler(session_registry=registry, delivery_service=delivery),
                    orchestrator=InstantShareReceiverOrchestrator(
                        session_registry=registry, delivery_service=delivery, trust_session_registry=trusts,
                    ),
                )
                with TestClient(_build_tls_app(deps)) as client, self._patch_cert():
                    if trust_mode is TrustMode.FIRST_SHARE:
                        with TestClient(_build_app(deps)) as bootstrap:
                            response = bootstrap.post(
                                TRUST_HANDSHAKE_PATH,
                                headers={
                                    "X-Session-Id": self.SESSION_ID,
                                    "X-Correlation-Id": self.SESSION_ID,
                                },
                                json={
                                    "mobile_dh_public_key": _base64url_encode(os.urandom(32)),
                                    "mobile_nonce": _base64url_encode(os.urandom(32)),
                                    "payload_class": "file",
                                    "target_intent": "clipboard_or_file",
                                    "trust_mode": trust_mode.value,
                                },
                            )
                        self.assertEqual(response.status_code, 200, response.text)
                        # Trust confirmation has its own protocol tests; begin at its completed state.
                        trusts.require_session(self.SESSION_ID).mark_trusted()

                    for index, (filename, content_type, content) in enumerate(cases, start=1):
                        with self.subTest(filename=filename):
                            response = client.post(
                                TRANSFER_FILE_PATH,
                                content=(
                                    content[offset:offset + 8192]
                                    for offset in range(0, len(content), 8192)
                                ),
                                headers={
                                    **self._headers(),
                                    "Content-Type": content_type,
                                    "X-Instant-Share-Filename": filename,
                                    "X-File-Count": str(len(cases)),
                                },
                            )
                            self.assertEqual(response.status_code, 200, response.text)
                            self.assertIs(response.json()["accepted"], True)
                            self.assertEqual(response.json()["bytes_received"], len(content))
                            self.assertEqual((Path(directory) / filename).read_bytes(), content)
                            session = registry.require_session(self.SESSION_ID)
                            self.assertEqual(session.connection_config.metadata.payload_class, PayloadClass.FILE)
                            self.assertEqual(session.connection_config.metadata.trust_mode, trust_mode)
                            self.assertEqual(session.received_count, index)
                            self.assertEqual(
                                session.state,
                                SessionState.DONE if index == len(cases) else SessionState.TRANSFERRING,
                            )
                self.assertEqual(len(list(Path(directory).iterdir())), len(cases))

    def test_file_upload_rejects_path_traversal_and_invalid_batch_counts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            registry = InstantShareSessionRegistry()
            delivery = InstantShareDeliveryService(downloads_dir=Path(directory))
            deps = _Deps(
                trust_session_registry=TrustSessionRegistry(), session_registry=registry,
                transfer_handler=TransferHandler(session_registry=registry, delivery_service=delivery),
                orchestrator=InstantShareReceiverOrchestrator(session_registry=registry, delivery_service=delivery),
            )
            with TestClient(_build_tls_app(deps)) as client, self._patch_cert():
                invalid = client.post(TRANSFER_FILE_PATH, content=b"document",
                    headers={**self._headers(), "X-File-Count": "invalid"})
                self.assertEqual(invalid.status_code, 400)
                traversal = client.post(TRANSFER_FILE_PATH, content=b"document",
                    headers={**self._headers(), "X-Instant-Share-Filename": "../escape.txt"})
                self.assertEqual(traversal.json()["error_code"], "DELIVERY_PATH_INVALID")
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_positive_file_feature_query_is_backed_by_a_working_binary_upload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            registry = InstantShareSessionRegistry()
            delivery = InstantShareDeliveryService(downloads_dir=Path(directory))
            deps = _Deps(
                trust_session_registry=TrustSessionRegistry(),
                session_registry=registry,
                transfer_handler=TransferHandler(session_registry=registry, delivery_service=delivery),
                orchestrator=InstantShareReceiverOrchestrator(
                    session_registry=registry, delivery_service=delivery,
                ),
                transfer_available=lambda: True,
            )
            with TestClient(_build_app(deps)) as bootstrap, \
                    TestClient(_build_tls_app(deps)) as transfer, self._patch_cert():
                query = bootstrap.get(FEATURES_PATH, params={"feature": FEATURE_MOBILE_TO_PC_FILE_UPLOAD})
                self.assertEqual(query.status_code, 200)
                self.assertIs(query.json()["features"][FEATURE_MOBILE_TO_PC_FILE_UPLOAD], True)
                self.assertEqual(registry.get_active_sessions(), [])
                self.assertEqual(list(Path(directory).iterdir()), [])

                content = bytes(range(256)) * 1024
                response = transfer.post(
                    TRANSFER_FILE_PATH,
                    content=content,
                    headers={
                        **self._headers(),
                        "Content-Type": "application/octet-stream",
                        "X-Instant-Share-Filename": "binary.bin",
                        "X-File-Count": "1",
                    },
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIs(response.json()["accepted"], True)
                self.assertEqual((Path(directory) / "binary.bin").read_bytes(), content)
                self.assertEqual(registry.require_session(self.SESSION_ID).state, SessionState.DONE)

    def test_transfer_manifest_requires_signature(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client, self._patch_cert():
            resp_no_sig = client.post(TRANSFER_MANIFEST_PATH, headers={"X-Session-Id": self.SESSION_ID})
            self.assertEqual(resp_no_sig.status_code, 401)

            resp_with_sig = client.post(
                TRANSFER_MANIFEST_PATH,
                headers=self._headers(),
            )
            self.assertEqual(resp_with_sig.status_code, 404)
            self.assertEqual(resp_with_sig.json()["error_code"], "SESSION_NOT_FOUND")

    def test_transfer_download_requires_signature(self) -> None:
        app = _build_tls_app(self.deps)
        with TestClient(app) as client, self._patch_cert():
            resp_no_sig = client.post(f"{TRANSFER_DOWNLOAD_PATH}/0", headers={"X-Session-Id": self.SESSION_ID})
            self.assertEqual(resp_no_sig.status_code, 401)

            resp_with_sig = client.post(
                f"{TRANSFER_DOWNLOAD_PATH}/0",
                headers=self._headers(),
            )
            self.assertEqual(resp_with_sig.status_code, 404)
            self.assertEqual(resp_with_sig.json()["error_code"], "SESSION_NOT_FOUND")

    def test_transfer_download_preserves_pdf_bytes_and_manifest_filenames(self) -> None:
        trusts = self.deps.trust_session_registry
        handler = QRTriggerHandler(trust_session_registry=trusts)
        self.deps.qr_trigger_handler = handler
        filenames = ("guide.pdf", "公积金指南.pdf")
        pdf_bytes = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n%%EOF\n"
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for filename in filenames:
                path = Path(directory) / filename
                path.write_bytes(pdf_bytes)
                files.append({"file_path": str(path), "filename": filename})
            stash = handler.handle_trigger({"type": "file", "files": files})
            self.addCleanup(handler.cancel_stash, stash["stash_id"])
            session_id = stash["session_id"]
            trusts.require_session(session_id).mark_trusted()
            signature = _base64url_encode(
                self.private_key.sign(session_id.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
            )
            headers = self._headers(session_id=session_id, signature=signature)

            with TestClient(_build_tls_app(self.deps)) as client, self._patch_cert():
                manifest = client.post(TRANSFER_MANIFEST_PATH, headers=headers)
                self.assertEqual(manifest.status_code, 200, manifest.text)
                self.assertEqual(
                    [entry["filename"] for entry in manifest.json()["files"]],
                    list(filenames),
                )

                ascii_file = client.post(f"{TRANSFER_DOWNLOAD_PATH}/0", headers=headers)
                self.assertEqual(ascii_file.status_code, 200, ascii_file.text)
                self.assertEqual(ascii_file.headers["X-Original-Filename"], filenames[0])
                self.assertEqual(ascii_file.content, pdf_bytes)

                chinese_file = client.post(f"{TRANSFER_DOWNLOAD_PATH}/1", headers=headers)
                self.assertEqual(chinese_file.status_code, 200, chinese_file.text)
                self.assertEqual(chinese_file.content, pdf_bytes)
                self.assertEqual(
                    chinese_file.headers["Content-Disposition"],
                    "attachment; filename*=UTF-8''%E5%85%AC%E7%A7%AF%E9%87%91%E6%8C%87%E5%8D%97.pdf",
                )


if __name__ == "__main__":
    unittest.main()
