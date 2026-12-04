"""
Purpose: Run the existing desktop HTTP trust service with isolated test identity storage.
Author: GPT-6 (Codex)
Created: 2026-12-05
"""
from __future__ import annotations

from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
from unittest.mock import patch

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY))

from dt_image_search.identity import generate_identity
from instant_sharing.https_bootstrap import InstantShareHTTPServer
from instant_sharing.trust_server import TrustFlowType, TrustSessionRegistry


def run(directory: Path) -> None:
    """Expose actual PC routes while keeping certificate writes inside the test process."""
    directory.mkdir(parents=True, exist_ok=True)
    identity = generate_identity(
        "00000000-0000-4000-8000-000000000001", desktop_name="PC integration fixture"
    )
    trusted_peers: dict[str, str] = {}
    registry = TrustSessionRegistry()
    registry.create_session(
        session_id="qr-session", correlation_id="qr-correlation",
        flow_type=TrustFlowType.PC_TO_MOBILE, opt_code="qr-opt-fixture", stash_id="fixture",
    )

    def show_pin(pin: str, session_id: str) -> None:
        (directory / f"pin-{session_id}.txt").write_text(pin, encoding="ascii")

    server = InstantShareHTTPServer(
        host="127.0.0.1", port=0, trust_session_registry=registry,
        pin_display_callback=show_pin,
    )
    with (
        patch("instant_sharing.https_bootstrap.get_device_certificate_pem",
              return_value=identity.certificate_pem),
        patch("instant_sharing.https_bootstrap.store_peer_certificate",
              side_effect=lambda device_id, pem: trusted_peers.update({device_id: pem})),
    ):
        try:
            server.start()
            deadline = time.monotonic() + 10
            while True:
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{server.port}/api/instant-share/v1/ping", timeout=1
                    ) as response:
                        if response.status == 200:
                            break
                except (urllib.error.URLError, TimeoutError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            print(f"READY {server.port}", flush=True)
            sys.stdin.readline()
        finally:
            server.stop()


if __name__ == "__main__":
    run(Path(sys.argv[1]))
