"""Exceptions to the crypto policy: approved, time-boxed waivers for a finding."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.modules.sbom.models.policy import SbomPolicyExceptionDB, SbomPolicyFindingDB
from app.modules.sbom.policy.status import (
    EXCEPTION_APPROVED,
    EXCEPTION_PENDING,
    EXCEPTION_REJECTED,
    STATUS_RESOLVED,
    effective_status,
    is_active,
)
from app.modules.sbom.schemas import ExceptionDecision, ExceptionRequest, PolicyException

__all__ = [
    "MAX_EXCEPTION_DAYS",
    "ExceptionConflictError",
    "ExceptionNotFoundError",
    "FindingNotFoundError",
    "InvalidExpiryError",
    "active_exception",
    "active_exceptions",
    "decide_exception",
    "effective_status",
    "list_exceptions",
    "request_exception",
]

# POL09: an exception lasts at most six months from its approval.
MAX_EXCEPTION_DAYS = 183

type SubjectKey = tuple[UUID, str, str]


class FindingNotFoundError(Exception):
    pass


class ExceptionNotFoundError(Exception):
    pass


class ExceptionConflictError(Exception):
    pass


class InvalidExpiryError(ValueError):
    pass


def _active_clause(now: datetime) -> ColumnElement[bool]:
    return and_(
        SbomPolicyExceptionDB.status == EXCEPTION_APPROVED,
        SbomPolicyExceptionDB.expires_at > now,
    )


async def active_exception(
    db: AsyncSession, project_id: UUID, rule: str, subject: str, now: datetime
) -> SbomPolicyExceptionDB | None:
    return (
        (
            await db.execute(
                select(SbomPolicyExceptionDB)
                .where(
                    SbomPolicyExceptionDB.project_id == project_id,
                    SbomPolicyExceptionDB.rule == rule,
                    SbomPolicyExceptionDB.subject == subject,
                    _active_clause(now),
                )
                .order_by(SbomPolicyExceptionDB.expires_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )


async def active_exceptions(
    db: AsyncSession, now: datetime, project_id: UUID | None = None
) -> dict[SubjectKey, SbomPolicyExceptionDB]:
    """Active exceptions keyed by (project_id, rule, subject); the latest expiry wins."""
    query = select(SbomPolicyExceptionDB).where(_active_clause(now))
    if project_id is not None:
        query = query.where(SbomPolicyExceptionDB.project_id == project_id)
    by_key: dict[SubjectKey, SbomPolicyExceptionDB] = {}
    for row in (await db.execute(query.order_by(SbomPolicyExceptionDB.expires_at))).scalars():
        by_key[(row.project_id, row.rule, row.subject)] = row
    return by_key


async def request_exception(
    db: AsyncSession,
    project_id: UUID,
    payload: ExceptionRequest,
    requested_by_id: UUID,
    now: datetime,
) -> SbomPolicyExceptionDB:
    finding = (
        await db.execute(
            select(SbomPolicyFindingDB.id).where(
                SbomPolicyFindingDB.project_id == project_id,
                SbomPolicyFindingDB.rule == payload.rule,
                SbomPolicyFindingDB.subject == payload.subject,
                SbomPolicyFindingDB.status != STATUS_RESOLVED,
            )
        )
    ).scalar_one_or_none()
    if finding is None:
        raise FindingNotFoundError

    blocking = (
        await db.execute(
            select(SbomPolicyExceptionDB.id)
            .where(
                SbomPolicyExceptionDB.project_id == project_id,
                SbomPolicyExceptionDB.rule == payload.rule,
                SbomPolicyExceptionDB.subject == payload.subject,
                or_(SbomPolicyExceptionDB.status == EXCEPTION_PENDING, _active_clause(now)),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if blocking is not None:
        raise ExceptionConflictError

    exception = SbomPolicyExceptionDB(
        project_id=project_id,
        rule=payload.rule,
        subject=payload.subject,
        reason=payload.reason,
        compensating_measures=payload.compensating_measures,
        requested_by_id=requested_by_id,
        requested_at=now,
        status=EXCEPTION_PENDING,
    )
    db.add(exception)
    await db.flush()
    return exception


def _checked_expiry(expires_at: datetime | None, now: datetime) -> datetime:
    if expires_at is None:
        raise InvalidExpiryError("expires_at is required to approve an exception")
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        raise InvalidExpiryError("expires_at must be in the future")
    if expires_at > now + timedelta(days=MAX_EXCEPTION_DAYS):
        raise InvalidExpiryError(f"expires_at must be at most {MAX_EXCEPTION_DAYS} days ahead")
    return expires_at


async def decide_exception(
    db: AsyncSession,
    exception_id: UUID,
    *,
    approve: bool,
    decision: ExceptionDecision,
    decided_by_id: UUID,
    now: datetime,
) -> SbomPolicyExceptionDB:
    exception = (
        await db.execute(
            select(SbomPolicyExceptionDB)
            .where(SbomPolicyExceptionDB.id == exception_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if exception is None:
        raise ExceptionNotFoundError
    if exception.status != EXCEPTION_PENDING:
        raise ExceptionConflictError

    exception.expires_at = _checked_expiry(decision.expires_at, now) if approve else None
    exception.status = EXCEPTION_APPROVED if approve else EXCEPTION_REJECTED
    exception.decided_by_id = decided_by_id
    exception.decided_at = now
    exception.decision_note = decision.note or None
    await db.flush()
    return exception


async def list_exceptions(
    db: AsyncSession,
    now: datetime,
    *,
    project_id: UUID | None = None,
    exception_id: UUID | None = None,
    active: bool | None = None,
) -> list[PolicyException]:
    """Exceptions newest first. ``active`` true keeps approved unexpired ones, false the rest."""
    requested_by = aliased(UserDB)
    decided_by = aliased(UserDB)
    query = (
        select(
            SbomPolicyExceptionDB,
            ProjectDB.name,
            user_display_name_expr(requested_by),
            user_display_name_expr(decided_by),
        )
        .join(ProjectDB, ProjectDB.id == SbomPolicyExceptionDB.project_id)
        .outerjoin(requested_by, requested_by.id == SbomPolicyExceptionDB.requested_by_id)
        .outerjoin(decided_by, decided_by.id == SbomPolicyExceptionDB.decided_by_id)
        .order_by(SbomPolicyExceptionDB.requested_at.desc(), SbomPolicyExceptionDB.id)
    )
    if project_id is not None:
        query = query.where(SbomPolicyExceptionDB.project_id == project_id)
    if exception_id is not None:
        query = query.where(SbomPolicyExceptionDB.id == exception_id)
    if active is True:
        query = query.where(_active_clause(now))
    elif active is False:
        query = query.where(
            or_(
                SbomPolicyExceptionDB.status != EXCEPTION_APPROVED,
                SbomPolicyExceptionDB.expires_at <= now,
            )
        )

    return [
        PolicyException(
            id=row.id,
            project_id=row.project_id,
            project_name=project_name,
            rule=row.rule,
            subject=row.subject,
            reason=row.reason,
            compensating_measures=row.compensating_measures,
            requested_by_id=row.requested_by_id,
            requested_by_name=requested_by_name,
            requested_at=row.requested_at,
            status=row.status,
            decided_by_id=row.decided_by_id,
            decided_by_name=decided_by_name,
            decided_at=row.decided_at,
            decision_note=row.decision_note,
            expires_at=row.expires_at,
            active=is_active(row, now),
        )
        for row, project_name, requested_by_name, decided_by_name in (
            await db.execute(query)
        ).tuples()
    ]
