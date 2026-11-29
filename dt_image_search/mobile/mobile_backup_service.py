"""Keep desktop album backup sessions available independently of a UI page.

Author: Codex
Created: 2026-11-29
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
import os
from pathlib import Path
import sqlite3
import threading

import qrcode

from dt_image_search.bm_context import BMContext
from dt_image_search.browse.folder_service import watch_and_index
from dt_image_search.mobile.mobile_backup_state_machine import (
    MobileBackupEvent,
    MobileBackupState,
    folder_transfer_state_from_backup_state,
    resolve_next_backup_state,
)
from dt_image_search.mobile.mobile_pairing_service import (
    MobileBackupAgainDecision,
    MobileBackupAgainMismatchContext,
    MobileBackupAgainSessionContext,
    MobilePairingService,
    PairingResultState,
)
from dt_image_search.mobile.mobile_pairing_session import MobilePairingSessionDraft, MobilePlatform
from dt_image_search.mobile.mobile_pairing_store import (
    MOBILE_BACKUP_SESSION_STATUS_STOPPED,
    get_mobile_backup_folders,
    get_mobile_folder_binding_by_path,
    get_mobile_transfer_context_by_session_id,
    update_mobile_transfer_state,
)
from dt_image_search.mobile.mobile_transfer_service import MOBILE_TRANSFER_STARTED_EVENT
from dt_image_search.model.dts_db import create_db_conn, get_config, get_folder_by_id, set_config
from dt_image_search.tools.dts_event_bus import default_bus
from pc_common.telemetry.telemetry_client import log


class MobileBackupConflict(RuntimeError):
    """An operation conflicts with a live or replaced backup session."""


@dataclass
class _MismatchPrompt:
    context: MobileBackupAgainMismatchContext
    decision: MobileBackupAgainDecision = MobileBackupAgainDecision.CANCEL
    completed: threading.Event = field(default_factory=threading.Event)


class MobileBackupService:
    """Coordinate web backup commands using the existing mobile protocol."""

    def __init__(self, ctx: BMContext):
        self._ctx = ctx
        self._lock = threading.RLock()
        self._pairing: MobilePairingService | None = None
        self._draft: MobilePairingSessionDraft | None = None
        self._qr_image: str | None = None
        self._mismatch: _MismatchPrompt | None = None
        self._intent: object | None = None
        self._subscription = default_bus.subscribe(MOBILE_TRANSFER_STARTED_EVENT, self._on_transfer_started)

    def snapshot(self) -> dict:
        """Restore pairing intent and persisted progress after page reloads."""
        with self._lock:
            with create_db_conn() as conn:
                folders = get_mobile_backup_folders(conn)
                destination = get_config(conn, "mobile_backup_parent_path")
            if not destination or not Path(destination).is_dir():
                pictures = Path.home() / "Pictures"
                destination = (pictures if pictures.is_dir() else Path.home()).as_posix()
            pairing = None
            if self._draft is not None and self._pairing is not None:
                result = self._pairing.current_result()
                token = self._draft.token_for(MobilePlatform.IOS)
                state = result.state.value
                if result.state == PairingResultState.WAITING and token.is_expired():
                    state = PairingResultState.EXPIRED.value
                pairing = {
                    "session_id": self._draft.session_id,
                    "destination_parent": self._draft.destination_parent,
                    "state": state,
                    "message": result.message,
                    "device_name": result.device_name,
                    "folder_path": result.folder_path,
                    "transport": result.transport,
                    "qr_image": self._qr_image if result.state != PairingResultState.ACCEPTED else None,
                    "expires_at": token.expires_at.isoformat(),
                    "seconds_remaining": token.seconds_remaining(),
                    "mismatch": {
                        "selected_folder_path": self._mismatch.context.selected_folder_path,
                        "replacement_device_name": self._mismatch.context.replacement_device_name,
                    } if self._mismatch else None,
                }
            return {"destination_parent": destination, "folders": folders, "pairing": pairing}

    def start(self, destination_parent: str | None = None, folder_id: int | None = None) -> dict:
        """Start a new pairing or explicitly reuse a registered device folder."""
        with self._lock:
            with create_db_conn() as conn:
                if any(folder["status"] in ("paired", "transferring") for folder in get_mobile_backup_folders(conn)):
                    raise MobileBackupConflict("已有备份正在进行，请先停止当前备份。")
                if self._draft is not None and self._pairing is not None:
                    result = self._pairing.current_result()
                    transfer = get_mobile_transfer_context_by_session_id(conn, session_id=self._draft.session_id)
                    if result.state != PairingResultState.ACCEPTED or (
                        transfer is not None and transfer.session_status in ("paired", "transferring")
                    ):
                        raise MobileBackupConflict("已有配对或备份正在进行，请先取消或停止。")
                context = None
                intent = object()
                if folder_id is not None:
                    folder = get_folder_by_id(conn, folder_id)
                    binding = get_mobile_folder_binding_by_path(conn, folder_path=folder.path) if folder else None
                    if binding is None:
                        raise ValueError("未找到该手机的备份目录，请刷新后重试。")
                    destination_parent = Path(binding.folder_path).parent.as_posix()
                    context = MobileBackupAgainSessionContext(
                        selected_folder_id=binding.folder_id,
                        selected_folder_path=binding.folder_path,
                        expected_device_uuid=binding.device_uuid,
                        mismatch_resolver=lambda mismatch: self._resolve_mismatch(intent, mismatch),
                    )
                if not destination_parent or not destination_parent.strip():
                    raise ValueError("请选择备份保存位置。")
                destination = Path(destination_parent).expanduser().resolve()
                if not destination.is_dir() or not os.access(destination, os.W_OK):
                    raise ValueError("备份保存位置不存在或不可写。")
                if self._pairing is None:
                    self._pairing = MobilePairingService(self._ctx)
                else:
                    self._pairing.close_active_session()
                self._mismatch = None
                self._intent = intent
                self._draft = self._pairing.start_pairing_session(destination.as_posix(), backup_again_context=context)
                self._render_qr()
                set_config(conn, "mobile_backup_parent_path", destination.as_posix())
            return self.snapshot()

    def refresh(self, session_id: str) -> dict:
        """Rotate the shared iOS/Android token and invalidate the old QR."""
        with self._lock:
            self._require_session(session_id)
            if self._pairing.current_result().state in (PairingResultState.MISMATCHED, PairingResultState.STOPPED):
                raise MobileBackupConflict("请先完成配对确认，或取消此次配对后重新开始。")
            try:
                self._pairing.refresh_token(MobilePlatform.IOS)
            except RuntimeError as exc:
                raise MobileBackupConflict(str(exc)) from exc
            self._render_qr()
            return self.snapshot()

    def cancel(self, session_id: str) -> None:
        """Cancel unclaimed pairing while leaving accepted transfers intact."""
        with self._lock:
            self._require_session(session_id)
            if self._pairing.current_result().state == PairingResultState.ACCEPTED:
                raise MobileBackupConflict("手机已配对，请使用停止备份。")
            if self._mismatch is not None:
                self._mismatch.completed.set()
            self._intent = None
            self._pairing.close_active_session()
            self._draft = None
            self._mismatch = None

    def decide_mismatch(self, session_id: str, decision: MobileBackupAgainDecision) -> dict:
        """Resolve a replacement phone only after an explicit web command."""
        with self._lock:
            self._require_session(session_id)
            if self._mismatch is None or self._mismatch.completed.is_set():
                raise MobileBackupConflict("该配对确认已失效，请刷新。")
            prompt = self._mismatch
            prompt.decision = decision
            self._mismatch = None
            prompt.completed.set()
            return self.snapshot()

    def stop(self, session_id: str) -> dict:
        """Stop a paired or transferring session, preserving received files."""
        with self._lock:
            with create_db_conn() as conn:
                transfer = get_mobile_transfer_context_by_session_id(conn, session_id=session_id)
                if transfer is None or transfer.session_status not in ("paired", "transferring"):
                    raise MobileBackupConflict("该备份已经结束，请刷新状态。")
                timestamp = datetime.now(timezone.utc)
                state = resolve_next_backup_state(
                    current_folder_transfer_state=transfer.folder_transfer_state,
                    event=MobileBackupEvent.TRANSFER_STOPPED,
                    fallback_state=MobileBackupState.TRANSFER_IN_PROGRESS,
                )
                update_mobile_transfer_state(
                    conn, session_id=session_id, device_uuid=transfer.device_uuid,
                    session_status=MOBILE_BACKUP_SESSION_STATUS_STOPPED,
                    folder_transfer_state=folder_transfer_state_from_backup_state(state),
                    updated_at=timestamp, ended_at=timestamp,
                )
            if self._draft is not None and self._draft.session_id == session_id:
                self._pairing.close_active_session()
                self._draft = None
            return self.snapshot()

    def shutdown(self) -> None:
        """Release mismatch waiters, transports and event subscriptions."""
        with self._lock:
            if self._mismatch is not None:
                self._mismatch.completed.set()
            self._intent = None
            pairing = self._pairing
            self._draft = None
            self._pairing = None
        self._subscription.dispose()
        if pairing is not None:
            pairing.shutdown()

    def _require_session(self, session_id: str) -> None:
        if self._draft is None or self._draft.session_id != session_id:
            raise MobileBackupConflict("配对会话已失效，请刷新后重试。")

    def _render_qr(self) -> None:
        image = qrcode.make(self._draft.token_for(MobilePlatform.IOS).payload)
        with BytesIO() as buffer:
            image.save(buffer, format="PNG")
            self._qr_image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    def _resolve_mismatch(self, intent: object, context: MobileBackupAgainMismatchContext) -> MobileBackupAgainDecision:
        with self._lock:
            if self._intent is not intent:
                return MobileBackupAgainDecision.CANCEL
            prompt = _MismatchPrompt(context)
            self._mismatch = prompt
        prompt.completed.wait(timeout=300)
        with self._lock:
            if self._mismatch is prompt:
                self._mismatch = None
            return prompt.decision

    def _on_transfer_started(self, *, session_id: str, folder_path: str, **_: object) -> None:
        try:
            with create_db_conn() as conn:
                transfer = get_mobile_transfer_context_by_session_id(conn, session_id=session_id)
                folder = get_folder_by_id(conn, transfer.folder_id) if transfer else None
            if folder is not None:
                watch_and_index(self._ctx, folder)
        except (OSError, RuntimeError, sqlite3.Error) as exc:
            log("error", message=f"MobileBackupService: could not index backup folder: {exc}")
            default_bus.publish("status_message", level="error", message="备份目录索引启动失败，请重试索引。")
