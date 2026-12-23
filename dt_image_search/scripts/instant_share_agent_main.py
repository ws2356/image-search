"""Start SnapGet as a background receiver with pywebview and the shared Vue UI.

Author: Codex (GPT-5)
Updated: 2026-11-30
"""
from __future__ import annotations

import argparse
import faulthandler
import os
import signal
import sys
import threading
import time
import traceback
from pathlib import Path

from dt_image_search.tools.process_env import setup_process_env

setup_process_env()

from instant_sharing.activation_policy import hide_dock_icon
from instant_sharing.home_activation import HomeActivation, request_home
from instant_sharing.home_window import SnapGetHomeWindow
from pc_common.build_flavor import clear_desktop_app_cache
from instant_sharing.webview_window import WebviewWindow, WindowApi, frontend_url, native_gui
from dt_image_search.shell.single_instance import acquire_instance_lock, release_instance_lock
from pc_common.model.dts_fs import get_app_data_path
from instant_sharing import InstantShareRuntime
from instant_sharing.mdns import INSTANT_SHARE_MDNS_SERVICE_TYPE
from instant_sharing.mini_window_factory import InstantShareMiniWindowFactory
from instant_sharing.qr_trigger_mini_window_factory import QRTriggerMiniWindowFactory
from pc_common.telemetry.desktop_telemetry import init_desktop_telemetry
from pc_common.telemetry.telemetry_client import (
    flush_telemetry,
    flush_telemetry_for_fatal,
    log,
)

_WHERE = "instant_share.agent_main"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Start SnapGet's background receiver and native WebUI windows."
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Start the receiver silently, without opening the homepage.",
    )
    parser.add_argument(
        "--downloads-dir",
        type=Path,
        default=None,
        help="Directory where image payloads will be saved. Defaults to ~/Downloads.",
    )
    parser.add_argument(
        "--image-delivery-mode",
        choices=["file", "clipboard"],
        default="file",
        help="How image payloads are delivered. Defaults to 'file'.",
    )
    parser.add_argument(
        "--force-enable",
        action="store_true",
        help="Compatibility flag; the standalone SnapGet receiver is always enabled.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Compatibility flag; logging uses the desktop telemetry configuration.",
    )
    return parser.parse_args()


def _install_crash_hooks() -> None:
    """Report uncaught exceptions (main + threads) through telemetry.

    The launch agent is restarted silently by launchd, so without these hooks
    a crashing agent would be invisible on the telemetry side.
    """

    def _handle_python_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        log(
            "error",
            error_type="agent.uncaught_exception",
            message=error_msg,
            where=_WHERE,
        )
        flush_telemetry_for_fatal()
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    def _handle_threading_exception(args):
        exc_type, exc_value, exc_traceback, thread = args
        error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        thread_name = thread.name if thread else "Unknown"
        log(
            "error",
            error_type="agent.thread_exception",
            message=error_msg,
            where=f"{_WHERE}.{thread_name}",
        )
        flush_telemetry_for_fatal()

    sys.excepthook = _handle_python_exception
    if hasattr(threading, "excepthook"):
        threading.excepthook = _handle_threading_exception


def _log_agent_startup(args: argparse.Namespace) -> None:
    log(
        "info",
        message="instant-share agent starting",
        where=f"{_WHERE}.main",
        attributes={
            "instant_share.pid": os.getpid(),
            "instant_share.ppid": os.getppid(),
            "instant_share.argv": sys.argv[1:],
            "instant_share.image_delivery_mode": args.image_delivery_mode,
            "instant_share.downloads_dir": str(args.downloads_dir) if args.downloads_dir else "",
            "instant_share.mdns_service_type": INSTANT_SHARE_MDNS_SERVICE_TYPE,
        },
    )


class _AgentHeartbeat:
    """Rate-limited heartbeat distinguishing 'agent alive' from 'sock missing'.

    The BLE daemon invokes the callback on a fast poll loop; emission is
    capped at one telemetry record per interval.
    """

    _INTERVAL_SECONDS = 300.0

    def __init__(self) -> None:
        self._runtime: InstantShareRuntime | None = None
        self._started_at = time.monotonic()
        self._last_emit = 0.0

    def attach(self, runtime: InstantShareRuntime) -> None:
        self._runtime = runtime

    def __call__(self) -> None:
        now = time.monotonic()
        if now - self._last_emit < self._INTERVAL_SECONDS:
            return
        self._last_emit = now
        unix_server = self._runtime.unix_socket_server if self._runtime is not None else None
        socket_path = unix_server.socket_path if unix_server is not None else None
        log(
            "info",
            message="instant-share agent heartbeat",
            where=f"{_WHERE}.heartbeat",
            attributes={
                "instant_share.uptime_seconds": round(now - self._started_at, 1),
                "instant_share.unix_socket_running": (
                    unix_server.is_running if unix_server is not None else False
                ),
                "instant_share.socket_exists": (
                    bool(socket_path is not None and socket_path.exists())
                ),
                "instant_share.socket_path": str(socket_path) if socket_path is not None else "",
            },
        )


