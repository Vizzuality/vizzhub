"""Tests for the missing-SBOM deploy check and its worker job."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.notifications.models.slack import (
    AlertDefinitionDB,
    MessageTemplateDB,
    ScheduledJobRunDB,
)
from app.modules.sbom.models import SbomCollectorComponentDB, SbomDocumentDB, SbomRepositoryDB
from app.modules.sbom.models.deploy_event import SbomDeployEventDB
from app.modules.sbom.services.deploy_check import check_pending_deploys
from app.worker import check_sbom_coverage as job

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
REPO = "acme/widget"
REPO_ID = 6600
SHA = "d" * 40
_counter = 0


async def _project(
    db: AsyncSession, status: ProjectStatus = ProjectStatus.LIVE, repo: str = REPO
) -> ProjectDB:
    global _counter
    _counter += 1
    project = ProjectDB(
        name=f"p{_counter}", code=f"SDC{_counter}", status=status.value, github_repo=repo
    )
    db.add(project)
    await db.flush()
    return project


async def _event(
    db: AsyncSession,
    deployed_ago: timedelta,
    deployment_id: int = 1,
    now: datetime = NOW,
    environment: str = "production",
) -> SbomDeployEventDB:
    event = SbomDeployEventDB(
        deployment_id=deployment_id,
        repository_id=REPO_ID,
        repository_full_name=REPO,
        environment=environment,
        commit_sha=SHA,
        deployed_at=now - deployed_ago,
    )
    db.add(event)
    await db.flush()
    return event


async def _document(
    db: AsyncSession,
    component: str = "api",
    expected: list[str] | None = None,
    fidelity: str = "exact",
) -> None:
    if await db.get(SbomRepositoryDB, REPO_ID) is None:
        db.add(SbomRepositoryDB(repository_id=REPO_ID, full_name=REPO))
        await db.flush()
    db.add(
        SbomDocumentDB(
            repository_id=REPO_ID,
            component=component,
            environment="production",
            image="ghcr.io/acme/widget:1",
            digest="sha256:" + "a" * 64,
            commit_sha=SHA,
            ref="refs/heads/main",
            workflow_run_url="https://github.com/acme/widget/actions/runs/1",
            spec_version="1.5",
            storage_key="k",
            size_bytes=1,
            component_count=0,
            counts_by_type={},
            licenses=[],
            expected_components=expected,
            fidelity=fidelity,
        )
    )
    await db.flush()


@pytest.mark.asyncio
async def test_marks_ok_when_sbom_exists(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session)
    await _document(db_session)
    event = await _event(db_session, timedelta(hours=1))
    assert (await check_pending_deploys(db_session, NOW)).missing == []
    assert event.status == "ok"


@pytest.mark.asyncio
async def test_platform_document_alone_does_not_cover_deploy(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    await _document(db_session, component="platform")
    event = await _event(db_session, timedelta(hours=1))
    missing = (await check_pending_deploys(db_session, NOW)).missing
    assert [m.event for m in missing] == [event]
    assert event.status == "missing"


@pytest.mark.asyncio
async def test_partial_upload_is_missing_with_failed_components(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    await _document(db_session, component="api", expected=["api", "client", "worker"])
    event = await _event(db_session, timedelta(hours=1))
    missing = (await check_pending_deploys(db_session, NOW)).missing
    assert [m.event for m in missing] == [event]
    assert event.status == "missing"
    assert event.missing_components == ["client", "worker"]


@pytest.mark.asyncio
async def test_rerun_filling_the_gap_flips_to_ok(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    await _document(db_session, component="api", expected=["api", "client"])
    event = await _event(db_session, timedelta(hours=1))
    await check_pending_deploys(db_session, NOW)
    assert event.status == "missing"

    await _document(db_session, component="client", expected=["api", "client"])
    await check_pending_deploys(db_session, NOW)
    assert event.status == "ok"
    assert event.missing_components is None


@pytest.mark.asyncio
async def test_marks_missing_after_grace(db_session: AsyncSession, default_program: str) -> None:
    project = await _project(db_session)
    event = await _event(db_session, timedelta(hours=1))
    missing = (await check_pending_deploys(db_session, NOW)).missing
    assert [m.event for m in missing] == [event]
    assert missing[0].project_names == [project.name]
    assert event.status == "missing"
    assert event.missing_components == []


@pytest.mark.asyncio
async def test_leaves_pending_inside_grace(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(minutes=10))
    assert (await check_pending_deploys(db_session, NOW)).missing == []
    assert event.status == "pending"


@pytest.mark.asyncio
async def test_pending_older_than_lookback_becomes_ignored(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    stale = await _event(db_session, timedelta(days=3))
    recent = await _event(db_session, timedelta(minutes=10), deployment_id=2)

    result = await check_pending_deploys(db_session, NOW)

    assert result.missing == [] and result.expired == 1
    await db_session.refresh(stale)
    await db_session.refresh(recent)
    assert stale.status == "ignored"
    assert recent.status == "pending"


@pytest.mark.asyncio
async def test_missing_flips_to_ok_when_sbom_arrives_late(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(hours=1))
    assert len((await check_pending_deploys(db_session, NOW)).missing) == 1
    assert event.status == "missing"

    second = await check_pending_deploys(db_session, NOW)
    assert second.missing == [] and event.status == "missing"

    await _document(db_session)
    third = await check_pending_deploys(db_session, NOW)
    assert third.missing == [] and third.checked == 1
    assert event.status == "ok"


@pytest.mark.asyncio
async def test_missing_older_than_lookback_is_not_rechecked(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(days=3))
    event.status = "missing"
    await db_session.flush()
    await _document(db_session)

    result = await check_pending_deploys(db_session, NOW)

    assert result.checked == 0
    assert event.status == "missing"


@pytest.mark.asyncio
async def test_ignored_when_no_live_project(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session, ProjectStatus.FINISHED)
    event = await _event(db_session, timedelta(hours=1))
    assert (await check_pending_deploys(db_session, NOW)).missing == []
    assert event.status == "ignored"


@pytest.mark.asyncio
async def test_staging_missing_is_not_notified(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _project(db_session)
    event = await _event(
        db_session, timedelta(hours=1), now=datetime.now(UTC), environment="staging"
    )
    await _enable_alert(db_session)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    result = await job.check_sbom_coverage({"db": db_session})

    assert result["alerts_sent"] == 0
    assert sent == []
    await db_session.refresh(event)
    assert event.status == "missing"
    assert event.notified_at is None


async def _enable_alert(db: AsyncSession, channel_id: str = "") -> AlertDefinitionDB:
    definition = AlertDefinitionDB(
        name="sbom_missing_on_deploy",
        description="d",
        category="security",
        channel_type="leadership",
        schedule="event",
        is_enabled=True,
        config_json={"recipient_slack_channel_id": channel_id},
    )
    db.add(definition)
    await db.flush()
    db.add(
        MessageTemplateDB(
            alert_definition_id=definition.id,
            template_type="initial",
            message_template=(
                "{repository}|{commit_short}|{project_name}|{missing_components}|{coverage_url}"
            ),
            is_active=True,
        )
    )
    await db.flush()
    return definition


def _patch_slack(monkeypatch: pytest.MonkeyPatch, sent: list[tuple[str, str]]) -> None:
    async def token(db: AsyncSession) -> str:
        return "xoxb-test"

    async def channel(db: AsyncSession) -> str:
        return "C123"

    async def send(bot_token: str, channel_id: str, message: str, **kw: Any) -> dict[str, Any]:
        sent.append((channel_id, message))
        return {"ok": True}

    monkeypatch.setattr(job, "get_slack_bot_token", token)
    monkeypatch.setattr(job, "get_slack_leadership_channel", channel)
    monkeypatch.setattr(job.SlackService, "send_message", send)


@pytest.mark.asyncio
async def test_worker_sends_nothing_when_alert_disabled(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(hours=1), now=datetime.now(UTC))
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    result = await job.check_sbom_coverage({"db": db_session})

    assert result["status"] == "completed"
    assert result["checked"] == 1
    assert sent == []
    await db_session.refresh(event)
    assert event.status == "missing"
    # Stamped, not queued: enabling the alert later must not send it.
    assert event.notified_at is not None

    await _enable_alert(db_session)
    result = await job.check_sbom_coverage({"db": db_session})
    assert result["alerts_sent"] == 0
    assert sent == []


@pytest.mark.asyncio
async def test_worker_notifies_leadership_when_enabled(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await _project(db_session)
    event = await _event(db_session, timedelta(hours=1), now=datetime.now(UTC))
    await _enable_alert(db_session)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    result = await job.check_sbom_coverage({"db": db_session})

    assert result["alerts_sent"] == 1
    assert sent == [
        ("C123", f"acme/widget|{SHA[:7]}|{project.name}|every component|{job.COVERAGE_URL}")
    ]
    await db_session.refresh(event)
    assert event.notified_at is not None


@pytest.mark.asyncio
async def test_worker_posts_to_configured_channel(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _project(db_session)
    await _event(db_session, timedelta(hours=1), now=datetime.now(UTC))
    await _enable_alert(db_session, channel_id="CVIZZHUB")
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    await job.check_sbom_coverage({"db": db_session})

    assert [channel for channel, _ in sent] == ["CVIZZHUB"]


async def _setup_missing(db: AsyncSession, count: int = 1) -> list[SbomDeployEventDB]:
    await _project(db)
    events = [
        await _event(db, timedelta(hours=1), deployment_id=i + 1, now=datetime.now(UTC))
        for i in range(count)
    ]
    await _enable_alert(db)
    return events


@pytest.mark.asyncio
async def test_worker_retries_failed_send_next_run(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (event,) = await _setup_missing(db_session)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    async def boom(*args: Any, **kw: Any) -> dict[str, Any]:
        raise RuntimeError("slack down")

    with monkeypatch.context() as m:
        m.setattr(job.SlackService, "send_message", boom)
        first = await job.check_sbom_coverage({"db": db_session})
    assert first["alerts_sent"] == 0
    await db_session.refresh(event)
    assert event.status == "missing" and event.notified_at is None

    second = await job.check_sbom_coverage({"db": db_session})
    assert second["alerts_sent"] == 1
    await db_session.refresh(event)
    assert event.notified_at is not None


@pytest.mark.asyncio
async def test_worker_one_failure_does_not_block_others(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await _setup_missing(db_session, count=2)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)
    calls = 0

    async def flaky(bot_token: str, channel_id: str, message: str, **kw: Any) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("slack down")
        sent.append((channel_id, message))
        return {"ok": True}

    monkeypatch.setattr(job.SlackService, "send_message", flaky)
    result = await job.check_sbom_coverage({"db": db_session})

    assert result["alerts_sent"] == 1 and len(sent) == 1
    for event in events:
        await db_session.refresh(event)
    assert sorted(e.notified_at is not None for e in events) == [False, True]


@pytest.mark.asyncio
async def test_worker_does_not_resend_notified(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _setup_missing(db_session)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    await job.check_sbom_coverage({"db": db_session})
    second = await job.check_sbom_coverage({"db": db_session})

    assert len(sent) == 1
    assert second["alerts_sent"] == 0


@pytest.mark.asyncio
async def test_worker_stores_checked_events_not_notified(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _project(db_session)
    await _document(db_session)
    now = datetime.now(UTC)
    await _event(db_session, timedelta(hours=1), deployment_id=1, now=now)
    other = await _event(db_session, timedelta(hours=1), deployment_id=2, now=now)
    other.commit_sha = "e" * 40
    await _enable_alert(db_session)
    sent: list[tuple[str, str]] = []
    _patch_slack(monkeypatch, sent)

    result = await job.check_sbom_coverage({"db": db_session})

    assert result["alerts_sent"] == 1
    job_run = await db_session.get(ScheduledJobRunDB, result["job_run_id"])
    assert job_run is not None
    assert job_run.projects_checked == 2
    assert job_run.alerts_sent == 1


async def _collector_event(
    db: AsyncSession, deployed_ago: timedelta, expected: list[str] | None = None
) -> SbomDeployEventDB:
    event = await _event(db, deployed_ago)
    event.collection_mode = "collector"
    event.expected_components = expected
    await db.flush()
    return event


@pytest.mark.asyncio
async def test_collector_event_stays_pending_inside_collector_grace(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _collector_event(db_session, timedelta(hours=2))
    result = await check_pending_deploys(db_session, NOW)
    assert result.missing == []
    assert event.status == "pending"


@pytest.mark.asyncio
async def test_collector_event_without_documents_is_missing_after_grace(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _collector_event(db_session, timedelta(hours=4))
    missing = (await check_pending_deploys(db_session, NOW)).missing
    assert [m.event for m in missing] == [event]
    assert event.status == "missing"


@pytest.mark.asyncio
async def test_collector_event_covered_by_approximated_document(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session)
    db_session.add(SbomCollectorComponentDB(project_id=project.id, name="api"))
    event = await _collector_event(db_session, timedelta(hours=4))
    await _document(db_session, "api", fidelity="approximated")
    result = await check_pending_deploys(db_session, NOW)
    assert result.missing == []
    assert event.status == "ok"


@pytest.mark.asyncio
async def test_collector_event_missing_configured_component(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session)
    db_session.add_all(
        [
            SbomCollectorComponentDB(project_id=project.id, name="api"),
            SbomCollectorComponentDB(project_id=project.id, name="worker"),
        ]
    )
    event = await _collector_event(db_session, timedelta(hours=4))
    await _document(db_session, "api", fidelity="rebuilt")
    await check_pending_deploys(db_session, NOW)
    assert event.status == "missing"
    assert event.missing_components == ["worker"]


@pytest.mark.asyncio
async def test_collector_event_with_declared_components_is_ok(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _collector_event(db_session, timedelta(hours=4), expected=["client"])
    await _document(db_session, "client", fidelity="rebuilt")
    await check_pending_deploys(db_session, NOW)
    assert event.status == "ok"
