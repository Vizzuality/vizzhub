"""Identity check and pending work list for the central SBOM collector."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.modules.sbom.models import SbomCollectorComponentDB, SbomDeployEventDB, SbomDocumentDB
from app.modules.sbom.schemas import CollectorJob, CollectorJobComponent
from app.modules.sbom.services.deploy_check import LOOKBACK
from app.modules.sbom.services.environments import PLATFORM_COMPONENT
from app.modules.sbom.services.ingest_service import IngestRejectedError
from app.modules.sbom.services.oidc import OidcClaims
from app.modules.sbom.services.repositories import find_projects_for_repo

MAX_ATTEMPTS = 3
DEFAULT_CONTEXT = "."
DEFAULT_DOCKERFILE = "Dockerfile"


def require_collector(claims: OidcClaims) -> None:
    """Only the configured collector workflow on its configured branch may call."""
    settings = get_settings()
    repository_id = settings.sbom_collector_repository_id
    workflow_ref = settings.sbom_collector_workflow_ref
    if (
        not repository_id
        or not workflow_ref
        or claims.repository_id != repository_id
        or claims.job_workflow_ref != workflow_ref
    ):
        raise IngestRejectedError(403, "not_collector")


async def _configured(
    db: AsyncSession, event: SbomDeployEventDB
) -> dict[str, SbomCollectorComponentDB]:
    projects = await find_projects_for_repo(db, event.repository_id, event.repository_full_name)
    if not projects:
        return {}
    rows = await db.execute(
        select(SbomCollectorComponentDB)
        .where(SbomCollectorComponentDB.project_id.in_([p.id for p in projects]))
        .order_by(SbomCollectorComponentDB.name, SbomCollectorComponentDB.created_at)
    )
    configured: dict[str, SbomCollectorComponentDB] = {}
    for row in rows.scalars():
        configured.setdefault(row.name, row)
    return configured


async def _uploaded(db: AsyncSession, event: SbomDeployEventDB) -> set[str]:
    rows = await db.execute(
        select(SbomDocumentDB.component).where(
            SbomDocumentDB.repository_id == event.repository_id,
            SbomDocumentDB.commit_sha == event.commit_sha,
            SbomDocumentDB.environment == event.environment,
            SbomDocumentDB.component != PLATFORM_COMPONENT,
        )
    )
    return set(rows.scalars())


def _component(name: str, row: SbomCollectorComponentDB | None) -> CollectorJobComponent:
    return CollectorJobComponent(
        name=name,
        context=row.context if row else DEFAULT_CONTEXT,
        dockerfile=row.dockerfile if row else DEFAULT_DOCKERFILE,
        target=row.target if row else None,
    )


async def pending_jobs(db: AsyncSession, now: datetime, limit: int) -> list[CollectorJob]:
    result = await db.execute(
        select(SbomDeployEventDB)
        .where(
            SbomDeployEventDB.collection_mode == "collector",
            SbomDeployEventDB.status.in_(("pending", "missing")),
            SbomDeployEventDB.deployed_at > now - LOOKBACK,
        )
        .order_by(SbomDeployEventDB.deployed_at, SbomDeployEventDB.id)
    )
    jobs: list[CollectorJob] = []
    for event in result.scalars():
        configured = await _configured(db, event)
        wanted = event.expected_components or sorted(configured)
        uploaded = await _uploaded(db, event)
        attempts = event.collector_attempts or {}
        todo = [
            _component(name, configured.get(name))
            for name in wanted
            if name not in uploaded and attempts.get(name, 0) < MAX_ATTEMPTS
        ]
        if not todo:
            continue
        jobs.append(
            CollectorJob(
                event_id=event.id,
                repository=event.repository_full_name,
                repository_id=event.repository_id,
                commit_sha=event.commit_sha,
                environment=event.environment,
                components=todo,
            )
        )
        if len(jobs) >= limit:
            break
    return jobs
