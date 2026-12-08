"""Reconcile evaluated violations into persistent POL09 findings.

Dates from the policy (effective date, deadline) are stored as UTC midnight of that
day, so a finding opens at 00:00 UTC on its effective date and is overdue from the
first instant after 00:00 UTC on its deadline date.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy import SbomPolicyFindingDB, SbomPolicyProjectStatusDB
from app.modules.sbom.policy.evaluate import Violation, deadline_for, effective_date
from app.modules.sbom.policy.exceptions_service import active_exceptions
from app.modules.sbom.policy.status import (
    STATUS_OPEN,
    STATUS_RESOLVED,
    STATUS_UPCOMING,
    EffectiveStatus,
    effective_status,
)

# A finding that comes back within this window keeps its original deadline, so
# briefly removing and re-adding a dependency cannot restart the clock.
REOPEN_WINDOW = timedelta(days=30)


@dataclass(frozen=True)
class StateChange:
    finding_id: UUID
    rule: str
    subject: str
    detected_version: str | None
    new_state: EffectiveStatus
    deadline_at: datetime


def _midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _start_clock(finding: SbomPolicyFindingDB, violation: Violation, now: datetime) -> None:
    effective = effective_date(violation, now.astimezone(UTC).date())
    finding.first_detected_at = now
    finding.effective_at = _midnight(effective)
    finding.deadline_at = _midnight(deadline_for(violation.rule, effective))


def _observe(finding: SbomPolicyFindingDB, violation: Violation, now: datetime) -> None:
    finding.detected_version = violation.detected_version
    finding.locations = list(violation.locations)
    finding.source = violation.source
    finding.last_seen_at = now


async def _project_findings(db: AsyncSession, project_id: UUID) -> list[SbomPolicyFindingDB]:
    rows = await db.execute(
        select(SbomPolicyFindingDB).where(SbomPolicyFindingDB.project_id == project_id)
    )
    return list(rows.scalars())


async def advance_notification_states(
    db: AsyncSession, project_id: UUID, now: datetime
) -> list[StateChange]:
    """Return the project's unnotified transitions and mark them as notified.

    Needs no check of the repository: time alone moves a finding from upcoming to open
    and to overdue, and an exception to its expiry, so a project whose check failed
    still advances. An active exception is a state of its own ("excepted").
    """
    findings = await _project_findings(db, project_id)
    exceptions = await active_exceptions(db, now, project_id)
    changes: list[StateChange] = []
    for finding in sorted(findings, key=lambda f: (f.subject, f.rule)):
        exception = exceptions.get((project_id, finding.rule, finding.subject))
        state = effective_status(finding, exception, now)
        if state == finding.notified_state:
            continue
        finding.notified_state = state
        changes.append(
            StateChange(
                finding_id=finding.id,
                rule=finding.rule,
                subject=finding.subject,
                detected_version=finding.detected_version,
                new_state=state,
                deadline_at=finding.deadline_at,
            )
        )
    await db.flush()
    return changes


async def reconcile_project(
    db: AsyncSession, project_id: UUID, violations: list[Violation], now: datetime
) -> list[StateChange]:
    """Upsert findings from this run's violations and return the unnotified transitions.

    Only a successful check reconciles: findings absent from ``violations`` resolve.
    """
    findings = {(f.rule, f.subject): f for f in await _project_findings(db, project_id)}

    seen: set[tuple[str, str]] = set()
    for violation in violations:
        key = (violation.rule, violation.subject)
        seen.add(key)
        finding = findings.get(key)
        if finding is None:
            finding = SbomPolicyFindingDB(
                project_id=project_id, rule=violation.rule, subject=violation.subject
            )
            _start_clock(finding, violation, now)
            db.add(finding)
            findings[key] = finding
        elif finding.status == STATUS_RESOLVED:
            if finding.resolved_at is None or now - finding.resolved_at > REOPEN_WINDOW:
                _start_clock(finding, violation, now)
            finding.resolved_at = None
        _observe(finding, violation, now)
        finding.status = STATUS_UPCOMING if now < finding.effective_at else STATUS_OPEN

    for key, finding in findings.items():
        if key not in seen and finding.status != STATUS_RESOLVED:
            finding.status = STATUS_RESOLVED
            finding.resolved_at = now

    await db.flush()
    return await advance_notification_states(db, project_id, now)


async def record_project_status(
    db: AsyncSession,
    project_id: UUID,
    *,
    ok: bool,
    error: str | None,
    undetermined: list[dict[str, Any]],
    now: datetime,
) -> None:
    values = {"last_run_at": now, "ok": ok, "error": error, "undetermined": undetermined}
    await db.execute(
        insert(SbomPolicyProjectStatusDB)
        .values(project_id=project_id, **values)
        .on_conflict_do_update(index_elements=["project_id"], set_=values)
    )
