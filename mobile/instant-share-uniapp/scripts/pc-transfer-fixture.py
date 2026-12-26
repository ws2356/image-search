"""
Purpose: Exercise unchanged desktop transfer routes with isolated storage and clipboard boundaries.
Author: GPT-6 (Codex)
Created: 2026-12-05
"""
from __future__ import annotations

from contextlib import ExitStack
import asyncio
import base64
import json
import hashlib
from pathlib import Path
import sys
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import urllib.request
from cryptography.hazmat.primitives import serialization

CONTROL_OUTPUT = sys.stdout
sys.stdout = sys.stderr

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY))

from dt_image_search.identity import generate_identity
from instant_sharing.delivery import InstantShareDeliveryService
from instant_sharing.https_bootstrap import InstantShareHTTPServer
from instant_sharing.https_bootstrap import _build_app as build_http_app
from instant_sharing.contracts import FEATURES_PATH, TRUST_HANDSHAKE_PATH
from fastapi.responses import JSONResponse, StreamingResponse
from instant_sharing.https_tls_server import InstantShareTLSServer, _build_tls_app as build_tls_app
from instant_sharing.contracts import TRANSFER_DOWNLOAD_PATH, TRANSFER_FILE_PATH, TRANSFER_IMAGE_PATH
from instant_sharing.orchestrator import InstantShareReceiverOrchestrator
from instant_sharing.qr_trigger_handler import QRTriggerHandler
from instant_sharing.session import InstantShareSessionRegistry
from instant_sharing.transfer_server import TransferHandler
from instant_sharing.trust_server import TrustSessionRegistry
from instant_sharing.mdns import DeviceNameAdvertisement, InstantShareBleService, InstantShareMDNSAdvertiser


