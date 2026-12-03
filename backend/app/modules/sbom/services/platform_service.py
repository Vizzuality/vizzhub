"""Manually declared platform services of a project."""

from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models import SbomPlatformServiceDB
from app.modules.sbom.schemas import (
    PlatformServiceCreate,
    PlatformServiceOut,
    PlatformServiceUpdate,
)
from app.modules.sbom.services.cyclonedx import normalize_name

logger = structlog.get_logger()


class DuplicatePlatformServiceError(Exception):
    pass


def _out(row: SbomPlatformServiceDB) -> PlatformServiceOut:
    return PlatformServiceOut.model_validate(row, from_attributes=True)


async def _is_duplicate(
    db: AsyncSession,
    project_id: UUID,
    normalized_name: str,
    provider: str | None,
    exclude_id: UUID | None = None,
) -> bool:
    stmt = select(SbomPlatformServiceDB.id).where(
        SbomPlatformServiceDB.project_id == project_id,
        SbomPlatformServiceDB.normalized_name == normalized_name,
        func.coalesce(SbomPlatformServiceDB.provider, "") == (provider or ""),
    )
    if exclude_id is not None:
        stmt = stmt.where(SbomPlatformServiceDB.id != exclude_id)
    with db.no_autoflush:
        return (await db.execute(stmt.limit(1))).first() is not None


async def _flush(db: AsyncSession) -> None:
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        raise DuplicatePlatformServiceError from None


async def get_project_platform(db: AsyncSession, project_id: UUID) -> list[PlatformServiceOut]:
    rows = await db.execute(
        select(SbomPlatformServiceDB)
        .where(SbomPlatformServiceDB.project_id == project_id)
        .order_by(SbomPlatformServiceDB.normalized_name, SbomPlatformServiceDB.provider)
    )
    return [_out(row) for row in rows.scalars()]


async def get_platform_service(db: AsyncSession, service_id: UUID) -> SbomPlatformServiceDB | None:
    return await db.get(SbomPlatformServiceDB, service_id)


async def create_platform_service(
    db: AsyncSession, project_id: UUID, payload: PlatformServiceCreate
) -> PlatformServiceOut:
    normalized = normalize_name(payload.name)
    if await _is_duplicate(db, project_id, normalized, payload.provider):
        raise DuplicatePlatformServiceError
    row = SbomPlatformServiceDB(
        project_id=project_id,
        name=payload.name,
        normalized_name=normalized,
        version=payload.version,
        provider=payload.provider,
        notes=payload.notes,
    )
    db.add(row)
    await _flush(db)
    await db.refresh(row)
    logger.info("sbom_platform_service_created", project_id=str(project_id), service_id=str(row.id))
    return _out(row)


async def update_platform_service(
    db: AsyncSession, row: SbomPlatformServiceDB, payload: PlatformServiceUpdate
) -> PlatformServiceOut:
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        row.name = changes["name"]
        row.normalized_name = normalize_name(changes["name"])
    for field in ("version", "provider", "notes"):
        if field in changes:
            setattr(row, field, changes[field])
    if await _is_duplicate(db, row.project_id, row.normalized_name, row.provider, row.id):
        db.expire(row)
        raise DuplicatePlatformServiceError
    await _flush(db)
    await db.refresh(row)
    logger.info(
        "sbom_platform_service_updated", project_id=str(row.project_id), service_id=str(row.id)
    )
    return _out(row)


async def delete_platform_service(db: AsyncSession, row: SbomPlatformServiceDB) -> None:
    project_id, service_id = row.project_id, row.id
    await db.delete(row)
    await db.flush()
    logger.info(
        "sbom_platform_service_deleted", project_id=str(project_id), service_id=str(service_id)
    )
