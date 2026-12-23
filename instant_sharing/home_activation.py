"""Bring a running background SnapGet instance back to its homepage.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable

from pc_common.telemetry.telemetry_client import log


def request_home(data_path: Path) -> None:
    """Notify the existing instance without starting a second receiver."""
    (data_path / "snapget-open-home.request").touch()


class HomeActivation:
    """Consume second-launch requests and native macOS reopen events."""

    def __init__(self, data_path: Path, show_home: Callable[[], None]):
        self._path = data_path / "snapget-open-home.request"
        self._show_home = show_home
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None
        self._native_handler = None

    def start(self) -> None:
        """Start only after the native GUI event loop is available."""
        self._thread = threading.Thread(target=self._watch, name="snapget_home_activation", daemon=True)
        self._thread.start()
        if sys.platform == "darwin":
            self._install_reopen_handler()

    def stop(self) -> None:
        self._stopped.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._path.unlink(missing_ok=True)
        if self._native_handler is not None:
            from Foundation import NSAppleEventManager
            from PyObjCTools.AppHelper import callAfter

            callAfter(
                NSAppleEventManager.sharedAppleEventManager().removeEventHandlerForEventClass_andEventID_,
                int.from_bytes(b"aevt", "big"), int.from_bytes(b"rapp", "big"),
            )

    def _watch(self) -> None:
        while not self._stopped.wait(0.2):
            try:
                self._path.unlink()
            except FileNotFoundError:
                continue
            except OSError as error:
                log("warning", message=str(error), where="snapget.home_activation")
                continue
            self._show_home()

    def _install_reopen_handler(self) -> None:
        from Foundation import NSAppleEventManager, NSObject
        from PyObjCTools.AppHelper import callAfter

        owner = self

        class SnapGetReopenHandler(NSObject):
            def handleReopen_withReplyEvent_(self, event, reply):
                if not owner._stopped.is_set():
                    threading.Thread(target=owner._show_home, name="snapget_reopen", daemon=True).start()

        def install():
            if owner._stopped.is_set():
                return
            owner._native_handler = SnapGetReopenHandler.alloc().init()
            NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
                owner._native_handler, b"handleReopen:withReplyEvent:",
                int.from_bytes(b"aevt", "big"), int.from_bytes(b"rapp", "big"),
            )

        callAfter(install)
