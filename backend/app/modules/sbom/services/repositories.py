"""Repository identity pinning and project resolution for SBOM ingestion."""

from dataclasses import dataclass

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models.repository import SbomRepositoryDB
from app.modules.sbom.scope import sbom_project_scope

logger = structlog.get_logger()


class RepositoryMismatchError(Exception):
    """Another repository id already holds this full name."""


@dataclass
class ResolvedRepository:
    repository_id: int
    projects: list[ProjectDB]
    renamed_from: str | None


async def _projects_for_names(db: AsyncSession, names: set[str]) -> list[ProjectDB]:
    result = await db.execute(
        select(ProjectDB).where(
            sbom_project_scope(),
            func.lower(ProjectDB.github_repo).in_(names),
        )
    )
    return list(result.scalars().all())


async def find_projects_for_repo(
    db: AsyncSession, repository_id: int, full_name: str
) -> list[ProjectDB]:
    names = {full_name.lower()}
    repo = await db.get(SbomRepositoryDB, repository_id)
    if repo is not None and repo.previous_full_name:
        names.add(repo.previous_full_name.lower())
    return await _projects_for_names(db, names)


async def resolve_repository(
    db: AsyncSession, repository_id: int, full_name: str
) -> ResolvedRepository:
    holder = await db.execute(
        select(SbomRepositoryDB.repository_id).where(
            func.lower(SbomRepositoryDB.full_name) == full_name.lower(),
            SbomRepositoryDB.repository_id != repository_id,
        )
    )
    if holder.scalar_one_or_none() is not None:
        raise RepositoryMismatchError(full_name)

    repo = await db.get(SbomRepositoryDB, repository_id)
    renamed_from: str | None = None
    if repo is None:
        repo = SbomRepositoryDB(repository_id=repository_id, full_name=full_name)
        db.add(repo)
    else:
        if repo.full_name.lower() != full_name.lower():
            renamed_from = repo.full_name
            repo.previous_full_name = repo.full_name
            repo.full_name = full_name
            logger.info(
                "sbom_repository_renamed",
                repository_id=repository_id,
                previous_full_name=renamed_from,
                full_name=full_name,
            )
        repo.last_seen_at = func.now()
    await db.flush()

    names = {full_name.lower()}
    if repo.previous_full_name:
        names.add(repo.previous_full_name.lower())
    projects = await _projects_for_names(db, names)
    return ResolvedRepository(
        repository_id=repository_id, projects=projects, renamed_from=renamed_from
    )
