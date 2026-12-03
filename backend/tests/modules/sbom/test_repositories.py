"""Tests for repository identity pinning and project resolution."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models.repository import SbomRepositoryDB
from app.modules.sbom.services.repositories import (
    RepositoryMismatchError,
    find_projects_for_repo,
    resolve_repository,
)


async def _project(
    db: AsyncSession, code: str, github_repo: str, status: ProjectStatus = ProjectStatus.LIVE
) -> ProjectDB:
    project = ProjectDB(name=f"p-{code}", code=code, status=status.value, github_repo=github_repo)
    db.add(project)
    await db.flush()
    return project


@pytest.mark.asyncio
async def test_first_sight_pins_id(db_session: AsyncSession, default_program: str) -> None:
    project = await _project(db_session, "SBR1", "acme/widget")
    resolved = await resolve_repository(db_session, 1001, "acme/widget")
    assert resolved.renamed_from is None
    assert [p.id for p in resolved.projects] == [project.id]
    row = await db_session.get(SbomRepositoryDB, 1001)
    assert row is not None and row.full_name == "acme/widget"


@pytest.mark.asyncio
async def test_same_name_other_id_raises(db_session: AsyncSession, default_program: str) -> None:
    await resolve_repository(db_session, 1002, "acme/gadget")
    with pytest.raises(RepositoryMismatchError):
        await resolve_repository(db_session, 9999, "acme/gadget")


@pytest.mark.asyncio
async def test_new_repo_reusing_renamed_name_is_rejected(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session, "SBR8", "acme/reused")
    await resolve_repository(db_session, 1008, "acme/reused")
    await resolve_repository(db_session, 1008, "acme/successor")

    with pytest.raises(RepositoryMismatchError):
        await resolve_repository(db_session, 2008, "Acme/Reused")
    assert await db_session.get(SbomRepositoryDB, 2008) is None


@pytest.mark.asyncio
async def test_rename_matches_old_github_repo_and_records_previous(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "SBR2", "acme/old-name")
    await resolve_repository(db_session, 1003, "acme/old-name")
    resolved = await resolve_repository(db_session, 1003, "acme/new-name")
    assert resolved.renamed_from == "acme/old-name"
    assert [p.id for p in resolved.projects] == [project.id]
    row = await db_session.get(SbomRepositoryDB, 1003)
    assert row is not None
    assert row.previous_full_name == "acme/old-name"
    assert row.full_name == "acme/new-name"


@pytest.mark.asyncio
async def test_only_live_projects_returned(db_session: AsyncSession, default_program: str) -> None:
    live = await _project(db_session, "SBR3", "acme/live")
    await _project(db_session, "SBR4", "acme/live", ProjectStatus.FINISHED)
    resolved = await resolve_repository(db_session, 1004, "acme/live")
    assert [p.id for p in resolved.projects] == [live.id]


@pytest.mark.asyncio
async def test_github_repo_match_is_case_insensitive(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "SBR5", "Acme/Case")
    resolved = await resolve_repository(db_session, 1005, "acme/case")
    assert [p.id for p in resolved.projects] == [project.id]


@pytest.mark.asyncio
async def test_resolve_repository_insert_is_conflict_safe(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "SBR6", "acme/matrix")
    # Row registered by "another transaction" (a parallel matrix job) first.
    await db_session.execute(
        text(
            "INSERT INTO sbom_repositories (repository_id, full_name) VALUES (1006, 'acme/matrix')"
        )
    )
    resolved = await resolve_repository(db_session, 1006, "acme/matrix")

    assert [p.id for p in resolved.projects] == [project.id]
    assert resolved.renamed_from is None
    count = await db_session.execute(
        select(func.count())
        .select_from(SbomRepositoryDB)
        .where(SbomRepositoryDB.repository_id == 1006)
    )
    assert count.scalar_one() == 1


@pytest.mark.asyncio
async def test_find_projects_matches_previous_name_after_rename(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "SBR5", "acme/before")
    await resolve_repository(db_session, 1005, "acme/before")
    await resolve_repository(db_session, 1005, "acme/after")
    found = await find_projects_for_repo(db_session, 1005, "acme/after")
    assert [p.id for p in found] == [project.id]


@pytest.mark.asyncio
async def test_find_projects_unknown_id_matches_current_name_only(
    db_session: AsyncSession, default_program: str
) -> None:
    current = await _project(db_session, "SBR6", "acme/known-now")
    await _project(db_session, "SBR7", "acme/known-before")
    found = await find_projects_for_repo(db_session, 424242, "acme/known-now")
    assert [p.id for p in found] == [current.id]
