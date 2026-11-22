# Shell entrypoint (pywebview host, no Qt).
# Opens the window immediately with a loading page, swaps in the real URL
# once the index server announces its port, and hosts the pystray tray on
# platforms where it can run off the main thread.
import queue
import sys
import threading

from dt_image_search.shell.pywebview_api import ShellApi
from dt_image_search.shell.server_process import ServerProcess
from dt_image_search.shell.single_instance import acquire_instance_lock, release_instance_lock
from pc_common.build_flavor import BUILD_TYPE_DEV, get_build_type
from pc_common.telemetry.desktop_telemetry import init_desktop_telemetry
from pc_common.telemetry.telemetry_client import log

_LOADING_HTML = (
    "<html><body style='display:flex;align-items:center;justify-content:center;"
    "height:100vh;font-family:sans-serif;color:#606266;'>"
    "AuSearch 正在启动…</body></html>"
)

_READY_TIMEOUT_SECONDS = 60


def run_url_swap(
    port_queue,
    window,
    token: str,
    timeout: float = _READY_TIMEOUT_SECONDS,
    frontend_url: str | None = None,
) -> None:
    """Swap the loading page for the app URL; re-applied after every server
    restart announcement. None ends the loop when the shell shuts down."""
    waiting_for_startup = True
    while True:
        try:
            # A healthy server announces its port only once, so the startup
            # deadline must not expire while waiting for a later restart.
            port = port_queue.get(timeout=timeout if waiting_for_startup else None)
        except queue.Empty:
            window.load_html("AuSearch 启动失败,请重启应用。")
            return
        if port is None:
            return
        try:
            app_url = frontend_url or f"http://127.0.0.1:{port}"
            window.load_url(f"{app_url}/?auth={token}")
        except Exception:
            return  # window destroyed (quit) — stop swapping
        waiting_for_startup = False


def main() -> None:
    import argparse
    import webview

    parser = argparse.ArgumentParser(description="AuSearch web shell")
    parser.add_argument("--static-dir", default=None, help="Passed through to the index server (optional)")
    args = parser.parse_args()
    init_desktop_telemetry(service_name="imagesearch_shell")

    server_args = []
    frontend_url = None
    if get_build_type() == BUILD_TYPE_DEV:
        frontend_url = "http://localhost:5173"
        server_args += ["--port", "8000"]
    if args.static_dir:
        server_args += ["--static-dir", args.static_dir]

    lock_handle = acquire_instance_lock(str(_lock_path()))
    if lock_handle is None:
        log("error", message="shell_main: another instance is already running")
        return

    ready_ports: queue.Queue = queue.Queue()

    def on_ready(port: int) -> None:
        ready_ports.put(port)

    def on_exit() -> None:
        # Server gave up; close the window so the process exits.
        ready_ports.put(None)
        try:
            window.destroy()
        except Exception:
            pass

    server = ServerProcess(on_ready=on_ready, on_exit=on_exit, extra_args=server_args)
    try:
        window = webview.create_window(
            "AuSearch",
            html=_LOADING_HTML,
            js_api=ShellApi(window_provider=lambda: window),
            width=1280,
            height=800,
        )
        # Cocoa's native Quit may terminate the GUI before start() returns.
        # Stop the child synchronously while the window can still close.
        window.events.closing += server.stop
        server.start()

        start_options = {}
        if sys.platform == "darwin":
            from dt_image_search.shell.macos_menu import create_window_menu

            start_options["menu"] = create_window_menu(window)
        else:
            _start_tray(show_window=window.show, quit_app=window.destroy)

        webview.start(
            lambda: run_url_swap(ready_ports, window, server.token, frontend_url=frontend_url),
            **start_options,
        )
    finally:
        ready_ports.put(None)
        server.stop()
        release_instance_lock(lock_handle)


def _lock_path():
    from pc_common.model.dts_fs import get_app_data_path

    return get_app_data_path() / "shell_instance.lock"


def _start_tray(show_window, quit_app) -> None:
    import pystray
    from PIL import Image, ImageDraw

    icon_image = Image.new("RGB", (64, 64), (64, 158, 255))
    draw = ImageDraw.Draw(icon_image)
    draw.ellipse((16, 16, 48, 48), fill=(255, 255, 255))

    menu = pystray.Menu(
        pystray.MenuItem("显示窗口", lambda *_: show_window(), default=True),
        pystray.MenuItem("退出", lambda *_: quit_app()),
    )
    tray = pystray.Icon("ausearch", icon_image, "AuSearch", menu)
    threading.Thread(target=tray.run, daemon=True).start()


if __name__ == "__main__":
    main()
