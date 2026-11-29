"""Present outgoing shares without giving the WebUI access to their source paths.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import base64
import io
import os
import socket
from typing import Callable
from urllib.parse import urlencode

import qrcode

from instant_sharing.lan_discovery import get_lan_ip_addresses
from instant_sharing.qr_trigger_handler import StashEntry
from instant_sharing.webview_window import WebviewWindow


def build_qr_url(*, ips: list[str], port: int, tls_port: int, session_id: str, opt_code: str) -> str:
    """Retain the mobile clients' existing QR wire contract."""
    base_url = os.environ.get("INSTANT_SHARE_QR_BASE_URL") or "https://dl.boldman.net"
    query = urlencode({"ips": ",".join(ips), "p": port, "sp": tls_port, "sid": session_id, "opt": opt_code}, safe=",")
    return f"{base_url.rstrip('/')}/share?{query}"


def render_qr_data_url(payload: str) -> str:
    """Encode a QR PNG for an image element without raw HTML injection."""
    output = io.BytesIO()
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(payload)
    qr.make(fit=True)
    qr.make_image(fill_color="#0f172a", back_color="white").save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


class QRTriggerMiniWindow(WebviewWindow):
    def __init__(
        self, stash: StashEntry, *, session_id: str = "", pc_name: str = "", pc_port: int,
        pc_tls_port: int, device_id: str = "", lan_ips: list[str] | None = None,
        on_cancel: Callable[[str], None] | None = None, on_closed: Callable[[], None] | None = None,
        file_count: int = 0, filenames: list[str] | None = None,
    ):
        super().__init__("SnapGet - Scan to Receive", height=620, on_closed=on_closed)
        self._stash = stash
        self._on_cancel = on_cancel
        ips = get_lan_ip_addresses() if lan_ips is None else lan_ips
        self._view = {
            "kind": "send", "phase": "waiting", "pc_name": pc_name or socket.gethostname(),
            "file_count": file_count, "filenames": list(filenames or []), "peer_device_name": "",
            "content_type": stash.content_type,
            "address": f"{ips[0]}:{pc_port}" if ips else "",
            "qr_image": render_qr_data_url(build_qr_url(
                ips=ips, port=pc_port, tls_port=pc_tls_port, session_id=session_id, opt_code=stash.opt_code,
            )),
        }

    def snapshot(self) -> dict:
        """Expose display metadata only; source files stay in Python."""
        with self._lock:
            return {**self._view, "filenames": list(self._view["filenames"])}

    def on_claimed(self, peer_device_name: str = "") -> None:
        """Replace the usable QR with a delivery result and close after four seconds."""
        with self._lock:
            self._view.update(phase="claimed", qr_image="", peer_device_name=peer_device_name)
        self._schedule_auto_close(4)

    def on_expired(self) -> None:
        """Remove an expired QR so the user cannot scan stale credentials."""
        with self._lock:
            self._view.update(phase="expired", qr_image="")
        self._schedule_auto_close(10)

    def cancel(self) -> None:
        """Invalidate an unclaimed stash before dismissing its view."""
        with self._lock:
            waiting = self._view["phase"] == "waiting"
        if waiting and self._on_cancel is not None:
            self._on_cancel(self._stash.stash_id)
        self.close()
