"""Flags deploys that never produced an SBOM.

Both environment kinds are recorded and checked; alerts are production-only.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.deploy_event import SbomDeployEventDB
from app.modules.sbom.models.document import SbomDocumentDB
from app.modules.sbom.services.environments import PLATFORM_COMPONENT, environment_kind_clause
from app.modules.sbom.services.repositories import find_projects_for_repo

GRACE = timedelta(minutes=30)
LOOKBACK = timedelta(days=2)


@dataclass
class MissingSbom:
    event: SbomDeployEventDB
    project_names: list[str]
    project_ids: list[UUID] = field(default_factory=list)


@dataclass
class DeployCheckResult:
    checked: int
    expired: int
    missing: list[MissingSbom]


async def _has_sbom(db: AsyncSession, event: SbomDeployEventDB) -> bool:
    return bool(
        await db.scalar(
            select(
                exists().where(
                    SbomDocumentDB.repository_id == event.repository_id,
                    SbomDocumentDB.commit_sha == event.commit_sha,
                    SbomDocumentDB.environment == event.environment,
                    # A platform document alone must not hide failed image scans.
                    SbomDocumentDB.component != PLATFORM_COMPONENT,
                )
            )
        )
    )


async def check_pending_deploys(db: AsyncSession, now: datetime) -> DeployCheckResult:
    """Classify pending deploys and re-check recent missing ones.

    The SBOM test is per deploy commit and environment, not per component: a
    multi-image deploy counts as covered once any of its images uploaded.
    A `missing` deploy flips to `ok` when its SBOM arrives late (a manual
    re-run), as long as it is within LOOKBACK. Pending deploys older than
    LOOKBACK (worker down) are set to `ignored` instead of waiting forever.
    """
    expired = await db.execute(
        update(SbomDeployEventDB)
        .where(
            SbomDeployEventDB.status == "pending",
            SbomDeployEventDB.deployed_at <= now - LOOKBACK,
        )
        .values(status="ignored")
        .execution_options(synchronize_session="fetch")
    )
    result = await db.execute(
        select(SbomDeployEventDB).where(
            SbomDeployEventDB.deployed_at > now - LOOKBACK,
            or_(
                and_(
                    SbomDeployEventDB.status == "pending",
                    SbomDeployEventDB.deployed_at < now - GRACE,
                ),
                SbomDeployEventDB.status == "missing",
            ),
        )
    )
    events = result.scalars().all()
    missing: list[MissingSbom] = []
    for event in events:
        if await _has_sbom(db, event):
            event.status = "ok"
            continue
        if event.status == "missing":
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
    return DeployCheckResult(checked=len(events), expired=expired.rowcount or 0, missing=missing)


async def unnotified_missing(db: AsyncSession, now: datetime) -> list[MissingSbom]:
    """Production missing deploys still awaiting an alert; failed sends retry on later runs."""
    result = await db.execute(
        select(SbomDeployEventDB).where(
            SbomDeployEventDB.status == "missing",
            environment_kind_clause(SbomDeployEventDB.environment, "production"),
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
