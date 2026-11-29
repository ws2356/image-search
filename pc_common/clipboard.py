"""Keep desktop clipboard delivery independent of a GUI toolkit.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys

from PIL import Image


class NativeClipboardWriter:
    """Write text and decoded images using the operating system clipboard."""

    def write_text(self, text: str) -> None:
        """Copy UTF-8 text without launching a shell."""
        if sys.platform == "darwin":
            from AppKit import NSPasteboard, NSPasteboardTypeString

            pasteboard = NSPasteboard.generalPasteboard()
            pasteboard.clearContents()
            if not pasteboard.setString_forType_(text, NSPasteboardTypeString):
                raise RuntimeError("Could not write text to the clipboard.")
        elif sys.platform == "win32":
            _write_windows_clipboard(13, (text + "\0").encode("utf-16-le"))
        else:
            _write_linux_clipboard(text.encode("utf-8"), "text/plain;charset=utf-8")

    def write_image_bytes(self, image_bytes: bytes) -> None:
        """Decode the image before modifying the clipboard; reject invalid data."""
        with Image.open(io.BytesIO(image_bytes)) as image:
            output = io.BytesIO()
            if sys.platform == "win32":
                image.convert("RGB").save(output, format="BMP")
                # CF_DIB contains the bitmap info and pixels, without the BMP header.
                _write_windows_clipboard(8, output.getvalue()[14:])
                return
            image.save(output, format="PNG")
        png = output.getvalue()
        if sys.platform == "darwin":
            from AppKit import NSPasteboard, NSPasteboardTypePNG
            from Foundation import NSData

            pasteboard = NSPasteboard.generalPasteboard()
            pasteboard.clearContents()
            data = NSData.dataWithBytes_length_(png, len(png))
            if not pasteboard.setData_forType_(data, NSPasteboardTypePNG):
                raise RuntimeError("Could not write an image to the clipboard.")
        else:
            _write_linux_clipboard(png, "image/png")


def _write_linux_clipboard(data: bytes, mime_type: str) -> None:
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        command = ["wl-copy", "--type", mime_type]
    elif shutil.which("xclip"):
        command = ["xclip", "-selection", "clipboard", "-target", mime_type]
    else:
        raise RuntimeError("Clipboard access requires wl-copy (Wayland) or xclip (X11).")
    subprocess.run(command, input=data, check=True)


def _write_windows_clipboard(format_id: int, data: bytes) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    # EmptyClipboard needs an owner HWND before SetClipboardData can succeed.
    owner = user32.CreateWindowExW(
        0, "STATIC", "SnapGet clipboard", 0, 0, 0, 0, 0,
        wintypes.HWND(-3), None, None, None,  # HWND_MESSAGE: no visible UI.
    )
    if not owner:
        raise ctypes.WinError(ctypes.get_last_error())
    handle = kernel32.GlobalAlloc(0x0002, len(data))
    if not handle:
        error = ctypes.WinError(ctypes.get_last_error())
        user32.DestroyWindow(owner)
        raise error
    try:
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            ctypes.memmove(pointer, data, len(data))
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.OpenClipboard(owner):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not user32.EmptyClipboard() or not user32.SetClipboardData(format_id, handle):
                raise ctypes.WinError(ctypes.get_last_error())
            handle = None  # The OS now owns the allocation.
        finally:
            user32.CloseClipboard()
    finally:
        if handle:
            kernel32.GlobalFree(handle)
        user32.DestroyWindow(owner)
