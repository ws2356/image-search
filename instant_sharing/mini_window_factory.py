"""Keep receive windows scoped to sessions and subscribe to lifecycle events.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Callable

from dt_image_search.tools.dts_event_bus import default_bus
from instant_sharing.mini_window import InstantShareMiniWindow
from instant_sharing.orchestrator import INSTANT_SHARE_LIFECYCLE_EVENT
from instant_sharing.session import DEFAULT_MAX_SESSIONS


class InstantShareMiniWindowFactory:
    def __init__(self, *, abort_session: Callable[[str], None] | None = None):
        self._lock = threading.RLock()
        self._windows: dict[str, InstantShareMiniWindow] = {}
        self._dismissed: deque[str] = deque(maxlen=DEFAULT_MAX_SESSIONS)
        self._subscription = None
        self._abort_session = abort_session

    def start(self) -> None:
        """Start observing receive lifecycle events once."""
        with self._lock:
            if self._subscription is None:
                self._subscription = default_bus.subscribe(INSTANT_SHARE_LIFECYCLE_EVENT, self._on_lifecycle_event)

    def stop(self) -> None:
        """Unsubscribe before disposing all remaining windows."""
        with self._lock:
            if self._subscription is not None:
                self._subscription.dispose()
                self._subscription = None
            windows = list(self._windows.values())
            self._windows.clear()
            self._dismissed.clear()
        for window in windows:
            window.close()

    def _window_for(self, session_id: str) -> InstantShareMiniWindow | None:
        if self._subscription is None or not session_id or session_id in self._dismissed:
            return None
        if session_id not in self._windows:
            self._windows[session_id] = InstantShareMiniWindow(
                on_cancel=lambda: self._abort_session(session_id) if self._abort_session else None,
                on_closed=lambda: self._on_window_closed(session_id),
            )
        return self._windows[session_id]

    def _on_lifecycle_event(self, *, session_id: object, state: object, **event: object) -> None:
        with self._lock:
            window = self._window_for(str(session_id or ""))
            if window is None:
                return
            fields = {key: str(event.get(key) or "") for key in (
                "payload_class", "error_message", "text_content", "file_path", "device_name",
            )}
            window.apply_session_event(
                state=str(state), **fields,
                image_count=int(event.get("image_count") or 0),
                received_count=int(event.get("received_count") or 0),
            )
        window.show()

    def show_pin(self, pin_code: str, session_id: str = "") -> None:
        """Resolve a PIN to its session, including PIN-first event ordering."""
        with self._lock:
            if session_id:
                window = self._window_for(session_id)
                windows = [window] if window else []
            else:
                windows = list(self._windows.values())
            for window in windows:
                window.show_pin(pin_code)
        for window in windows:
            window.show()

    def _on_window_closed(self, session_id: str) -> None:
        with self._lock:
            self._windows.pop(session_id, None)
            # A later progress event must not reopen a window the user dismissed.
            if self._subscription is not None:
                self._dismissed.append(session_id)
