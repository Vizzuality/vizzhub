"""Asset inventory widget service: reads over the managed equipments/movements registries."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import TokenData
from app.modules.iso_docs.api.deps import check_user_access, is_iso_docs_editor
from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from app.modules.iso_docs.models.registry_type import RegistryTypeDB
from app.modules.iso_docs.schemas.asset_inventory import DeviceResponse, MovementResponse
from app.modules.iso_docs.services.managed_registries import (
    ASSET_INVENTORY_WIDGET_KEY,
    EQUIPMENTS_TYPE_SLUG,
    MOVEMENTS_TYPE_SLUG,
)

logger = structlog.get_logger()

_DEVICE_FIELDS = (
    "equipment_name",
    "description",
    "model",
    "serial_number",
    "status",
    "entry_date",
    "return_date",
    "delivery_doc",
    "return_doc",
    "asset_owner",
)
_MOVEMENT_FIELDS = ("date", "from_user", "to_user", "status", "document")


def normalize_serial(value: str) -> str:
    return value.strip().upper()


async def _registry_node(db: AsyncSession, type_slug: str) -> IsoDocNodeDB:
    node = await db.scalar(
        select(IsoDocNodeDB)
        .join(RegistryTypeDB, RegistryTypeDB.id == IsoDocNodeDB.registry_type_id)
        .where(IsoDocNodeDB.type == "registry", RegistryTypeDB.slug == type_slug)
    )
    if node is None:
        raise HTTPException(status_code=404, detail=f"Registry '{type_slug}' not found")
    return node


async def resolve_registries(db: AsyncSession) -> tuple[IsoDocNodeDB, IsoDocNodeDB]:
    return (
        await _registry_node(db, EQUIPMENTS_TYPE_SLUG),
        await _registry_node(db, MOVEMENTS_TYPE_SLUG),
    )


async def check_read_access(db: AsyncSession, user: TokenData) -> None:
    if is_iso_docs_editor(user):
        return
    widget_id = await db.scalar(
        select(IsoDocNodeDB.id).where(IsoDocNodeDB.widget_key == ASSET_INVENTORY_WIDGET_KEY)
    )
    if widget_id is None:
        raise HTTPException(status_code=404, detail="Asset inventory widget not found")
    await check_user_access(db, widget_id, user)


def _device_from_row(row: RegistryRowDB) -> DeviceResponse | None:
    data: dict[str, Any] = row.data
    payload = {key: data.get(key) for key in _DEVICE_FIELDS}
    try:
        return DeviceResponse(row_id=row.id, holder=data.get("user"), **payload)
    except ValidationError:
        logger.warning("asset_inventory_device_row_invalid", row_id=str(row.id))
        return None


def _movement_from_row(row: RegistryRowDB) -> MovementResponse | None:
    data: dict[str, Any] = row.data
    try:
        return MovementResponse(row_id=row.id, **{key: data.get(key) for key in _MOVEMENT_FIELDS})
    except ValidationError:
        logger.warning("asset_inventory_movement_row_invalid", row_id=str(row.id))
        return None


async def _rows(db: AsyncSession, node_id: UUID) -> list[RegistryRowDB]:
    result = await db.execute(
        select(RegistryRowDB)
        .where(RegistryRowDB.node_id == node_id)
        .order_by(RegistryRowDB.row_index)
    )
    return list(result.scalars().all())


async def list_devices(db: AsyncSession) -> list[DeviceResponse]:
    equipments, _ = await resolve_registries(db)
    devices = [d for r in await _rows(db, equipments.id) if (d := _device_from_row(r))]
    return sorted(
        devices,
        key=lambda d: (d.holder is None, (d.holder or "").lower(), d.equipment_name.lower()),
    )


async def get_device_history(db: AsyncSession, row_id: UUID) -> list[MovementResponse]:
    equipments, movements = await resolve_registries(db)
    device_row = await db.scalar(
        select(RegistryRowDB).where(
            RegistryRowDB.id == row_id, RegistryRowDB.node_id == equipments.id
        )
    )
    if device_row is None:
        raise HTTPException(status_code=404, detail="Device not found")
    serial = normalize_serial(str(device_row.data.get("serial_number") or ""))
    history: list[tuple[str, int, MovementResponse]] = []
    for row in await _rows(db, movements.id):
        if normalize_serial(str(row.data.get("serial") or "")) != serial:
            continue
        if movement := _movement_from_row(row):
            history.append((str(row.data.get("date")), row.row_index, movement))
    history.sort(key=lambda item: item[:2])
    return [movement for _, _, movement in history]
