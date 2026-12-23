"""Host SnapGet's Vue views while keeping native actions in Python.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Callable

from instant_sharing.activation_policy import acquire_activation_policy, release_activation_policy
from pc_common.build_flavor import BUILD_TYPE_DEV, get_build_type
from pc_common.clipboard import NativeClipboardWriter
from pc_common.model.dts_fs import get_app_data_path
from pc_common.native_webview import native_gui


def frontend_url() -> str:
    """Load dev builds from Vite and production builds from bundled assets."""
    if get_build_type() == BUILD_TYPE_DEV:
        try:
            dev_url = json.loads((get_app_data_path() / "webui-dev.json").read_text(encoding="utf-8"))["url"]
        except FileNotFoundError:
            dev_url = "http://127.0.0.1:8100"
    else:
        dev_url = os.environ.get("SNAPGET_WEBUI_URL") if not getattr(sys, "frozen", False) else None
    if dev_url:
        from urllib.parse import urlparse

        parsed = urlparse(dev_url)
        if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("SNAPGET_WEBUI_URL must be a loopback HTTP Vite URL.")
        return f"{dev_url.rstrip('/')}/snapget.html"
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    page = root / "webui" / "dist" / "snapget.html"
    if not page.is_file():
        raise FileNotFoundError("Build the desktop WebUI first: bash dt_image_search/scripts/build_webui.sh")
    return str(page)


class WindowApi:
    """Expose only actions on the current window's trusted Python state."""

    def __init__(self, owner: WebviewWindow) -> None:
        self._owner = owner

    def get_state(self) -> dict:
        """Return a consistent snapshot, including events received before page load."""
        return self._owner.snapshot()

    def cancel(self) -> None:
        """Cancel the current share through its controller."""
        self._owner.cancel()

    def dismiss(self) -> None:
        """Close this window."""
        self._owner.close()

    def go_home(self) -> None:
        """Return to the homepage through the window controller."""
        self._owner.go_home()

    def copy_text(self) -> None:
        """Copy the received text; the page cannot supply arbitrary native input."""
        text = self._owner.snapshot().get("text_content")
        if text:
            NativeClipboardWriter().write_text(text)

    def reveal_file(self) -> None:
        """Reveal the received file using the existing AuSearch shell action."""
        from dt_image_search.shell.pywebview_api import ShellApi

        path = self._owner.snapshot().get("file_path")
        if path:
            ShellApi(window_provider=lambda: self._owner._window).reveal(path)


class WebviewWindow:
    """Own one native window, its state lock, and its close timer."""

    def __init__(
        self, title: str, *, width: int = 400, height: int = 520,
        on_closed: Callable[[], None] | None = None,
    ):
        self._lock = threading.RLock()
        self._title = title
        self._width = width
        self._height = height
        self._on_closed = on_closed
        self._window = None
        self._creating = False
        self._closed = False
        self._auto_close_timer: threading.Timer | None = None
        self._activation_acquired = False

    def snapshot(self) -> dict:
        """Return the view model for this window."""
        return {"kind": "idle"}

    def create_api(self) -> WindowApi:
        """Construct the native capabilities available to this window."""
        return WindowApi(self)

    def go_home(self) -> None:
        """Dismiss standalone share windows that have no homepage container."""
        self.close()

    def show(self) -> None:
        """Create a native window on the webview GUI loop from a worker thread."""
        import webview

        with self._lock:
            if self._closed or self._window is not None or self._creating:
                return
            self._creating = True
            acquire_activation_policy()
            self._activation_acquired = True
        try:
            window = webview.create_window(
                self._title, url=frontend_url(), js_api=self.create_api(),
                width=self._width, height=self._height, min_size=(360, 420),
                text_select=True,
            )
            window.events.closed += lambda: self._native_closed(window)
            with self._lock:
                self._window = window
                self._creating = False
                closed = self._closed
            if closed:
                window.destroy()
            else:
                # Cocoa's initial show does not activate an already running app.
                window.show()
        except Exception:
            with self._lock:
                self._creating = False
            self._did_close()
            raise

    def cancel(self) -> None:
        """Dismiss views that do not have a cancellable share."""
        self.close()

    def close(self) -> None:
        """Close the native window and dispose its Python state exactly once."""
        with self._lock:
            if self._closed:
                return
            window = self._window
        self._did_close()
        if window is not None:
            window.destroy()

    def _did_close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._auto_close_timer is not None:
                self._auto_close_timer.cancel()
                self._auto_close_timer = None
            acquired = self._activation_acquired
            self._activation_acquired = False
        if acquired:
            release_activation_policy()
        if self._on_closed is not None:
            self._on_closed()

    def _native_closed(self, window) -> None:
        with self._lock:
            current = self._window is window
        if current:
            self._did_close()

    def _schedule_auto_close(self, delay: float | None) -> None:
        with self._lock:
            if self._auto_close_timer is not None:
                self._auto_close_timer.cancel()
                self._auto_close_timer = None
            if delay is None or self._closed:
                return
            self._auto_close_timer = threading.Timer(delay, self.close)
            self._auto_close_timer.daemon = True
            self._auto_close_timer.start()
