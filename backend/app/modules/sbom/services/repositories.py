"""Repository identity pinning and project resolution for SBOM ingestion."""

from dataclasses import dataclass

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models.repository import SbomRepositoryDB
from app.modules.sbom.scope import sbom_project_scope

logger = structlog.get_logger()


class RepositoryMismatchError(Exception):
    """Another repository id already holds this full name, as current or previous name."""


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


def _claimed_names(full_name: str, repo: SbomRepositoryDB | None) -> set[str]:
    names = {full_name.lower()}
    if repo is not None and repo.previous_full_name:
        names.add(repo.previous_full_name.lower())
    return names


async def find_projects_for_repo(
    db: AsyncSession, repository_id: int, full_name: str
) -> list[ProjectDB]:
    repo = await db.get(SbomRepositoryDB, repository_id)
    return await _projects_for_names(db, _claimed_names(full_name, repo))


async def resolve_repository(
    db: AsyncSession, repository_id: int, full_name: str
) -> ResolvedRepository:
    # A renamed repository keeps claiming its old name: projects still point at it, so a
    # new repository created under that name must not feed the same project.
    name = full_name.lower()
    holder = await db.execute(
        select(SbomRepositoryDB.repository_id)
        .where(
            or_(
                func.lower(SbomRepositoryDB.full_name) == name,
                func.lower(SbomRepositoryDB.previous_full_name) == name,
            ),
            SbomRepositoryDB.repository_id != repository_id,
        )
        .limit(1)
    )
    if holder.scalar_one_or_none() is not None:
        raise RepositoryMismatchError(full_name)

    # Parallel first uploads (matrix deploys) race to register the repository.
    await db.execute(
        pg_insert(SbomRepositoryDB)
        .values(repository_id=repository_id, full_name=full_name)
        .on_conflict_do_nothing(index_elements=["repository_id"])
    )
    # Row lock held until commit: serializes ingestion per repository, so the
    # idempotency check and the current-SBOM swap of concurrent deploys never
    # interleave.
    repo = (
        await db.execute(
            select(SbomRepositoryDB)
            .where(SbomRepositoryDB.repository_id == repository_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    renamed_from: str | None = None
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

    projects = await _projects_for_names(db, _claimed_names(full_name, repo))
    return ResolvedRepository(
        repository_id=repository_id, projects=projects, renamed_from=renamed_from
    )
