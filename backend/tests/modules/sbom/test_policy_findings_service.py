"""Reconciliation of POL09 violations into persistent findings."""

from datetime import UTC, date, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models.policy import (
    SbomPolicyExceptionDB,
    SbomPolicyFindingDB,
    SbomPolicyProjectStatusDB,
)
from app.modules.sbom.policy.evaluate import RULE_PROHIBITED, RULE_RUNTIME, Violation
from app.modules.sbom.policy.exceptions_service import active_exception, effective_status
from app.modules.sbom.policy.findings_service import (
    reconcile_project,
    record_project_status,
)

NOW = datetime(2026, 12, 8, 6, 30, tzinfo=UTC)
TODAY_MIDNIGHT = datetime(2026, 12, 8, tzinfo=UTC)


@pytest_asyncio.fixture
async def live_project(db_session: AsyncSession) -> ProjectDB:
    project = ProjectDB(
        name="policy", code="POL1", status=ProjectStatus.LIVE.value, github_repo="acme/widget"
    )
    db_session.add(project)
    await db_session.flush()
    return project


def _library(version: str = "4.2.0") -> Violation:
    return Violation(
        rule=RULE_PROHIBITED,
        subject="crypto-js",
        detected_version=version,
        locations=["package-lock.json"],
        source="repository",
        end_of_support=None,
        upcoming=False,
    )


def _runtime(eol: date, upcoming: bool) -> Violation:
    return Violation(
        rule=RULE_RUNTIME,
        subject="node",
        detected_version="18.20.0",
        locations=["Dockerfile"],
        source="deployed",
        end_of_support=eol,
        upcoming=upcoming,
    )


async def _finding(db: AsyncSession, project: ProjectDB, subject: str) -> SbomPolicyFindingDB:
    return (
        await db.execute(
            select(SbomPolicyFindingDB).where(
                SbomPolicyFindingDB.project_id == project.id,
                SbomPolicyFindingDB.subject == subject,
            )
        )
    ).scalar_one()


