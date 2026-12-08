"""Schema tests for SBOM policy findings, exceptions and project status."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models import (
    SbomPolicyExceptionDB,
    SbomPolicyFindingDB,
    SbomPolicyProjectStatusDB,
)


def _finding(project_id, subject: str = "md5") -> SbomPolicyFindingDB:
    now = datetime.now(UTC)
    return SbomPolicyFindingDB(
        project_id=project_id,
        rule="crypto",
        subject=subject,
        locations=["api"],
        source="sbom",
        status="open",
        first_detected_at=now,
        effective_at=now,
        deadline_at=now,
        last_seen_at=now,
    )


@pytest.mark.asyncio
async def test_policy_tables_round_trip(db_session: AsyncSession) -> None:
    project = ProjectDB(name="pol-1", code="PL1", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    await db_session.flush()

    db_session.add(_finding(project.id))
    db_session.add(
        SbomPolicyExceptionDB(
            project_id=project.id,
            rule="crypto",
            subject="md5",
            reason="legacy",
            compensating_measures="isolated",
            requested_at=datetime.now(UTC),
            status="pending",
        )
    )
    db_session.add(
        SbomPolicyProjectStatusDB(
            project_id=project.id,
            last_run_at=datetime.now(UTC),
            ok=True,
            undetermined=[{"subject": "x", "looked_at": ["a"]}],
        )
    )
    await db_session.flush()

    finding = (await db_session.execute(select(SbomPolicyFindingDB))).scalar_one()
    assert finding.id is not None and finding.resolved_at is None
    assert finding.locations == ["api"]


@pytest.mark.asyncio
async def test_duplicate_finding_rejected(db_session: AsyncSession) -> None:
    project = ProjectDB(name="pol-2", code="PL2", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    await db_session.flush()
    db_session.add(_finding(project.id))
    await db_session.flush()
    db_session.add(_finding(project.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


@pytest.mark.asyncio
async def test_project_delete_cascades(db_session: AsyncSession) -> None:
    project = ProjectDB(name="pol-3", code="PL3", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    await db_session.flush()
    db_session.add(_finding(project.id))
    db_session.add(
        SbomPolicyProjectStatusDB(
            project_id=project.id, last_run_at=datetime.now(UTC), ok=True, undetermined=[]
        )
    )
    await db_session.flush()

    await db_session.delete(project)
    await db_session.flush()
    db_session.expire_all()
    assert (await db_session.execute(select(SbomPolicyFindingDB))).first() is None
    assert (await db_session.execute(select(SbomPolicyProjectStatusDB))).first() is None