class FileClipboard:
    """Replace the OS clipboard boundary without changing desktop delivery logic."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def write_text(self, text: str) -> None:
        with (self.directory / "clipboard.ndjson").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(text, ensure_ascii=False) + "\n")

    def write_image_bytes(self, data: bytes) -> None:
        (self.directory / "clipboard-image").write_bytes(data)


def run(directory: Path) -> None:
    """Use real registries, orchestration, delivery, QR claiming and HTTP/TLS servers."""
    control_output = CONTROL_OUTPUT
    directory.mkdir(parents=True, exist_ok=True)
    identity = generate_identity(
        "00000000-0000-4000-8000-000000000001", desktop_name="PC transfer fixture"
    )
    (directory / "pc.pem").write_text(identity.certificate_pem, encoding="ascii")
    peers: dict[str, str] = {}
    registry = TrustSessionRegistry()
    sessions = InstantShareSessionRegistry()
    delivery = InstantShareDeliveryService(
        clipboard_writer=FileClipboard(directory), downloads_dir=directory / "uploads"
    )
    orchestrator = InstantShareReceiverOrchestrator(
        session_registry=sessions, delivery_service=delivery, trust_session_registry=registry
    )
    qr = QRTriggerHandler(trust_session_registry=registry)
    source = directory / "source.bin"
    source.write_bytes(bytes(range(256)) * 4096)
    image = directory / "pixel.png"
    image.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    ))
    retry_source = directory / "retry.bin"
    links = {}
    bodies = {
        "text": {"type": "text", "content": "PC → Android 中文"},
        "html": {"type": "html", "content": "<b>hello</b><script>throw 1</script>"},
        "link": {"type": "link", "content": "https://example.com/?q=snapget"},
        "file": {"type": "file", "file_path": str(source)},
        "image": {"type": "file", "file_path": str(image)},
        "batch": {"type": "file", "files": [
            {"file_path": str(source), "filename": "first.bin"},
            {"file_path": str(source), "filename": "second.bin"},
        ]},
        "cancellation": {"type": "file", "file_path": str(source)},
        "mixed": {"type": "file", "files": [
            {"file_path": str(image), "filename": "pixel.png"},
            {"file_path": str(source), "filename": "source.bin"},
        ]},
        "partial": {"type": "file", "files": [
            {"file_path": str(image), "filename": "pixel.png"},
            {"file_path": str(retry_source), "filename": "retry.bin"},
        ]},
    }

    def create_link(kind: str) -> None:
        if kind == "partial":
            retry_source.write_bytes(source.read_bytes())
        body = bodies[kind]
        result = qr.handle_trigger(body)
        stash = qr.get_stash(result["stash_id"])
        links[kind] = {"sessionId": result["session_id"], "optCode": stash.opt_code}
        if kind == "partial":
            retry_source.unlink()

    for kind in bodies:
        create_link(kind)
    (directory / "links.json").write_text(json.dumps(links), encoding="utf-8")

    latest_pin = {"value": ""}

    def show_pin(pin: str, session_id: str) -> None:
        (directory / f"pin-{session_id}.txt").write_text(pin, encoding="ascii")
        latest_pin["value"] = pin

    dependencies = {
        "trust_session_registry": registry, "session_registry": sessions,
        "orchestrator": orchestrator,
        "transfer_handler": TransferHandler(session_registry=sessions, delivery_service=delivery),
        "qr_trigger_handler": qr, "pin_display_callback": show_pin,
    }
    advertised = "--advertise" in sys.argv
    host = "0.0.0.0" if advertised or "--listen" in sys.argv else "127.0.0.1"
    feature_mode = {"value": "supported"}
    paused_download = threading.Event()
    counts = {"featureQueries": 0, "handshakes": 0, "uploadRequests": 0}
    http = InstantShareHTTPServer(
        host=host, port=0,
        transfer_available=lambda: tls.is_running and feature_mode["value"] != "unsupported",
        **dependencies,
    )
    tls = InstantShareTLSServer(host=host, port=0, **dependencies)
    advertiser = None
    discovery_name = ""
    class FixtureControl(BaseHTTPRequestHandler):
        """Expose test fixture inputs outside the production PC protocol."""

        def do_GET(self) -> None:
            if self.path.startswith("/features/"):
                mode = self.path.removeprefix("/features/")
                if mode not in ("supported", "old", "old405", "unsupported", "error", "invalid", "delayed"):
                    self.send_error(400)
                    return
                feature_mode["value"] = mode
            if self.path == "/restore/partial":
                retry_source.write_bytes(source.read_bytes())
            if self.path == "/pause-download":
                paused_download.set()
            if self.path == "/resume-download":
                paused_download.clear()
            if self.path.startswith("/refresh/"):
                kind = self.path.removeprefix("/refresh/")
                if kind not in bodies:
                    self.send_error(404)
                    return
                create_link(kind)
            state = {
                "httpPort": http.port, "tlsPort": tls.port, "links": links,
                "deviceId": identity.device_id, "pin": latest_pin["value"],
                "discoveryName": discovery_name,
                **counts,
                "featureMode": feature_mode["value"],
                "uploads": sorted(path.name for path in (directory / "uploads").glob("*")),
                "uploadsSha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (directory / "uploads").glob("*") if path.is_file()
                },
                "clipboardTexts": [
                    json.loads(line)
                    for line in (directory / "clipboard.ndjson").read_text(encoding="utf-8").splitlines()
                ] if (directory / "clipboard.ndjson").exists() else [],
            }
            body = json.dumps(state).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            pass

    control = ThreadingHTTPServer(("127.0.0.1", 0), FixtureControl)
    threading.Thread(target=control.serve_forever, daemon=True).start()

    def fixture_http_app(deps):
        app = build_http_app(deps)

        @app.middleware("http")
        async def simulate_desktop_features(request, call_next):
            if request.url.path == TRUST_HANDSHAKE_PATH:
                counts["handshakes"] += 1
            if request.url.path == FEATURES_PATH:
                counts["featureQueries"] += 1
                mode = feature_mode["value"]
                if mode == "old":
                    return JSONResponse({"detail": "Not Found"}, status_code=404)
                if mode == "old405":
                    return JSONResponse({"detail": "Method Not Allowed"}, status_code=405, headers={"Allow": "POST"})
                if mode == "error":
                    return JSONResponse({"detail": "Unavailable"}, status_code=503)
                if mode == "invalid":
                    return JSONResponse({"features": {"mobile_to_pc.file_upload": "true"}})
                if mode == "delayed":
                    response = await call_next(request)

                    async def delayed_body():
                        while feature_mode["value"] == "delayed":
                            yield b" "
                            await asyncio.sleep(0.5)
                        async for chunk in response.body_iterator:
                            yield chunk

                    return StreamingResponse(
                        delayed_body(), status_code=response.status_code,
                        media_type="application/json", headers={"Cache-Control": "no-store"},
                    )
            return await call_next(request)

        return app

    def fixture_tls_app(deps):
        app = build_tls_app(deps)

        @app.middleware("http")
        async def observe_transfers(request, call_next):
            if request.url.path in (TRANSFER_FILE_PATH, TRANSFER_IMAGE_PATH):
                counts["uploadRequests"] += 1
            if (request.url.path.startswith(TRANSFER_DOWNLOAD_PATH + "/") and
                    request.headers.get("X-Session-Id") == links["cancellation"]["sessionId"]):
                while paused_download.is_set():
                    await asyncio.sleep(0.05)
            return await call_next(request)

        return app

    with ExitStack() as stack:
        stack.enter_context(patch("instant_sharing.https_bootstrap._build_app", side_effect=fixture_http_app))
        stack.enter_context(patch("instant_sharing.https_tls_server._build_tls_app", side_effect=fixture_tls_app))
        stack.enter_context(patch("instant_sharing.https_bootstrap.get_device_certificate_pem",
                                  return_value=identity.certificate_pem))
        stack.enter_context(patch("instant_sharing.https_bootstrap.store_peer_certificate",
                                  side_effect=lambda device_id, pem: peers.update({device_id: pem})))
        stack.enter_context(patch("instant_sharing.security.load_peer_certificate",
                                  side_effect=peers.get))
        stack.enter_context(patch("instant_sharing.https_tls_server.get_device_certificate_pem",
                                  return_value=identity.certificate_pem))
        stack.enter_context(patch("instant_sharing.https_tls_server.get_device_private_key_pem",
                                  return_value=identity.private_key.private_bytes(
                                      serialization.Encoding.PEM,
                                      serialization.PrivateFormat.TraditionalOpenSSL,
                                      serialization.NoEncryption(),
                                  ).decode("ascii")))
        try:
            http.start()
            tls.start()
            if advertised:
                discovery_name = f"SnapGet test {control.server_port}"
                advertiser = InstantShareMDNSAdvertiser(
                    ble_service=InstantShareBleService(
                        device_name_provider=lambda: DeviceNameAdvertisement(discovery_name, identity.device_id),
                        bootstrap_handler=lambda _config: None,
                    ),
                    desktop_name=discovery_name, port=http.port, tls_port=tls.port,
                )
                if not advertiser.start():
                    raise RuntimeError("PC fixture mDNS advertisement failed")
            deadline = time.monotonic() + 10
            while True:
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{http.port}/api/instant-share/v1/ping", timeout=1
                    ):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            print(f"READY {http.port} {tls.port} {control.server_port}", file=control_output, flush=True)
            (directory / "endpoints.json").write_text(json.dumps({
                "httpPort": http.port, "tlsPort": tls.port, "controlPort": control.server_port,
            }), encoding="utf-8")
            sys.stdin.readline()
        finally:
            http.stop()
            tls.stop()
            if advertiser is not None:
                advertiser.stop()
            control.shutdown()
            control.server_close()
            for link in links.values():
                session = registry.get_session(link["sessionId"])
                if session is not None:
                    qr._cancel_timer(session.stash_id)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