@pytest.mark.asyncio
async def test_new_violation_opens_with_30_day_deadline(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    changes = await reconcile_project(db_session, live_project.id, [_library()], NOW)

    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.status == "open"
    assert finding.first_detected_at == NOW
    assert finding.last_seen_at == NOW
    assert finding.effective_at == TODAY_MIDNIGHT
    assert finding.deadline_at == TODAY_MIDNIGHT + timedelta(days=30)
    assert finding.locations == ["package-lock.json"]
    assert finding.notified_state == "open"
    assert [(c.subject, c.new_state, c.deadline_at) for c in changes] == [
        ("crypto-js", "open", TODAY_MIDNIGHT + timedelta(days=30))
    ]
    assert changes[0].finding_id == finding.id
    assert changes[0].detected_version == "4.2.0"


@pytest.mark.asyncio
async def test_runtime_deadline_counts_from_end_of_support(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    eol = NOW.date() + timedelta(days=30)
    eol_midnight = datetime(eol.year, eol.month, eol.day, tzinfo=UTC)

    changes = await reconcile_project(
        db_session, live_project.id, [_runtime(eol, upcoming=True)], NOW
    )

    finding = await _finding(db_session, live_project, "node")
    assert finding.status == "upcoming"
    assert finding.effective_at == eol_midnight
    assert finding.deadline_at == eol_midnight + timedelta(days=90)
    assert [c.new_state for c in changes] == ["upcoming"]

    # The day before end of support it stays upcoming; on the day it opens.
    assert (
        await reconcile_project(
            db_session,
            live_project.id,
            [_runtime(eol, upcoming=True)],
            eol_midnight - timedelta(minutes=1),
        )
        == []
    )
    changes = await reconcile_project(
        db_session, live_project.id, [_runtime(eol, upcoming=True)], eol_midnight
    )
    await db_session.refresh(finding)
    assert finding.status == "open"
    assert finding.deadline_at == eol_midnight + timedelta(days=90)
    assert [c.new_state for c in changes] == ["open"]


@pytest.mark.asyncio
async def test_missing_violation_resolves(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    await reconcile_project(db_session, live_project.id, [_library()], NOW)
    later = NOW + timedelta(days=2)

    changes = await reconcile_project(db_session, live_project.id, [], later)

    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.status == "resolved"
    assert finding.resolved_at == later
    assert [c.new_state for c in changes] == ["resolved"]
    assert await reconcile_project(db_session, live_project.id, [], later) == []


@pytest.mark.asyncio
async def test_reopen_within_30_days_keeps_deadline(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    await reconcile_project(db_session, live_project.id, [_library()], NOW)
    resolved_on = NOW + timedelta(days=5)
    await reconcile_project(db_session, live_project.id, [], resolved_on)

    changes = await reconcile_project(
        db_session, live_project.id, [_library("4.2.1")], resolved_on + timedelta(days=30)
    )

    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.status == "open"
    assert finding.resolved_at is None
    assert finding.first_detected_at == NOW
    assert finding.effective_at == TODAY_MIDNIGHT
    assert finding.deadline_at == TODAY_MIDNIGHT + timedelta(days=30)
    assert finding.detected_version == "4.2.1"
    # The kept deadline passed meanwhile, so it comes back overdue.
    assert [c.new_state for c in changes] == ["overdue"]


@pytest.mark.asyncio
async def test_reopen_after_30_days_restarts_deadline(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    await reconcile_project(db_session, live_project.id, [_library()], NOW)
    resolved_on = NOW + timedelta(days=5)
    await reconcile_project(db_session, live_project.id, [], resolved_on)
    back_on = resolved_on + timedelta(days=30, seconds=1)

    changes = await reconcile_project(db_session, live_project.id, [_library()], back_on)

    finding = await _finding(db_session, live_project, "crypto-js")
    back_midnight = datetime(back_on.year, back_on.month, back_on.day, tzinfo=UTC)
    assert finding.status == "open"
    assert finding.resolved_at is None
    assert finding.first_detected_at == back_on
    assert finding.effective_at == back_midnight
    assert finding.deadline_at == back_midnight + timedelta(days=30)
    assert [c.new_state for c in changes] == ["open"]


@pytest.mark.asyncio
async def test_state_change_emitted_once(db_session: AsyncSession, live_project: ProjectDB) -> None:
    first = await reconcile_project(db_session, live_project.id, [_library()], NOW)
    second = await reconcile_project(
        db_session, live_project.id, [_library()], NOW + timedelta(days=1)
    )

    assert len(first) == 1
    assert second == []
    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.last_seen_at == NOW + timedelta(days=1)


@pytest.mark.asyncio
async def test_overdue_emits_change(db_session: AsyncSession, live_project: ProjectDB) -> None:
    await reconcile_project(db_session, live_project.id, [_library()], NOW)
    deadline = TODAY_MIDNIGHT + timedelta(days=30)

    assert await reconcile_project(db_session, live_project.id, [_library()], deadline) == []
    changes = await reconcile_project(
        db_session, live_project.id, [_library()], deadline + timedelta(seconds=1)
    )

    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.status == "open"
    assert finding.notified_state == "overdue"
    assert [(c.new_state, c.deadline_at) for c in changes] == [("overdue", deadline)]


@pytest.mark.asyncio
async def test_active_exception_requires_approved_and_unexpired(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    def exception(status: str, expires_at: datetime | None) -> SbomPolicyExceptionDB:
        return SbomPolicyExceptionDB(
            project_id=live_project.id,
            rule=RULE_PROHIBITED,
            subject="crypto-js",
            reason="r",
            compensating_measures="m",
            requested_at=NOW,
            status=status,
            expires_at=expires_at,
        )

    db_session.add_all(
        [
            exception("pending", NOW + timedelta(days=10)),
            exception("approved", NOW - timedelta(seconds=1)),
            exception("rejected", NOW + timedelta(days=10)),
        ]
    )
    await db_session.flush()
    assert (
        await active_exception(db_session, live_project.id, RULE_PROHIBITED, "crypto-js", NOW)
        is None
    )

    valid = exception("approved", NOW + timedelta(days=10))
    db_session.add(valid)
    await db_session.flush()
    found = await active_exception(db_session, live_project.id, RULE_PROHIBITED, "crypto-js", NOW)
    assert found is not None and found.id == valid.id
    assert (
        await active_exception(db_session, live_project.id, RULE_PROHIBITED, "other", NOW) is None
    )


@pytest.mark.asyncio
async def test_active_exception_emits_excepted_once_then_overdue_after_expiry(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    await reconcile_project(db_session, live_project.id, [_library()], NOW)
    db_session.add(
        SbomPolicyExceptionDB(
            project_id=live_project.id,
            rule=RULE_PROHIBITED,
            subject="crypto-js",
            reason="r",
            compensating_measures="m",
            requested_at=NOW,
            status="approved",
            expires_at=NOW + timedelta(days=40),
        )
    )
    await db_session.flush()

    excepted = await reconcile_project(
        db_session, live_project.id, [_library()], NOW + timedelta(days=1)
    )
    assert [c.new_state for c in excepted] == ["excepted"]
    # Past the deadline but still covered: no new transition.
    assert (
        await reconcile_project(db_session, live_project.id, [_library()], NOW + timedelta(days=35))
        == []
    )

    expired = await reconcile_project(
        db_session, live_project.id, [_library()], NOW + timedelta(days=41)
    )
    assert [c.new_state for c in expired] == ["overdue"]
    finding = await _finding(db_session, live_project, "crypto-js")
    assert finding.notified_state == "overdue"
    assert finding.deadline_at == TODAY_MIDNIGHT + timedelta(days=30)


def _stored(
    status: str, deadline_at: datetime, effective_at: datetime | None = None
) -> SbomPolicyFindingDB:
    if effective_at is None:
        effective_at = NOW + timedelta(days=1) if status == "upcoming" else NOW - timedelta(days=30)
    return SbomPolicyFindingDB(status=status, deadline_at=deadline_at, effective_at=effective_at)


def _waiver(status: str, expires_at: datetime | None) -> SbomPolicyExceptionDB:
    return SbomPolicyExceptionDB(status=status, expires_at=expires_at)


def test_effective_status_derives_overdue_and_excepted() -> None:
    past, future = NOW - timedelta(days=1), NOW + timedelta(days=1)

    assert effective_status(_stored("open", future), None, NOW) == "open"
    assert effective_status(_stored("open", past), None, NOW) == "overdue"
    assert effective_status(_stored("upcoming", future), None, NOW) == "upcoming"
    assert effective_status(_stored("open", past), _waiver("approved", future), NOW) == "excepted"
    assert effective_status(_stored("upcoming", future), _waiver("approved", future), NOW) == (
        "excepted"
    )
    assert effective_status(_stored("open", past), _waiver("approved", past), NOW) == "overdue"
    assert effective_status(_stored("open", past), _waiver("pending", None), NOW) == "overdue"
    assert effective_status(_stored("resolved", past), _waiver("approved", future), NOW) == (
        "resolved"
    )


def test_stored_upcoming_past_its_effective_date_reads_open_or_overdue() -> None:
    effective = NOW - timedelta(hours=1)
    far, past = NOW + timedelta(days=89), NOW - timedelta(days=1)
    assert effective_status(_stored("upcoming", far, effective), None, NOW) == "open"
    assert effective_status(_stored("upcoming", past, effective), None, NOW) == "overdue"


@pytest.mark.asyncio
async def test_record_project_status_upserts(
    db_session: AsyncSession, live_project: ProjectDB
) -> None:
    await record_project_status(
        db_session,
        live_project.id,
        ok=False,
        error="dependency graph unavailable (403)",
        undetermined=[],
        now=NOW,
    )
    later = NOW + timedelta(days=1)
    undetermined = [{"subject": "node", "looked_at": ["Dockerfile"]}]
    await record_project_status(
        db_session, live_project.id, ok=True, error=None, undetermined=undetermined, now=later
    )

    rows = (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalars().all()
    assert len(rows) == 1
    assert rows[0].ok is True
    assert rows[0].error is None
    assert rows[0].last_run_at == later
    assert rows[0].undetermined == undetermined
