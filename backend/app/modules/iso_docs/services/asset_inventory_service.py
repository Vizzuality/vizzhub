"""Asset inventory widget service: reads over the managed equipments/movements registries."""

from __future__ import annotations

import datetime as dt
from typing import Any
from uuid import UUID

import structlog
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.auth import TokenData
from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.modules.iso_docs.api.deps import check_user_access, is_iso_docs_editor
from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_attachment import RegistryAttachmentDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from app.modules.iso_docs.models.registry_type import RegistryTypeDB
from app.modules.iso_docs.schemas.asset_inventory import (
    DeviceCreate,
    DeviceResponse,
    DeviceUpdate,
    DocumentFile,
    MovementResponse,
    TransferRequest,
)
from app.modules.iso_docs.services.managed_registries import (
    ASSET_INVENTORY_WIDGET_KEY,
    EQUIPMENTS_TYPE_SLUG,
    MOVEMENTS_TYPE_SLUG,
)
from app.modules.iso_docs.services.registry_attachment_service import (
    delete_attachment,
    get_attachment_url,
    upload_attachment,
)
from app.modules.iso_docs.services.registry_service import get_next_row_index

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


def _single(nodes: list[IsoDocNodeDB], what: str) -> IsoDocNodeDB:
    """Refuse to pick one of several candidates: writes would land on an arbitrary node."""
    if not nodes:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    if len(nodes) > 1:
        logger.error(
            "asset_inventory_node_ambiguous",
            target=what,
            node_ids=[str(n.id) for n in nodes],
        )
        raise HTTPException(status_code=500, detail=f"More than one node backs {what}")
    return nodes[0]


async def _registry_node(db: AsyncSession, type_slug: str) -> IsoDocNodeDB:
    result = await db.execute(
        select(IsoDocNodeDB)
        .join(RegistryTypeDB, RegistryTypeDB.id == IsoDocNodeDB.registry_type_id)
        .where(IsoDocNodeDB.type == "registry", RegistryTypeDB.slug == type_slug)
    )
    return _single(list(result.scalars().all()), f"Registry '{type_slug}'")


async def resolve_registries(db: AsyncSession) -> tuple[IsoDocNodeDB, IsoDocNodeDB]:
    return (
        await _registry_node(db, EQUIPMENTS_TYPE_SLUG),
        await _registry_node(db, MOVEMENTS_TYPE_SLUG),
    )


async def check_read_access(db: AsyncSession, user: TokenData) -> None:
    if is_iso_docs_editor(user):
        return
    result = await db.execute(
        select(IsoDocNodeDB).where(IsoDocNodeDB.widget_key == ASSET_INVENTORY_WIDGET_KEY)
    )
    widget = _single(list(result.scalars().all()), "Asset inventory widget")
    await check_user_access(db, widget.id, user)


def _document_file(row: RegistryRowDB, field_key: str) -> DocumentFile | None:
    files = [a for a in row.attachments if a.field_key == field_key]
    if not files:
        return None
    latest = max(files, key=lambda a: a.created_at)
    return DocumentFile(
        id=latest.id, filename=latest.filename, url=get_attachment_url(latest.s3_key)
    )


def _device_from_row(row: RegistryRowDB) -> DeviceResponse | None:
    data: dict[str, Any] = row.data
    payload = {key: data.get(key) for key in _DEVICE_FIELDS}
    try:
        return DeviceResponse(
            row_id=row.id,
            holder=data.get("user"),
            delivery_file=_document_file(row, "delivery_doc"),
            return_file=_document_file(row, "return_doc"),
            **payload,
        )
    except ValidationError:
        logger.warning("asset_inventory_device_row_invalid", row_id=str(row.id))
        return None


def _movement_from_row(row: RegistryRowDB) -> MovementResponse | None:
    data: dict[str, Any] = row.data
    try:
        return MovementResponse(
            row_id=row.id,
            file=_document_file(row, "document"),
            **{key: data.get(key) for key in _MOVEMENT_FIELDS},
        )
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
    return await _serial_movements(db, movements.id, serial)


