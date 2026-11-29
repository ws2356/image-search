from __future__ import annotations

import sys
import threading

_ref_count = 0
_lock = threading.Lock()


def acquire_activation_policy() -> None:
    global _ref_count
    with _lock:
        _ref_count += 1
        if _ref_count == 1:
            _set_regular()


def release_activation_policy() -> None:
    global _ref_count
    with _lock:
        _ref_count -= 1
        if _ref_count <= 0:
            _ref_count = 0
            _set_accessory()


def _set_regular() -> None:
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyRegular
        from PyObjCTools.AppHelper import callAfter

        callAfter(NSApplication.sharedApplication().setActivationPolicy_, NSApplicationActivationPolicyRegular)
    except ImportError:
        pass


def _set_accessory() -> None:
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
        from PyObjCTools.AppHelper import callAfter

        callAfter(NSApplication.sharedApplication().setActivationPolicy_, NSApplicationActivationPolicyAccessory)
    except ImportError:
        pass


def hide_dock_icon() -> None:
    """Keep the background receiver out of the Dock until a share is visible."""
    _set_accessory()