def main() -> int:
    """Run the native GUI loop on the main thread and receivers on a worker."""
    import webview

    args = _parse_args()
    if not getattr(sys, "frozen", False):
        os.environ.setdefault("DTIS_DESKTOP_APP", "snap_get")
        clear_desktop_app_cache()
    url = frontend_url()
    init_desktop_telemetry(service_name="snapget_pc")
    _install_crash_hooks()
    _log_agent_startup(args)
    lock_handle = acquire_instance_lock(str(get_app_data_path() / "snapget_instance.lock"))
    if lock_handle is None:
        log("info", message="SnapGet is already running", where=_WHERE)
        if not args.background:
            request_home(get_app_data_path())
        return 0

    stopped = threading.Event()
    exit_code = 0
    host_view = WebviewWindow("SnapGet")
    home = SnapGetHomeWindow()
    activation = HomeActivation(get_app_data_path(), home.open_home)
    worker: threading.Thread | None = None

    def run_receiver() -> None:
        nonlocal exit_code
        runtime = None
        qr_factory = None
        receive_factory = InstantShareMiniWindowFactory(
            abort_session=lambda sid: runtime.abort_session(sid),
        )
        try:
            receive_factory.start()
            heartbeat = _AgentHeartbeat()
            runtime = InstantShareRuntime(
                is_enabled=lambda: True,
                image_delivery_mode=args.image_delivery_mode,
                downloads_dir=args.downloads_dir,
                auto_receive=True,
                pin_display_callback=receive_factory.show_pin,
                heartbeat=heartbeat,
            )
            heartbeat.attach(runtime)
            if not runtime.start():
                raise RuntimeError("Failed to start SnapGet receiver")
            qr_factory = QRTriggerMiniWindowFactory(
                runtime.qr_trigger_handler, device_id=runtime.device_id,
                pc_port=runtime.http_server.port, pc_tls_port=runtime.tls_server.port,
                present=home.show_share, on_dismissed=home.share_closed,
            )
            qr_factory.start()
            home.attach_handler(runtime.qr_trigger_handler)
            log("info", message="SnapGet receiver ready", where=_WHERE, attributes={
                "instant_share.http_port": runtime.http_server.port,
                "instant_share.tls_port": runtime.tls_server.port,
            })
            stopped.wait()
        except Exception as exc:
            exit_code = 1
            log("error", error_type="agent.start_failed", message=str(exc), where=_WHERE)
            flush_telemetry_for_fatal()
            host.destroy()
        finally:
            if qr_factory is not None:
                qr_factory.stop()
            receive_factory.stop()
            if runtime is not None:
                runtime.stop()
            home.shutdown()

    def launch_receiver() -> None:
        nonlocal worker
        hide_dock_icon()
        activation.start()
        worker = threading.Thread(target=run_receiver, name="snapget_receiver", daemon=True)
        worker.start()
        if not args.background:
            home.show()

    def handle_signal(signum: int, frame: object) -> None:
        stopped.set()
        threading.Thread(target=host.destroy, name="snapget_quit", daemon=True).start()

    def stop_receiver() -> None:
        stopped.set()
        if worker is not None:
            worker.join(timeout=20)

    old_handlers = {}
    try:
        # The hidden host keeps receiving after the last share window closes.
        host = webview.create_window("SnapGet", url=url, hidden=True, js_api=WindowApi(host_view))
        host_view._window = host
        host.events.closed += stopped.set
        # Cocoa's native Quit may terminate before webview.start() returns.
        host.events.closing += stop_receiver
        for signum in (signal.SIGINT, signal.SIGTERM):
            old_handlers[signum] = signal.signal(signum, handle_signal)
        webview.start(launch_receiver, gui=native_gui())
    finally:
        stop_receiver()
        activation.stop()
        home.shutdown()
        for signum, handler in old_handlers.items():
            signal.signal(signum, handler)
        release_instance_lock(lock_handle)
        flush_telemetry()
    return exit_code


if __name__ == "__main__":
    try:
        faulthandler.register(signal.SIGUSR1, all_threads=True)
    except Exception:
        pass

    sys.exit(main())
