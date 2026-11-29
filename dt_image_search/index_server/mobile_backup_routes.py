"""Expose album backup commands without depending on native Qt dialogs.

Author: Codex
Created: 2026-11-29
"""
import asyncio

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from dt_image_search.mobile.apple_mobile_device_support import (
    AppleMobileDeviceSupportInstallError,
    AppleMobileDeviceSupportManager,
)
from dt_image_search.mobile.mobile_backup_service import MobileBackupConflict, MobileBackupService
from dt_image_search.mobile.mobile_pairing_service import MobileBackupAgainDecision


class PairingRequest(BaseModel):
    destination_parent: str | None = None
    folder_id: int | None = Field(default=None, gt=0)


class MismatchRequest(BaseModel):
    decision: MobileBackupAgainDecision


def attach_mobile_backup_routes(app) -> None:
    """Register authenticated backup APIs and lazily create their coordinator."""
    router = APIRouter(prefix="/mobile-backup", dependencies=app.auth_dependencies)
    app.state.mobile_backup = None
    support = AppleMobileDeviceSupportManager()

    def service() -> MobileBackupService:
        if app.state.mobile_backup is None:
            app.state.mobile_backup = MobileBackupService(app.state.ctx)
        return app.state.mobile_backup

    async def run(command, *args):
        try:
            return await asyncio.to_thread(command, *args)
        except MobileBackupConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=503, detail="无法启动手机备份，请检查网络和保存位置后重试。") from exc

    @router.get("")
    async def status():
        return await run(service().snapshot)

    @router.post("/pairing", status_code=201)
    async def start(body: PairingRequest):
        return await run(service().start, body.destination_parent, body.folder_id)

    @router.post("/pairing/{session_id}/refresh")
    async def refresh(session_id: str):
        return await run(service().refresh, session_id)

    @router.delete("/pairing/{session_id}", status_code=204)
    async def cancel(session_id: str):
        await run(service().cancel, session_id)
        return Response(status_code=204)

    @router.post("/pairing/{session_id}/decision")
    async def decide(session_id: str, body: MismatchRequest):
        return await run(service().decide_mismatch, session_id, body.decision)

    @router.post("/sessions/{session_id}/stop")
    async def stop(session_id: str):
        return await run(service().stop, session_id)

    @router.get("/usb-support")
    async def usb_support():
        status = await asyncio.to_thread(support.probe)
        return {
            "is_windows": status.is_windows,
            "is_ready": status.is_ready,
            "can_install": status.can_install,
            "missing_components": status.missing_system_components,
        }

    @router.post("/usb-support/install", status_code=204)
    async def install_usb_support():
        try:
            await asyncio.to_thread(support.launch_installer)
        except AppleMobileDeviceSupportInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(status_code=204)

    app.include_router(router)