async def _serial_movements(db: AsyncSession, node_id: UUID, serial: str) -> list[MovementResponse]:
    """Valid movements of a serial, oldest first (parsed date, then row order)."""
    history: list[tuple[dt.date, int, MovementResponse]] = []
    for row in await _rows(db, node_id):
        if normalize_serial(str(row.data.get("serial") or "")) != serial:
            continue
        if movement := _movement_from_row(row):
            history.append((movement.date, row.row_index, movement))
    history.sort(key=lambda item: item[:2])
    return [movement for _, _, movement in history]


async def list_active_people(db: AsyncSession) -> list[str]:
    """Display names a holder can take: the exact strings ``ensure_active_user_name`` accepts."""
    user = aliased(UserDB)
    name = user_display_name_expr(user)
    result = await db.execute(select(name).where(user.active.is_(True)).distinct())
    return sorted((n for n in result.scalars().all() if n), key=str.casefold)


async def ensure_active_user_name(db: AsyncSession, name: str) -> None:
    user = aliased(UserDB)
    match = await db.scalar(
        select(user.id).where(user.active.is_(True), user_display_name_expr(user) == name).limit(1)
    )
    if match is None:
        raise HTTPException(status_code=400, detail=f"Unknown user: {name}")


async def _serial_exists(db: AsyncSession, node_id: UUID, serial: str) -> bool:
    return any(
        normalize_serial(str(row.data.get("serial_number") or "")) == serial
        for row in await _rows(db, node_id)
    )


