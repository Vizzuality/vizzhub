"""Per-project SBOM coverage: which live repositories actually report SBOMs."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models import (
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from app.modules.sbom.schemas import CoverageRow
from app.modules.sbom.scope import sbom_project_scope


async def get_coverage(db: AsyncSession) -> list[CoverageRow]:
    projects = (
        (
            await db.execute(
                select(ProjectDB)
                .where(sbom_project_scope(), ProjectDB.github_repo.is_not(None))
                .order_by(ProjectDB.name)
            )
        )
        .scalars()
        .all()
    )
    last_sbom: dict[UUID, datetime] = dict(
        (
            await db.execute(
                select(SbomDocumentProjectDB.project_id, func.max(SbomDocumentDB.received_at))
                .join(SbomDocumentDB, SbomDocumentDB.id == SbomDocumentProjectDB.document_id)
                .group_by(SbomDocumentProjectDB.project_id)
            )
        )
        .tuples()
        .all()
    )
    repos = (await db.execute(select(SbomRepositoryDB))).scalars().all()
    by_name = {r.full_name.lower(): r for r in repos}
    by_previous = {r.previous_full_name.lower(): r for r in repos if r.previous_full_name}
    events = (
        (await db.execute(select(SbomDeployEventDB).order_by(SbomDeployEventDB.deployed_at)))
        .scalars()
        .all()
    )
    last_event: dict[str, SbomDeployEventDB] = {}
    for event in events:
        last_event[event.repository_full_name.lower()] = event

    rows: list[CoverageRow] = []
    for project in projects:
        repo_name = project.github_repo or ""
        key = repo_name.lower()
        renamed = by_previous.get(key)
        renamed_to = renamed.full_name if renamed and key not in by_name else None
        candidates = [last_event.get(key)]
        if renamed is not None:
            candidates.append(last_event.get(renamed.full_name.lower()))
        deploys = [e for e in candidates if e is not None]
        latest = max(deploys, key=lambda e: e.deployed_at, default=None)
        sbom_at = last_sbom.get(project.id)
        if latest is not None and latest.status == "missing":
            status = "missing"
        elif sbom_at is None:
            status = "never"
        else:
            status = "ok"
        rows.append(
            CoverageRow(
                project_id=project.id,
                project_name=project.name,
                github_repo=repo_name,
                repo_renamed_to=renamed_to,
                last_deploy_at=latest.deployed_at if latest else None,
                last_sbom_at=sbom_at,
                status=status,
            )
        )
    return rows
