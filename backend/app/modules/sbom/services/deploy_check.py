"""Flags deploys that never produced an SBOM.

Both environment kinds are recorded and checked; alerts are production-only.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.deploy_event import SbomDeployEventDB
from app.modules.sbom.models.document import SbomDocumentDB
from app.modules.sbom.services.collector_components import (
    configured_components,
    wanted_components,
)
from app.modules.sbom.services.environments import PLATFORM_COMPONENT, environment_kind_clause
from app.modules.sbom.services.repositories import find_projects_for_repo

GRACE = timedelta(minutes=30)
# The collector rebuilds images after the deploy, so it needs longer than an action run.
COLLECTOR_GRACE = timedelta(hours=3)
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


async def _missing_components(db: AsyncSession, event: SbomDeployEventDB) -> list[str] | None:
    """Components of the deploy without an SBOM: None when covered, [] when none arrived.

    Each upload carries the components its run meant to send, so an image that
    failed to scan is still expected. Documents from older actions declare
    nothing and only count themselves. Collector deploys expect the event's
    declared components or the projects' configured ones; documents of any
    fidelity cover them.
    """
    rows = await db.execute(
        select(SbomDocumentDB.component, SbomDocumentDB.expected_components).where(
            SbomDocumentDB.repository_id == event.repository_id,
            SbomDocumentDB.commit_sha == event.commit_sha,
            SbomDocumentDB.environment == event.environment,
            # A platform document alone must not hide failed image scans.
            SbomDocumentDB.component != PLATFORM_COMPONENT,
        )
    )
    uploaded: set[str] = set()
    expected: set[str] = set()
    for component, declared in rows.all():
        uploaded.add(component)
        expected.update(declared or ())
    if not uploaded:
        return []
    if event.collection_mode == "collector":
        expected = set(wanted_components(event, await configured_components(db, event)))
    missing = sorted(expected - uploaded - {PLATFORM_COMPONENT})
    return missing or None


async def check_pending_deploys(db: AsyncSession, now: datetime) -> DeployCheckResult:
    """Classify pending deploys and re-check recent missing ones.

    A deploy is covered when every component its run declared has an SBOM for
    the deploy commit and environment; a partial upload stays `missing` and
    records which components failed.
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
                    or_(
                        and_(
                            SbomDeployEventDB.collection_mode == "collector",
                            SbomDeployEventDB.deployed_at < now - COLLECTOR_GRACE,
                        ),
                        and_(
                            SbomDeployEventDB.collection_mode != "collector",
                            SbomDeployEventDB.deployed_at < now - GRACE,
                        ),
                    ),
                ),
                SbomDeployEventDB.status == "missing",
            ),
        )
    )
    events = result.scalars().all()
    missing: list[MissingSbom] = []
    for event in events:
        missing_components = await _missing_components(db, event)
        if missing_components is None:
            event.status = "ok"
            event.missing_components = None
            continue
        if event.status == "missing":
            # A re-run may have filled part of the gap since the alert.
            event.missing_components = missing_components
            continue
        projects = await find_projects_for_repo(db, event.repository_id, event.repository_full_name)
        if not projects:
            event.status = "ignored"
            continue
        event.status = "missing"
        event.missing_components = missing_components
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
