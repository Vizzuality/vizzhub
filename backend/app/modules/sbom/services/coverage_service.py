"""Per-project SBOM coverage: which live repositories actually report SBOMs."""

from datetime import datetime
from typing import Literal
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
from app.modules.sbom.services.environments import (
    PLATFORM_COMPONENT,
    EnvironmentKind,
    classify_environment,
)


def _status(
    deploy: SbomDeployEventDB | None, sbom_at: datetime | None
) -> Literal["ok", "missing", "never"]:
    if deploy is not None and deploy.status == "missing":
        return "missing"
    return "never" if sbom_at is None else "ok"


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
    last_sbom: dict[tuple[UUID, EnvironmentKind], datetime] = {}
    sbom_rows = await db.execute(
        select(
            SbomDocumentProjectDB.project_id,
            SbomDocumentDB.environment,
            func.max(SbomDocumentDB.received_at),
        )
        .join(SbomDocumentDB, SbomDocumentDB.id == SbomDocumentProjectDB.document_id)
        .where(SbomDocumentDB.component != PLATFORM_COMPONENT)
        .group_by(SbomDocumentProjectDB.project_id, SbomDocumentDB.environment)
    )
    for project_id, environment, received_at in sbom_rows.tuples().all():
        kind = classify_environment(environment)
        if kind is not None:
            # Suffixed environments (production-eu, production-us) fold into one kind.
            current = last_sbom.get((project_id, kind))
            last_sbom[(project_id, kind)] = max(current or received_at, received_at)
    repos = (await db.execute(select(SbomRepositoryDB))).scalars().all()
    by_name = {r.full_name.lower(): r for r in repos}
    by_previous = {r.previous_full_name.lower(): r for r in repos if r.previous_full_name}
    events = (
        (await db.execute(select(SbomDeployEventDB).order_by(SbomDeployEventDB.deployed_at)))
        .scalars()
        .all()
    )
    last_event: dict[tuple[str, EnvironmentKind], SbomDeployEventDB] = {}
    for event in events:
        kind = classify_environment(event.environment)
        if kind is not None:
            last_event[(event.repository_full_name.lower(), kind)] = event

    def latest_deploy(names: list[str], kind: EnvironmentKind) -> SbomDeployEventDB | None:
        found = [e for n in names if (e := last_event.get((n, kind))) is not None]
        return max(found, key=lambda e: e.deployed_at, default=None)

    rows: list[CoverageRow] = []
    for project in projects:
        repo_name = project.github_repo or ""
        key = repo_name.lower()
        renamed = by_previous.get(key)
        renamed_to = renamed.full_name if renamed and key not in by_name else None
        names = [key] + ([renamed.full_name.lower()] if renamed is not None else [])
        prod_deploy = latest_deploy(names, "production")
        staging_deploy = latest_deploy(names, "staging")
        prod_sbom = last_sbom.get((project.id, "production"))
        staging_sbom = last_sbom.get((project.id, "staging"))
        staging_status: Literal["ok", "missing", "never"] | None = None
        if staging_deploy is not None or staging_sbom is not None:
            staging_status = _status(staging_deploy, staging_sbom)
        rows.append(
            CoverageRow(
                project_id=project.id,
                project_name=project.name,
                github_repo=repo_name,
                repo_renamed_to=renamed_to,
                last_deploy_at=prod_deploy.deployed_at if prod_deploy else None,
                last_sbom_at=prod_sbom,
                status=_status(prod_deploy, prod_sbom),
                staging_status=staging_status,
                staging_last_deploy_at=staging_deploy.deployed_at if staging_deploy else None,
                staging_last_sbom_at=staging_sbom,
            )
        )
    return rows
