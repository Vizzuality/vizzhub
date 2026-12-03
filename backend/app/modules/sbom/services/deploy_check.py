"""Flags production deploys that never produced an SBOM."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.deploy_event import SbomDeployEventDB
from app.modules.sbom.models.document import SbomDocumentDB
from app.modules.sbom.services.repositories import find_projects_for_repo

GRACE = timedelta(minutes=30)
LOOKBACK = timedelta(days=2)


@dataclass
class MissingSbom:
    event: SbomDeployEventDB
    project_names: list[str]
    project_ids: list[UUID] = field(default_factory=list)


async def check_pending_deploys(db: AsyncSession, now: datetime) -> list[MissingSbom]:
    result = await db.execute(
        select(SbomDeployEventDB).where(
            SbomDeployEventDB.status == "pending",
            SbomDeployEventDB.deployed_at > now - LOOKBACK,
            SbomDeployEventDB.deployed_at < now - GRACE,
        )
    )
    missing: list[MissingSbom] = []
    for event in result.scalars().all():
        has_sbom = await db.scalar(
            select(
                exists().where(
                    SbomDocumentDB.repository_id == event.repository_id,
                    SbomDocumentDB.commit_sha == event.commit_sha,
                    SbomDocumentDB.environment == event.environment,
                )
            )
        )
        if has_sbom:
            event.status = "ok"
            continue
        projects = await find_projects_for_repo(db, event.repository_id, event.repository_full_name)
        if not projects:
            event.status = "ignored"
            continue
        event.status = "missing"
        missing.append(
            MissingSbom(
                event=event,
                project_names=[p.name for p in projects],
                project_ids=[p.id for p in projects],
            )
        )
    await db.flush()
    return missing


async def unnotified_missing(db: AsyncSession, now: datetime) -> list[MissingSbom]:
    """Missing deploys still waiting for an alert; failed sends are retried on later runs."""
    result = await db.execute(
        select(SbomDeployEventDB).where(
            SbomDeployEventDB.status == "missing",
            SbomDeployEventDB.notified_at.is_(None),
            SbomDeployEventDB.deployed_at > now - LOOKBACK,
        )
    )
    items: list[MissingSbom] = []
    for event in result.scalars().all():
        projects = await find_projects_for_repo(db, event.repository_id, event.repository_full_name)
        if projects:
            items.append(
                MissingSbom(
                    event=event,
                    project_names=[p.name for p in projects],
                    project_ids=[p.id for p in projects],
                )
            )
    return items
