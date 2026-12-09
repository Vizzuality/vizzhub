"""Asset inventory widget endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from app.core.api.deps import CurrentUser, DBSession
from app.modules.iso_docs.api.deps import IsoDocsEditor
from app.modules.iso_docs.schemas.asset_inventory import (
    DeviceCreate,
    DeviceResponse,
    DeviceUpdate,
    MovementResponse,
    TransferRequest,
)
from app.modules.iso_docs.services import asset_inventory_service as service

router = APIRouter()

_READ_RESPONSES: dict[int | str, dict[str, str]] = {
    403: {"description": "Access denied"},
    404: {"description": "Registry, widget or device not found"},
}


@router.get("/devices", responses=_READ_RESPONSES)
async def list_devices(db: DBSession, user: CurrentUser) -> list[DeviceResponse]:
    await service.check_read_access(db, user)
    return await service.list_devices(db)


@router.get("/devices/{row_id}/history", responses=_READ_RESPONSES)
async def get_device_history(
    row_id: UUID, db: DBSession, user: CurrentUser
) -> list[MovementResponse]:
    await service.check_read_access(db, user)
    return await service.get_device_history(db, row_id)


@router.get(
    "/people",
    responses={403: {"description": "ISO docs editor permission required"}},
)
async def list_people(db: DBSession, user: IsoDocsEditor) -> list[str]:
    return await service.list_active_people(db)


@router.post(
    "/devices",
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"description": "Unknown or inactive holder"},
        403: {"description": "ISO docs editor permission required"},
        404: {"description": "Managed registry not found"},
        409: {"description": "Serial number already registered"},
    },
)
async def create_device(data: DeviceCreate, db: DBSession, user: IsoDocsEditor) -> DeviceResponse:
    return await service.create_device(db, data, UUID(user.user_id))


@router.post(
    "/devices/{row_id}/transfer",
    responses={
        400: {"description": "Unknown or inactive destination user"},
        403: {"description": "ISO docs editor permission required"},
        404: {"description": "Device or managed registry not found"},
        409: {"description": "Transfer conflicts with the device state or movement history"},
    },
)
async def transfer_device(
    row_id: UUID, data: TransferRequest, db: DBSession, user: IsoDocsEditor
) -> DeviceResponse:
    return await service.transfer_device(db, row_id, data, UUID(user.user_id))


@router.patch(
    "/devices/{row_id}",
    responses={
        400: {"description": "Invalid or unsupported field"},
        403: {"description": "ISO docs editor permission required"},
        404: {"description": "Device or managed registry not found"},
        409: {"description": "Serial number already registered"},
    },
)
async def update_device(
    row_id: UUID, data: DeviceUpdate, db: DBSession, user: IsoDocsEditor
) -> DeviceResponse:
    return await service.update_device(db, row_id, data, UUID(user.user_id))
