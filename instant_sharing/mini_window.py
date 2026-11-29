"""Translate receive lifecycle events into SnapGet's native WebUI view model.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

from dataclasses import asdict, replace
from typing import Callable

from instant_sharing.mobile_to_pc.state import (
    MiniWindowPhase, MiniWindowState, _TERMINAL_PHASES, _payload_label, _phase_message,
)
from instant_sharing.webview_window import WebviewWindow


class InstantShareMiniWindow(WebviewWindow):
    def __init__(self, *, on_cancel: Callable[[], None] | None = None, on_closed: Callable[[], None] | None = None):
        super().__init__("SnapGet", on_closed=on_closed)
        self._state = MiniWindowState()
        self._on_cancel = on_cancel

    @staticmethod
    def build_phase(state_value: str) -> MiniWindowPhase:
        """Map protocol states onto display phases, including terminal states."""
        state = state_value.lower()
        if state == "done":
            return MiniWindowPhase.SUCCESS
        try:
            return MiniWindowPhase(state)
        except ValueError:
            return MiniWindowPhase.CONNECTING

    def apply_session_event(
        self, *, state: str, device_name: str = "", payload_class: str = "",
        error_message: str = "", text_content: str = "", file_path: str = "",
        image_count: int = 0, received_count: int = 0,
    ) -> None:
        """Retain payload details across lifecycle events and calculate batch progress."""
        with self._lock:
            if self._closed:
                return
            phase = self.build_phase(state)
            old = self._state
            if old.phase in _TERMINAL_PHASES and phase != old.phase:
                return
            count = image_count or old.image_count
            received = received_count or old.received_count
            progress = 1.0 if phase == MiniWindowPhase.SUCCESS else min(received / count, 1.0) if count > 1 else 0.0
            self._state = replace(
                old, phase=phase, device_name=device_name or old.device_name,
                payload_label=_payload_label(payload_class) if payload_class else old.payload_label,
                error_message=error_message, download_progress=progress,
                text_content=text_content or old.text_content, file_path=file_path or old.file_path,
                image_count=count, received_count=received,
            )
            if phase in _TERMINAL_PHASES:
                keep_result = phase == MiniWindowPhase.SUCCESS and (self._state.text_content or self._state.file_path)
                self._schedule_auto_close(None if keep_result else 4 if phase == MiniWindowPhase.SUCCESS else 8)

    def show_pin(self, pin_code: str) -> None:
        """Keep a PIN even if it arrives before the first lifecycle update."""
        with self._lock:
            if not self._closed and self._state.phase not in _TERMINAL_PHASES:
                self._state = replace(self._state, phase=MiniWindowPhase.DISPLAYING_PIN, pin_code=pin_code)

    def snapshot(self) -> dict:
        """Return the current receive view model for the Vue page."""
        with self._lock:
            state = asdict(self._state)
            state["phase"] = self._state.phase.value
            state["kind"] = "receive"
            state["message"] = _phase_message(
                self._state.phase, self._state.device_name, self._state.payload_label,
                self._state.pin_code, self._state.image_count, self._state.received_count,
            )
            return state

    def cancel(self) -> None:
        """Abort through the orchestrator before closing the receive view."""
        with self._lock:
            active = self._state.phase not in _TERMINAL_PHASES
        if active and self._on_cancel is not None:
            self._on_cancel()
        self.close()
