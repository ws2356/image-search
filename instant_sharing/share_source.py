"""Stage desktop-selected content separately from published outgoing shares.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from PIL import Image

from pc_common.clipboard_reader import ClipboardContent, read_clipboard
from pc_common.telemetry.telemetry_client import add_span


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


@dataclass
class PreparedShare:
    """Own a confirmed clipboard snapshot and its optional temporary image."""

    payload: dict
    summary: dict
    temporary: TemporaryDirectory | None = None

    def close(self) -> None:
        """Release only files created for this clipboard snapshot."""
        if self.temporary is not None:
            self.temporary.cleanup()


class ShareSourceService:
    """Keep pending data private and retain clipboard files through share completion."""

    def __init__(self, clipboard_reader: Callable[[], ClipboardContent] = read_clipboard):
        self._read_clipboard = clipboard_reader
        self._lock = threading.RLock()
        self._pending: PreparedShare | None = None
        self._active: dict[str, PreparedShare] = {}

    def snapshot(self) -> dict | None:
        """Return display metadata without exposing native source paths."""
        with self._lock:
            if self._pending is None:
                return None
            return {**self._pending.summary, "filenames": list(self._pending.summary["filenames"])}

    def prepare_files(self, paths: list[str]) -> None:
        """Validate native picker results without publishing a QR code."""
        files = [Path(path) for path in paths]
        if not files or any(not path.is_file() for path in files):
            raise ValueError("Choose existing files to share.")
        self._replace(PreparedShare(
            payload={"type": "file", "files": [{"file_path": str(path), "filename": path.name} for path in files]},
            summary={"label": "Files", "content_type": "application/x-file-list",
                     "file_count": len(files), "filenames": [path.name for path in files], "text_preview": ""},
        ))

    def prepare_clipboard(self) -> None:
        """Freeze supported clipboard content so confirmation shares the previewed data."""
        with add_span("instant_share.home.read_clipboard"):
            content = self._read_clipboard()
            if content.file_paths:
                self.prepare_files(list(content.file_paths))
            elif content.image_bytes:
                temporary = TemporaryDirectory(prefix="snapget-clipboard-")
                try:
                    path = Path(temporary.name) / "Clipboard image.png"
                    with Image.open(io.BytesIO(content.image_bytes)) as image:
                        image.save(path, format="PNG")
                    prepared = PreparedShare(
                        payload={"type": "file", "files": [{"file_path": str(path), "filename": path.name}]},
                        summary={"label": "Clipboard image", "content_type": "image/png",
                                 "file_count": 1, "filenames": [path.name], "text_preview": ""},
                        temporary=temporary,
                    )
                except Exception:
                    temporary.cleanup()
                    raise
                self._replace(prepared)
            elif content.text and content.content_type in ("text/plain", "text/html"):
                parser = _PlainText()
                if content.content_type == "text/html":
                    parser.feed(content.text)
                self._replace(PreparedShare(
                    payload={"type": "html" if content.content_type == "text/html" else "text", "content": content.text},
                    summary={"label": "Rich text" if content.content_type == "text/html" else "Text",
                             "content_type": content.content_type, "file_count": 1, "filenames": [],
                             "text_preview": (" ".join(parser.parts) if parser.parts else content.text)[:1000]},
                ))
            else:
                raise ValueError("The clipboard has no supported content.")

    def confirm(self, trigger: Callable[[dict], dict]) -> dict:
        """Publish the exact staged data through the existing QR sharing pipeline."""
        with self._lock:
            prepared = self._pending
            if prepared is None:
                raise ValueError("Choose content before sharing.")
            with add_span("instant_share.home.confirm_share"):
                result = trigger(prepared.payload)
            if result.get("status") != "stashed":
                raise ValueError(str(result.get("error", "Could not create the share.")))
            self._active[result["stash_id"]] = prepared
            self._pending = None
            return result

    def discard(self) -> None:
        """Drop an unconfirmed selection."""
        with self._lock:
            pending, self._pending = self._pending, None
        if pending is not None:
            pending.close()

    def release(self, stash_id: str) -> None:
        """Dispose a clipboard snapshot once its QR view has finished."""
        with self._lock:
            prepared = self._active.pop(stash_id, None)
        if prepared is not None:
            prepared.close()

    def close(self) -> None:
        """Release all staged and published snapshots during receiver shutdown."""
        self.discard()
        with self._lock:
            active, self._active = self._active, {}
        for prepared in active.values():
            prepared.close()

    def _replace(self, prepared: PreparedShare) -> None:
        self.discard()
        with self._lock:
            self._pending = prepared
