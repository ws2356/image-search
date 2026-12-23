"""Bind outgoing stash callbacks to their WebUI windows with symmetric cleanup.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import socket
import threading
from typing import Callable

from instant_sharing.qr_trigger_handler import QRTriggerHandler, StashEntry
from instant_sharing.qr_trigger_mini_window import QRTriggerMiniWindow


class QRTriggerMiniWindowFactory:
    def __init__(
        self, handler: QRTriggerHandler, *, pc_name: str = "", pc_port: int,
        pc_tls_port: int, device_id: str = "",
        present: Callable[[str, QRTriggerMiniWindow], None] | None = None,
        on_dismissed: Callable[[str], None] | None = None,
    ):
        self._handler = handler
        self._pc_name = pc_name or socket.gethostname()
        self._pc_port = pc_port
        self._pc_tls_port = pc_tls_port
        self._device_id = device_id
        self._present = present
        self._on_dismissed = on_dismissed
        self._lock = threading.RLock()
        self._windows: dict[str, QRTriggerMiniWindow] = {}
        self._previous: tuple | None = None

    def start(self) -> None:
        """Save and chain all previous callbacks; starting twice is harmless."""
        with self._lock:
            if self._previous is not None:
                return
            self._previous = (self._handler._on_stash_created, self._handler._on_stash_claimed, self._handler._on_stash_expired)
            self._handler._on_stash_created = self._on_stash_created
            self._handler._on_stash_claimed = self._on_stash_claimed
            self._handler._on_stash_expired = self._on_stash_expired

    def stop(self) -> None:
        """Restore callbacks and dispose active and terminal windows."""
        with self._lock:
            if self._previous is None:
                return
            self._handler._on_stash_created, self._handler._on_stash_claimed, self._handler._on_stash_expired = self._previous
            self._previous = None
            windows = list(self._windows.values())
            self._windows.clear()
        for window in windows:
            window.close()

    def _on_stash_created(self, stash: StashEntry) -> None:
        with self._lock:
            if self._previous is None:
                return
            previous = self._previous[0]
            window = QRTriggerMiniWindow(
                stash, session_id=self._handler.get_session_id_for_stash(stash.stash_id) or "",
                pc_name=self._pc_name, pc_port=self._pc_port, pc_tls_port=self._pc_tls_port,
                device_id=self._device_id, on_cancel=self._handler.cancel_stash,
                on_closed=lambda: self._on_window_closed(stash.stash_id),
                file_count=len(stash.files), filenames=[file.filename for file in stash.files if file.filename],
            )
            self._windows[stash.stash_id] = window
        if self._present is None:
            window.show()
        else:
            self._present(stash.stash_id, window)
        if previous is not None:
            previous(stash)

    def _on_stash_claimed(self, stash_id: str, peer_device_name: str = "") -> None:
        with self._lock:
            window = self._windows.get(stash_id)
            previous = self._previous[1] if self._previous else None
            if window is not None:
                window.on_claimed(peer_device_name)
        if previous is not None:
            previous(stash_id, peer_device_name)

    def _on_stash_expired(self, stash_id: str) -> None:
        with self._lock:
            window = self._windows.get(stash_id)
            previous = self._previous[2] if self._previous else None
            if window is not None:
                window.on_expired()
        if previous is not None:
            previous(stash_id)

    def _on_window_closed(self, stash_id: str) -> None:
        with self._lock:
            self._windows.pop(stash_id, None)
        if self._on_dismissed is not None:
            self._on_dismissed(stash_id)
