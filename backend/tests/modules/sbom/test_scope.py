"""Tests for the SBOM project scope."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.scope import sbom_project_scope


@pytest.mark.asyncio
async def test_scope_includes_only_live(db_session: AsyncSession, default_program: str) -> None:
    ids = {}
    for status in ProjectStatus:
        project = ProjectDB(
            name=f"sbom-{status.value}",
            code=f"SB{status.value[:3].upper()}",
            status=status.value,
        )
        db_session.add(project)
        await db_session.flush()
        ids[status] = project.id

    result = await db_session.execute(select(ProjectDB.id).where(sbom_project_scope()))
    in_scope = set(result.scalars().all())

    assert ids[ProjectStatus.LIVE] in in_scope
    assert ids[ProjectStatus.PROPOSAL] not in in_scope
    assert ids[ProjectStatus.FINISHED] not in in_scope
