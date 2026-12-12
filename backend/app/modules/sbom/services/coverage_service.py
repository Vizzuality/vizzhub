"""Per-project SBOM coverage: which live repositories actually report SBOMs."""

from collections import Counter
from datetime import UTC, datetime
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
from app.modules.sbom.policy.read_service import checked_project_ids, open_findings_by_project
from app.modules.sbom.schemas import CoverageRow, Fidelity
from app.modules.sbom.scope import sbom_project_scope
from app.modules.sbom.services.environments import (
    PLATFORM_COMPONENT,
    EnvironmentKind,
    classify_environment,
    environment_kind_clause,
)


def _status(
    deploy: SbomDeployEventDB | None, sbom_at: datetime | None
) -> Literal["ok", "missing", "never"]:
    if deploy is not None and deploy.status == "missing":
        return "missing"
    return "never" if sbom_at is None else "ok"


async def _load_projects(db: AsyncSession) -> list[ProjectDB]:
    result = await db.execute(
        select(ProjectDB)
        .where(sbom_project_scope(), ProjectDB.github_repo.is_not(None))
        .order_by(ProjectDB.name)
    )
    return list(result.scalars().all())


async def _load_last_sbom(db: AsyncSession) -> dict[tuple[UUID, EnvironmentKind], datetime]:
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
    return last_sbom


# Least exact last: the coverage row reports the worst fidelity among current documents.
_FIDELITY_RANK: dict[str, int] = {"exact": 0, "rebuilt": 1, "approximated": 2}


async def _load_fidelity(db: AsyncSession) -> dict[UUID, Fidelity]:
    rows = await db.execute(
        select(SbomDocumentProjectDB.project_id, SbomDocumentDB.fidelity)
        .join(SbomDocumentDB, SbomDocumentDB.id == SbomDocumentProjectDB.document_id)
        .where(
            SbomDocumentProjectDB.is_current.is_(True),
            SbomDocumentDB.component != PLATFORM_COMPONENT,
            environment_kind_clause(SbomDocumentDB.environment, "production"),
        )
    )
    worst: dict[UUID, Fidelity] = {}
    for project_id, fidelity in rows.tuples().all():
        current = worst.get(project_id)
        if current is None or _FIDELITY_RANK[fidelity] > _FIDELITY_RANK[current]:
            worst[project_id] = fidelity
    return worst


async def _load_last_events(
    db: AsyncSession,
) -> dict[tuple[str, EnvironmentKind], SbomDeployEventDB]:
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
    return last_event


def _latest_deploy(
    last_event: dict[tuple[str, EnvironmentKind], SbomDeployEventDB],
    names: list[str],
    kind: EnvironmentKind,
) -> SbomDeployEventDB | None:
    found = [e for n in names if (e := last_event.get((n, kind))) is not None]
    return max(found, key=lambda e: e.deployed_at, default=None)


def _staging_status(
    deploy: SbomDeployEventDB | None, sbom_at: datetime | None
) -> Literal["ok", "missing", "never"] | None:
    if deploy is None and sbom_at is None:
        return None
    return _status(deploy, sbom_at)


def _policy_scope(
    checked: bool, has_production_sbom: bool
) -> Literal["deployed", "repository"] | None:
    # The check reads the current production documents; without them it sees only the repo.
    if not checked:
        return None
    return "deployed" if has_production_sbom else "repository"


def _build_row(
    project: ProjectDB,
    by_name: dict[str, SbomRepositoryDB],
    by_previous: dict[str, SbomRepositoryDB],
    last_sbom: dict[tuple[UUID, EnvironmentKind], datetime],
    last_event: dict[tuple[str, EnvironmentKind], SbomDeployEventDB],
    fidelity: dict[UUID, Fidelity],
    open_findings: Counter[UUID],
    checked: set[UUID],
) -> CoverageRow:
    repo_name = project.github_repo or ""
    key = repo_name.lower()
    renamed = by_previous.get(key)
    renamed_to = renamed.full_name if renamed and key not in by_name else None
    names = [key] + ([renamed.full_name.lower()] if renamed is not None else [])
    prod_deploy = _latest_deploy(last_event, names, "production")
    staging_deploy = _latest_deploy(last_event, names, "staging")
    prod_sbom = last_sbom.get((project.id, "production"))
    staging_sbom = last_sbom.get((project.id, "staging"))
    return CoverageRow(
        project_id=project.id,
        project_name=project.name,
        github_repo=repo_name,
        repo_renamed_to=renamed_to,
        last_deploy_at=prod_deploy.deployed_at if prod_deploy else None,
        last_sbom_at=prod_sbom,
        status=_status(prod_deploy, prod_sbom),
        staging_status=_staging_status(staging_deploy, staging_sbom),
        staging_last_deploy_at=staging_deploy.deployed_at if staging_deploy else None,
        staging_last_sbom_at=staging_sbom,
        fidelity=fidelity.get(project.id),
        open_findings=open_findings[project.id],
        policy_checked=project.id in checked,
        policy_scope=_policy_scope(project.id in checked, project.id in fidelity),
    )


async def get_coverage(db: AsyncSession) -> list[CoverageRow]:
    projects = await _load_projects(db)
    last_sbom = await _load_last_sbom(db)
    repos = (await db.execute(select(SbomRepositoryDB))).scalars().all()
    by_name = {r.full_name.lower(): r for r in repos}
    by_previous = {r.previous_full_name.lower(): r for r in repos if r.previous_full_name}
    last_event = await _load_last_events(db)
    fidelity = await _load_fidelity(db)
    open_findings = await open_findings_by_project(db, datetime.now(UTC))
    checked = await checked_project_ids(db)
    return [
        _build_row(p, by_name, by_previous, last_sbom, last_event, fidelity, open_findings, checked)
        for p in projects
    ]
