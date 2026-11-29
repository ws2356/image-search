"""Select native desktop web engines consistently across both products.

Author: Codex (GPT-5)
Created: 2026-11-30
"""
import sys


def native_gui() -> str:
    """Use WKWebView, WebView2, or GTK WebKit without falling back to Qt."""
    return "cocoa" if sys.platform == "darwin" else "edgechromium" if sys.platform == "win32" else "gtk"
