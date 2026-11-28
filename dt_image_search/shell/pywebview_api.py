# The JS API the web UI reaches through window.pywebview.api.
# Narrow surface on purpose: native folder picking, opening directories, and
# revealing files in the file manager. Trust boundary for file
# access lives in the index server; the shell just relays OS dialogs.
import os
import subprocess
import sys
from typing import TYPE_CHECKING, Callable

from pc_common.model.dts_fs import get_app_data_path

if TYPE_CHECKING:
    from webview import Window


class ShellApi:
    def __init__(self, window_provider: Callable[[], "Window"]):
        self._window_provider = window_provider

    def pick_folder(self) -> str | None:
        """Open the native directory chooser; None when cancelled."""
        import webview

        result = self._window_provider().create_file_dialog(webview.FOLDER_DIALOG)
        if result:
            return result[0]
        return None

    def reveal(self, file_path: str) -> None:
        """Reveal a file in the platform's file manager."""
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", file_path], check=False)
        elif sys.platform == "win32":
            subprocess.run(["explorer", f"/select,{file_path}"], check=False)
        else:
            subprocess.run(["xdg-open", os.path.dirname(file_path) or file_path], check=False)

    def open_folder(self, folder_path: str) -> None:
        """Open the directory itself in the system file manager."""
        if sys.platform == "darwin":
            subprocess.run(["open", folder_path], check=False)
        elif sys.platform == "win32":
            subprocess.run(["explorer", folder_path], check=False)
        else:
            subprocess.run(["xdg-open", folder_path], check=False)

    def open_logs_folder(self) -> None:
        """Open this app's log directory in the system file manager."""
        log_directory = get_app_data_path() / "logs"
        log_directory.mkdir(parents=True, exist_ok=True)
        self.open_folder(str(log_directory))
