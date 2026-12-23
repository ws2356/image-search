"""Read supported outgoing clipboard media without a browser permission prompt.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from PIL import Image, ImageGrab


@dataclass(frozen=True)
class ClipboardContent:
    """Keep native clipboard data inside Python until the user confirms a share."""

    content_type: str
    text: str = ""
    image_bytes: bytes = b""
    file_paths: tuple[str, ...] = ()


def read_clipboard() -> ClipboardContent:
    """Read files, rich text, images, or plain text, in that priority order."""
    if sys.platform == "darwin":
        return _read_macos()
    if sys.platform == "win32":
        return _read_windows()
    return _read_linux()


def _empty_clipboard() -> ValueError:
    return ValueError("The clipboard has no supported content. Copy text, an image, or files and try again.")


def _read_macos() -> ClipboardContent:
    from AppKit import (
        NSAttributedString, NSDocumentTypeDocumentAttribute, NSHTMLTextDocumentType,
        NSPasteboard, NSPasteboardTypeHTML, NSPasteboardTypeRTF, NSPasteboardTypeString,
        NSPasteboardTypeTIFF, NSPasteboardTypePNG, NSPasteboardURLReadingFileURLsOnlyKey,
    )
    from Foundation import NSURL

    board = NSPasteboard.generalPasteboard()
    urls = board.readObjectsForClasses_options_(
        [NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True},
    )
    if urls:
        return ClipboardContent("application/x-file-list", file_paths=tuple(str(url.path()) for url in urls))
    html = board.stringForType_(NSPasteboardTypeHTML)
    if html:
        return ClipboardContent("text/html", text=str(html))
    rtf = board.dataForType_(NSPasteboardTypeRTF)
    if rtf:
        attributed, _ = NSAttributedString.alloc().initWithRTF_documentAttributes_(rtf, None)
        if attributed is not None:
            data, error = attributed.dataFromRange_documentAttributes_error_(
                (0, attributed.length()), {NSDocumentTypeDocumentAttribute: NSHTMLTextDocumentType}, None,
            )
            if data is not None and error is None:
                return ClipboardContent("text/html", text=bytes(data).decode("utf-8"))
    for image_type in (NSPasteboardTypePNG, NSPasteboardTypeTIFF):
        data = board.dataForType_(image_type)
        if data:
            return ClipboardContent("image/png", image_bytes=_png(bytes(data)))
    text = board.stringForType_(NSPasteboardTypeString)
    if text:
        return ClipboardContent("text/plain", text=str(text))
    raise _empty_clipboard()


def _png(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as image:
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def _read_windows() -> ClipboardContent:
    import ctypes
    import re
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.OpenClipboard(None):
        raise RuntimeError("The clipboard is busy. Try again.")
    try:
        html_format = user32.RegisterClipboardFormatW("HTML Format")
        for format_id in (html_format, 13):
            handle = user32.GetClipboardData(format_id)
            if not handle:
                continue
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                data = ctypes.string_at(pointer, kernel32.GlobalSize(handle))
            finally:
                kernel32.GlobalUnlock(handle)
            if format_id == html_format:
                start = re.search(rb"StartFragment:(\d+)", data)
                end = re.search(rb"EndFragment:(\d+)", data)
                if start and end:
                    return ClipboardContent("text/html", text=data[int(start[1]):int(end[1])].decode("utf-8"))
            else:
                text = data.decode("utf-16-le").rstrip("\0")
                if text:
                    plain_text = text
                    break
        else:
            plain_text = ""
    finally:
        user32.CloseClipboard()
    # Pillow owns native bitmap and file-list conversion, after releasing our handle.
    value = ImageGrab.grabclipboard()
    if isinstance(value, list) and value:
        return ClipboardContent("application/x-file-list", file_paths=tuple(value))
    if isinstance(value, Image.Image):
        with value:
            output = io.BytesIO()
            value.save(output, format="PNG")
            return ClipboardContent("image/png", image_bytes=output.getvalue())
    if plain_text:
        return ClipboardContent("text/plain", text=plain_text)
    raise _empty_clipboard()


def _read_linux() -> ClipboardContent:
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-paste"):
        def read(target: str) -> bytes:
            return subprocess.run(["wl-paste", "--no-newline", "--type", target],
                                  capture_output=True, check=True, timeout=10).stdout
        targets = subprocess.run(["wl-paste", "--list-types"], capture_output=True, check=True, timeout=10).stdout
    elif shutil.which("xclip"):
        def read(target: str) -> bytes:
            return subprocess.run(["xclip", "-selection", "clipboard", "-out", "-target", target],
                                  capture_output=True, check=True, timeout=10).stdout
        targets = read("TARGETS")
    else:
        raise RuntimeError("Clipboard access requires wl-paste (Wayland) or xclip (X11).")
    available = targets.decode("utf-8").splitlines()
    for target in ("text/uri-list", "text/html", "image/png", "image/tiff", "text/plain;charset=utf-8", "UTF8_STRING", "text/plain"):
        if target not in available:
            continue
        data = read(target)
        if not data:
            continue
        if target == "text/uri-list":
            urls = [urlparse(line) for line in data.decode("utf-8").splitlines() if not line.startswith("#")]
            paths = tuple(unquote(url.path) for url in urls if url.scheme == "file" and url.netloc in ("", "localhost"))
            if paths:
                return ClipboardContent("application/x-file-list", file_paths=paths)
        elif target.startswith("image/"):
            return ClipboardContent("image/png", image_bytes=_png(data))
        else:
            return ClipboardContent("text/html" if target == "text/html" else "text/plain", text=data.decode("utf-8"))
    raise _empty_clipboard()
