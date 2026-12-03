"""Deploy environment mappings and collector component declarations."""

from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models import SbomCollectorComponentDB, SbomEnvironmentNameDB
from app.modules.sbom.schemas import (
    CollectorComponentIn,
    CollectorComponentOut,
    EnvironmentMappingUpdate,
    EnvironmentNameOut,
)

logger = structlog.get_logger()


class DuplicateComponentError(Exception):
    pass


def _env_out(row: SbomEnvironmentNameDB) -> EnvironmentNameOut:
    return EnvironmentNameOut.model_validate(row, from_attributes=True)


def _component_out(row: SbomCollectorComponentDB) -> CollectorComponentOut:
    return CollectorComponentOut.model_validate(row, from_attributes=True)


async def list_environments(db: AsyncSession, project: ProjectDB) -> list[EnvironmentNameOut]:
    if not project.github_repo:
        return []
    rows = await db.execute(
        select(SbomEnvironmentNameDB)
        .where(
            func.lower(SbomEnvironmentNameDB.repository_full_name) == project.github_repo.lower()
        )
        .order_by(SbomEnvironmentNameDB.last_seen_at.desc())
    )
    return [_env_out(row) for row in rows.scalars()]


async def get_environment(db: AsyncSession, environment_id: UUID) -> SbomEnvironmentNameDB | None:
    return await db.get(SbomEnvironmentNameDB, environment_id)


async def map_environment(
    db: AsyncSession, row: SbomEnvironmentNameDB, payload: EnvironmentMappingUpdate
) -> EnvironmentNameOut:
    # Only the mapping row changes: stored events and documents keep their resolved kind.
    row.target = payload.target
    row.mode = payload.mode
    await db.flush()
    await db.refresh(row)
    logger.info(
        "sbom_environment_mapped",
        environment_id=str(row.id),
        repository=row.repository_full_name,
        name=row.name,
        target=row.target,
        mode=row.mode,
    )
    return _env_out(row)


async def _is_duplicate(
    db: AsyncSession, project_id: UUID, name: str, exclude_id: UUID | None = None
) -> bool:
    stmt = select(SbomCollectorComponentDB.id).where(
        SbomCollectorComponentDB.project_id == project_id, SbomCollectorComponentDB.name == name
    )
    if exclude_id is not None:
        stmt = stmt.where(SbomCollectorComponentDB.id != exclude_id)
    with db.no_autoflush:
        return (await db.execute(stmt.limit(1))).first() is not None


async def _flush(db: AsyncSession) -> None:
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        raise DuplicateComponentError from None


async def list_components(db: AsyncSession, project_id: UUID) -> list[CollectorComponentOut]:
    rows = await db.execute(
        select(SbomCollectorComponentDB)
        .where(SbomCollectorComponentDB.project_id == project_id)
        .order_by(SbomCollectorComponentDB.name)
    )
    return [_component_out(row) for row in rows.scalars()]


async def get_component(db: AsyncSession, component_id: UUID) -> SbomCollectorComponentDB | None:
    return await db.get(SbomCollectorComponentDB, component_id)


async def create_component(
    db: AsyncSession, project_id: UUID, payload: CollectorComponentIn
) -> CollectorComponentOut:
    if await _is_duplicate(db, project_id, payload.name):
        raise DuplicateComponentError
    row = SbomCollectorComponentDB(project_id=project_id, **payload.model_dump())
    db.add(row)
    await _flush(db)
    await db.refresh(row)
    logger.info("sbom_collector_component_created", project_id=str(project_id), component=row.name)
    return _component_out(row)


async def update_component(
    db: AsyncSession, row: SbomCollectorComponentDB, payload: CollectorComponentIn
) -> CollectorComponentOut:
    changes = payload.model_dump(exclude_unset=True)
    if await _is_duplicate(db, row.project_id, changes["name"], row.id):
        raise DuplicateComponentError
    for field, value in changes.items():
        setattr(row, field, value)
    await _flush(db)
    await db.refresh(row)
    logger.info(
        "sbom_collector_component_updated", project_id=str(row.project_id), component=row.name
    )
    return _component_out(row)


async def delete_component(db: AsyncSession, row: SbomCollectorComponentDB) -> None:
    project_id, name = row.project_id, row.name
    await db.delete(row)
    await db.flush()
    logger.info("sbom_collector_component_deleted", project_id=str(project_id), component=name)