async def create_device(db: AsyncSession, data: DeviceCreate, user_id: UUID) -> DeviceResponse:
    equipments, movements = await resolve_registries(db)
    serial = normalize_serial(data.serial_number)
    if not serial:
        raise HTTPException(status_code=400, detail="Serial number is required")
    if data.holder is not None:
        await ensure_active_user_name(db, data.holder)
    if await _serial_exists(db, equipments.id, serial):
        raise HTTPException(status_code=409, detail=f"Serial number already exists: {serial}")

    device_data: dict[str, Any] = {
        "equipment_name": data.equipment_name,
        "description": data.description,
        "model": data.model,
        "serial_number": serial,
        "asset_owner": data.asset_owner,
        "status": "Active" if data.holder else "Stored",
    }
    if data.holder:
        device_data.update(
            user=data.holder,
            entry_date=data.date.isoformat(),
        )
    movement_data: dict[str, Any] = {
        "date": data.date.isoformat(),
        "from_user": None,
        "to_user": data.holder,
        "serial": serial,
        "status": "Assigned" if data.holder else "Stored",
    }
    device_row = RegistryRowDB(
        node_id=equipments.id,
        row_index=await get_next_row_index(db, equipments.id),
        data={k: v for k, v in device_data.items() if v is not None},
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    movement_row = RegistryRowDB(
        node_id=movements.id,
        row_index=await get_next_row_index(db, movements.id),
        data={k: v for k, v in movement_data.items() if v is not None},
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.add_all([device_row, movement_row])
    await db.flush()
    logger.info("asset_device_created", row_id=str(device_row.id), user_id=str(user_id))
    await db.refresh(device_row, ["attachments"])
    device = _device_from_row(device_row)
    if device is None:
        raise HTTPException(status_code=500, detail="Created device failed validation")
    device.movement_id = movement_row.id
    return device


_GONE_STATUSES = {"Retired", "Sold", "Returned"}
# The device field that mirrors a movement's document; Stored movements have none.
_DEVICE_DOC_FIELD = {
    "Assigned": "delivery_doc",
    "Transferred": "delivery_doc",
    "Retired": "return_doc",
    "Sold": "return_doc",
    "Returned": "return_doc",
}


def _drop_files(row: RegistryRowDB, field_key: str) -> list[str]:
    """Unlink a field's files from the row (delete-orphan removes them); return their keys."""
    dropped = [a for a in row.attachments if a.field_key == field_key]
    row.attachments = [a for a in row.attachments if a.field_key != field_key]
    return [a.s3_key for a in dropped]


_END_STATUS = {"retired": "Retired", "sold": "Sold", "returned": "Returned"}


async def _latest_movement_date(db: AsyncSession, node_id: UUID, serial: str) -> dt.date | None:
    history = await _serial_movements(db, node_id, serial)
    return max(m.date for m in history) if history else None


async def transfer_device(
    db: AsyncSession, row_id: UUID, data: TransferRequest, user_id: UUID
) -> DeviceResponse:
    equipments, movements = await resolve_registries(db)
    device_row = await db.scalar(
        select(RegistryRowDB).where(
            RegistryRowDB.id == row_id, RegistryRowDB.node_id == equipments.id
        )
    )
    if device_row is None:
        raise HTTPException(status_code=404, detail="Device not found")

    current: dict[str, Any] = dict(device_row.data)
    status = current.get("status")
    holder: str | None = current.get("user")
    serial = normalize_serial(str(current.get("serial_number") or ""))
    if status in _GONE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Device is already {status}")
    if data.destination == "person" and data.to_user == holder:
        raise HTTPException(status_code=409, detail="Device is already assigned to that user")
    if data.destination == "storage" and status == "Stored":
        raise HTTPException(status_code=409, detail="Device is already stored")
    latest = await _latest_movement_date(db, movements.id, serial)
    if latest is not None and data.date < latest:
        raise HTTPException(
            status_code=409,
            detail=f"Date is earlier than the latest movement ({latest.isoformat()})",
        )
    if data.to_user is not None:
        await ensure_active_user_name(db, data.to_user)

    from_user = holder if status == "Active" else None
    if data.destination == "person":
        movement_status = "Transferred" if status == "Active" else "Assigned"
        current.update(
            user=data.to_user,
            status="Active",
            entry_date=data.date.isoformat(),
            delivery_doc=None,
        )
        _drop_files(device_row, "delivery_doc")
    elif data.destination == "storage":
        movement_status = "Stored"
        current.pop("user", None)
        current["status"] = "Stored"
    else:
        movement_status = _END_STATUS[data.destination]
        current.pop("user", None)
        current.update(
            status=movement_status,
            return_date=data.date.isoformat(),
            return_doc=None,
        )
        _drop_files(device_row, "return_doc")

    movement_data: dict[str, Any] = {
        "date": data.date.isoformat(),
        "from_user": from_user,
        "to_user": data.to_user,
        "serial": serial,
        "status": movement_status,
    }
    device_row.data = {k: v for k, v in current.items() if v is not None}
    device_row.updated_by_id = user_id
    movement_row = RegistryRowDB(
        node_id=movements.id,
        row_index=await get_next_row_index(db, movements.id),
        data={k: v for k, v in movement_data.items() if v is not None},
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    db.add(movement_row)
    await db.flush()
    logger.info(
        "asset_device_transferred",
        row_id=str(row_id),
        user_id=str(user_id),
        destination=data.destination,
    )
    device = _device_from_row(device_row)
    if device is None:
        raise HTTPException(status_code=500, detail="Transferred device failed validation")
    device.movement_id = movement_row.id
    return device


async def update_device(
    db: AsyncSession, row_id: UUID, data: DeviceUpdate, user_id: UUID
) -> DeviceResponse:
    equipments, movements = await resolve_registries(db)
    device_row = await db.scalar(
        select(RegistryRowDB).where(
            RegistryRowDB.id == row_id, RegistryRowDB.node_id == equipments.id
        )
    )
    if device_row is None:
        raise HTTPException(status_code=404, detail="Device not found")

    changes = data.model_dump(exclude_unset=True)
    current: dict[str, Any] = dict(device_row.data)
    old_serial = normalize_serial(str(current.get("serial_number") or ""))
    new_serial: str | None = None
    if "serial_number" in changes:
        candidate = normalize_serial(changes.pop("serial_number"))
        if not candidate:
            raise HTTPException(status_code=400, detail="Serial number is required")
        if candidate != old_serial:
            if await _serial_exists(db, equipments.id, candidate):
                raise HTTPException(
                    status_code=409, detail=f"Serial number already exists: {candidate}"
                )
            new_serial = candidate
            current["serial_number"] = candidate
    current.update(changes)

    device_row.data = {k: v for k, v in current.items() if v is not None}
    device_row.updated_by_id = user_id
    if new_serial is not None:
        for movement in await _rows(db, movements.id):
            if normalize_serial(str(movement.data.get("serial") or "")) == old_serial:
                movement.data = {**movement.data, "serial": new_serial}
                movement.updated_by_id = user_id
    await db.flush()
    logger.info("asset_device_updated", row_id=str(row_id), user_id=str(user_id))
    device = _device_from_row(device_row)
    if device is None:
        raise HTTPException(status_code=500, detail="Updated device failed validation")
    return device


async def attach_movement_document(
    db: AsyncSession,
    movement_id: UUID,
    *,
    file_bytes: bytes,
    filename: str,
    content_type: str,
    user_id: UUID,
) -> MovementResponse:
    """Upload a movement's document, replacing any earlier one.

    When the movement is the device's latest, the same file also becomes the device's
    delivery or return document, as the typed link did before.
    """
    equipments, movements = await resolve_registries(db)
    movement_row = await db.scalar(
        select(RegistryRowDB).where(
            RegistryRowDB.id == movement_id, RegistryRowDB.node_id == movements.id
        )
    )
    if movement_row is None:
        raise HTTPException(status_code=404, detail="Movement not found")
    serial = normalize_serial(str(movement_row.data.get("serial") or ""))
    history = await _serial_movements(db, movements.id, serial)
    device_row = next(
        (
            row
            for row in await _rows(db, equipments.id)
            if normalize_serial(str(row.data.get("serial_number") or "")) == serial
        ),
        None,
    )
    device_field = _DEVICE_DOC_FIELD.get(str(movement_row.data.get("status")))
    mirror = (
        device_row is not None
        and device_field is not None
        and bool(history)
        and history[-1].row_id == movement_id
    )

    s3_key = upload_attachment(file_bytes, filename, content_type)
    replaced = _drop_files(movement_row, "document")
    movement_row.data = {k: v for k, v in movement_row.data.items() if k != "document"}
    movement_row.updated_by_id = user_id
    targets = [(movement_row, "document")]
    if mirror and device_row is not None and device_field is not None:
        replaced += _drop_files(device_row, device_field)
        device_row.data = {k: v for k, v in device_row.data.items() if k != device_field}
        device_row.updated_by_id = user_id
        targets.append((device_row, device_field))
    for row, field_key in targets:
        row.attachments.append(
            RegistryAttachmentDB(
                row_id=row.id,
                node_id=row.node_id,
                field_key=field_key,
                filename=filename,
                s3_key=s3_key,
                content_type=content_type,
                size_bytes=len(file_bytes),
                uploaded_by_id=user_id,
            )
        )
    await db.flush()
    for key in set(replaced):
        # The movement and the device share one object: delete it only when nothing uses it.
        in_use = await db.scalar(
            select(func.count())
            .select_from(RegistryAttachmentDB)
            .where(RegistryAttachmentDB.s3_key == key)
        )
        if not in_use:
            delete_attachment(key)
    await db.refresh(movement_row, ["attachments"])
    logger.info(
        "asset_movement_document_uploaded",
        movement_id=str(movement_id),
        user_id=str(user_id),
        mirrored_to_device=mirror,
    )
    movement = _movement_from_row(movement_row)
    if movement is None:
        raise HTTPException(status_code=500, detail="Movement failed validation")
    return movement
