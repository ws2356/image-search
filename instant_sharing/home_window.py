"""Keep desktop source selection and outgoing QR navigation in one SnapGet window.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
from __future__ import annotations

import socket
import sys
import threading
from typing import TYPE_CHECKING

from instant_sharing.share_source import ShareSourceService
from instant_sharing.webview_window import WebviewWindow, WindowApi
from pc_common.telemetry.telemetry_client import add_span

if TYPE_CHECKING:
    from instant_sharing.qr_trigger_handler import QRTriggerHandler
    from instant_sharing.qr_trigger_mini_window import QRTriggerMiniWindow


class HomeWindowApi(WindowApi):
    """Expose source actions without accepting file paths or clipboard data from JS."""

    def choose_clipboard(self) -> None:
        """Stage a native clipboard snapshot for confirmation."""
        self._owner.choose_clipboard()

    def choose_files(self) -> None:
        """Stage files returned by the operating system picker."""
        self._owner.choose_files()

    def confirm_share(self) -> None:
        """Create a QR share from the pending native selection."""
        self._owner.confirm_share()

    def discard_selection(self) -> None:
        """Clear the pending selection without publishing it."""
        self._owner.discard_selection()


class SnapGetHomeWindow(WebviewWindow):
    """Own homepage state while reusing the existing outgoing QR lifecycle."""

    def __init__(self, sources: ShareSourceService | None = None):
        super().__init__("SnapGet", width=440, height=660)
        self._sources = sources if sources is not None else ShareSourceService()
        self._actions = threading.RLock()
        self._handler: QRTriggerHandler | None = None
        self._share: QRTriggerMiniWindow | None = None
        self._stash_id: str | None = None
        self._stopping = False

    def attach_handler(self, handler: QRTriggerHandler) -> None:
        """Enable content selection after the receiver is ready."""
        with self._lock:
            self._handler = handler

    def create_api(self) -> HomeWindowApi:
        return HomeWindowApi(self)

    def snapshot(self) -> dict:
        """Return homepage metadata or the active QR view model."""
        with self._lock:
            share = self._share
            ready = self._handler is not None
        if share is not None:
            return share.snapshot()
        return {
            "kind": "home", "ready": ready, "pc_name": socket.gethostname(),
            "selection": self._sources.snapshot(),
        }

    def show(self) -> None:
        """Restore a visible homepage or recreate it after the user closed it."""
        with self._actions:
            with self._lock:
                if self._stopping:
                    return
                window = self._window if not self._closed else None
                if self._closed:
                    self._closed = False
                    self._window = None
            if window is not None:
                if sys.platform == "darwin" and threading.current_thread() is not threading.main_thread():
                    from PyObjCTools.AppHelper import callAfter

                    callAfter(window.restore)
                else:
                    window.restore()
                window.show()
            else:
                super().show()

    def show_share(self, stash_id: str, share: QRTriggerMiniWindow) -> None:
        """Replace the outgoing view without opening a second native window."""
        with self._actions:
            with self._lock:
                previous = self._share
                self._stash_id, self._share = stash_id, share
            if previous is not None:
                previous.cancel()
            self.show()

    def open_home(self) -> None:
        """Make an explicit app launch return home, including from an active QR."""
        with self._actions:
            self.go_home()
            self.show()

    def share_closed(self, stash_id: str) -> None:
        """Release resources even when an older share finishes after navigation."""
        with self._lock:
            if self._stash_id == stash_id:
                self._stash_id, self._share = None, None
        self._sources.release(stash_id)

    def go_home(self) -> None:
        """Invalidate an unclaimed QR before returning to the homepage."""
        with self._actions, add_span("instant_share.home.return"):
            with self._lock:
                share = self._share
                self._stash_id, self._share = None, None
            if share is not None:
                share.cancel()
            self._sources.discard()

    def cancel(self) -> None:
        self.go_home()

    def close(self) -> None:
        """Use result-screen dismissal to return home; allow closing the homepage."""
        with self._lock:
            has_share = self._share is not None
        if has_share:
            self.go_home()
        else:
            super().close()

    def choose_clipboard(self) -> None:
        with self._actions:
            self._require_home()
            self._sources.prepare_clipboard()

    def choose_files(self) -> None:
        with self._actions:
            self._require_home()
            with add_span("instant_share.home.choose_files"):
                paths = self._window.create_file_dialog(allow_multiple=True)
            if paths:
                self._sources.prepare_files(list(paths))

    def confirm_share(self) -> None:
        with self._actions:
            self._require_home()
            self._sources.confirm(self._handler.handle_trigger)

    def discard_selection(self) -> None:
        with self._actions:
            self._require_home()
            self._sources.discard()

    def shutdown(self) -> None:
        """Dispose the homepage and snapshots after the receiver has stopped."""
        with self._lock:
            self._stopping = True
        self.go_home()
        super().close()
        self._sources.close()

    def _did_close(self) -> None:
        self.go_home()
        super()._did_close()

    def _native_closed(self, window) -> None:
        with self._actions:
            super()._native_closed(window)

    def _require_home(self) -> None:
        with self._lock:
            if self._stopping or self._handler is None:
                raise RuntimeError("SnapGet is still starting. Try again in a moment.")
            if self._share is not None:
                raise RuntimeError("Return to Home before choosing another share.")
