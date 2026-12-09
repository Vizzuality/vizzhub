"""Read side of the POL09 check: findings with their effective status, and run status."""

from collections import Counter
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models.policy import SbomPolicyFindingDB, SbomPolicyProjectStatusDB
from app.modules.sbom.policy.exceptions_service import active_exceptions, list_exceptions
from app.modules.sbom.policy.status import (
    STATE_EXCEPTED,
    STATE_OVERDUE,
    STATUS_OPEN,
    STATUS_RESOLVED,
    EffectiveStatus,
    effective_status,
)
from app.modules.sbom.schemas import (
    PolicyFinding,
    PolicyProjectStatus,
    PolicyRunStatus,
    PolicyUncheckedProject,
    ProjectPolicy,
)
from app.modules.sbom.scope import sbom_project_scope

_COUNTED = frozenset({STATUS_OPEN, STATE_OVERDUE})


def _days_left(deadline_at: datetime, now: datetime) -> int:
    return (deadline_at.astimezone(UTC).date() - now.astimezone(UTC).date()).days


def _sort_key(finding: PolicyFinding) -> tuple[int, datetime, str]:
    rank = 0 if finding.status == STATE_OVERDUE else 2 if finding.status == STATUS_RESOLVED else 1
    return rank, finding.deadline_at, finding.subject


async def _findings(
    db: AsyncSession, query: Select[tuple[SbomPolicyFindingDB, str]], now: datetime
) -> list[PolicyFinding]:
    exceptions = await active_exceptions(db, now)
    out: list[PolicyFinding] = []
    for finding, project_name in (await db.execute(query)).tuples():
        exception = exceptions.get((finding.project_id, finding.rule, finding.subject))
        state = effective_status(finding, exception, now)
        out.append(
            PolicyFinding(
                id=finding.id,
                project_id=finding.project_id,
                project_name=project_name,
                rule=finding.rule,
                subject=finding.subject,
                detected_version=finding.detected_version,
                locations=finding.locations,
                source=finding.source,
                status=state,
                first_detected_at=finding.first_detected_at,
                deadline_at=finding.deadline_at,
                days_left=None
                if state == STATUS_RESOLVED
                else _days_left(finding.deadline_at, now),
                exception_id=exception.id if exception and state == STATE_EXCEPTED else None,
            )
        )
    return sorted(out, key=_sort_key)


def _base_query() -> Select[tuple[SbomPolicyFindingDB, str]]:
    return select(SbomPolicyFindingDB, ProjectDB.name).join(
        ProjectDB, ProjectDB.id == SbomPolicyFindingDB.project_id
    )


async def list_findings(
    db: AsyncSession,
    now: datetime,
    *,
    status: EffectiveStatus | None = None,
    rule: str | None = None,
    source: str | None = None,
    project_id: UUID | None = None,
) -> list[PolicyFinding]:
    """Findings of live projects; resolved ones only when asked for by ``status``."""
    query = _base_query().where(sbom_project_scope())
    if status == STATUS_RESOLVED:
        query = query.where(SbomPolicyFindingDB.status == STATUS_RESOLVED)
    else:
        query = query.where(SbomPolicyFindingDB.status != STATUS_RESOLVED)
    if rule is not None:
        query = query.where(SbomPolicyFindingDB.rule == rule)
    if source is not None:
        query = query.where(SbomPolicyFindingDB.source == source)
    if project_id is not None:
        query = query.where(SbomPolicyFindingDB.project_id == project_id)
    findings = await _findings(db, query, now)
    return findings if status is None else [f for f in findings if f.status == status]


def _status_out(row: SbomPolicyProjectStatusDB, project_name: str) -> PolicyProjectStatus:
    return PolicyProjectStatus(
        project_id=row.project_id,
        project_name=project_name,
        last_run_at=row.last_run_at,
        ok=row.ok,
        error=row.error,
        undetermined=row.undetermined,
    )


def _status_query() -> Select[tuple[SbomPolicyProjectStatusDB, str]]:
    return select(SbomPolicyProjectStatusDB, ProjectDB.name).join(
        ProjectDB, ProjectDB.id == SbomPolicyProjectStatusDB.project_id
    )


async def project_policy(db: AsyncSession, project: ProjectDB, now: datetime) -> ProjectPolicy:
    """Every finding of the project, resolved included (last), with its exceptions."""
    findings = await _findings(
        db, _base_query().where(SbomPolicyFindingDB.project_id == project.id), now
    )
    exceptions = await list_exceptions(db, now, project_id=project.id)
    status_row = (
        await db.execute(_status_query().where(SbomPolicyProjectStatusDB.project_id == project.id))
    ).one_or_none()
    status = _status_out(status_row[0], status_row[1]) if status_row is not None else None
    return ProjectPolicy(findings=findings, exceptions=exceptions, status=status)


async def run_status(db: AsyncSession) -> PolicyRunStatus:
    """Last time the job checked a live project, and the live projects whose check failed."""
    last_run_at = (
        await db.execute(
            select(func.max(SbomPolicyProjectStatusDB.last_run_at))
            .join(ProjectDB, ProjectDB.id == SbomPolicyProjectStatusDB.project_id)
            .where(sbom_project_scope())
        )
    ).scalar_one_or_none()
    failed = await db.execute(
        _status_query()
        .where(sbom_project_scope(), SbomPolicyProjectStatusDB.ok.is_(False))
        .order_by(ProjectDB.name)
    )
    return PolicyRunStatus(
        last_run_at=last_run_at,
        failed=[_status_out(row, name) for row, name in failed.tuples()],
        not_checked=await _not_checked(db),
    )


async def _not_checked(db: AsyncSession) -> list[PolicyUncheckedProject]:
    """Live projects the check has never covered: no repository linked, or not run yet."""
    rows = await db.execute(
        select(ProjectDB.id, ProjectDB.name, ProjectDB.github_repo)
        .outerjoin(SbomPolicyProjectStatusDB, SbomPolicyProjectStatusDB.project_id == ProjectDB.id)
        .where(sbom_project_scope(), SbomPolicyProjectStatusDB.project_id.is_(None))
        .order_by(ProjectDB.name)
    )
    return [
        PolicyUncheckedProject(
            project_id=project_id,
            project_name=name,
            reason="not_run" if repo else "no_repository",
        )
        for project_id, name, repo in rows.tuples()
    ]


async def checked_project_ids(db: AsyncSession) -> set[UUID]:
    """Projects whose last policy check ran without failing."""
    rows = await db.execute(
        select(SbomPolicyProjectStatusDB.project_id).where(SbomPolicyProjectStatusDB.ok.is_(True))
    )
    return set(rows.scalars())


async def open_findings_by_project(db: AsyncSession, now: datetime) -> Counter[UUID]:
    """Open findings per project without an active exception, overdue included."""
    exceptions = await active_exceptions(db, now)
    rows = await db.execute(
        select(SbomPolicyFindingDB).where(SbomPolicyFindingDB.status != STATUS_RESOLVED)
    )
    return Counter(
        finding.project_id
        for finding in rows.scalars()
        if effective_status(
            finding, exceptions.get((finding.project_id, finding.rule, finding.subject)), now
        )
        in _COUNTED
    )
