"""Tests for the missing-SBOM deploy check and its worker job."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.notifications.models.slack import AlertDefinitionDB, MessageTemplateDB
from app.modules.sbom.models import SbomDocumentDB, SbomRepositoryDB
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
    db: AsyncSession, deployed_ago: timedelta, deployment_id: int = 1, now: datetime = NOW
) -> SbomDeployEventDB:
    event = SbomDeployEventDB(
        deployment_id=deployment_id,
        repository_id=REPO_ID,
        repository_full_name=REPO,
        environment="production",
        commit_sha=SHA,
        deployed_at=now - deployed_ago,
    )
    db.add(event)
    await db.flush()
    return event


async def _document(db: AsyncSession) -> None:
    if await db.get(SbomRepositoryDB, REPO_ID) is None:
        db.add(SbomRepositoryDB(repository_id=REPO_ID, full_name=REPO))
        await db.flush()
    db.add(
        SbomDocumentDB(
            repository_id=REPO_ID,
            component="api",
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
        )
    )
    await db.flush()


@pytest.mark.asyncio
async def test_marks_ok_when_sbom_exists(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session)
    await _document(db_session)
    event = await _event(db_session, timedelta(hours=1))
    assert await check_pending_deploys(db_session, NOW) == []
    assert event.status == "ok"


@pytest.mark.asyncio
async def test_marks_missing_after_grace(db_session: AsyncSession, default_program: str) -> None:
    project = await _project(db_session)
    event = await _event(db_session, timedelta(hours=1))
    missing = await check_pending_deploys(db_session, NOW)
    assert [m.event for m in missing] == [event]
    assert missing[0].project_names == [project.name]
    assert event.status == "missing"


@pytest.mark.asyncio
async def test_leaves_pending_inside_grace(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(minutes=10))
    assert await check_pending_deploys(db_session, NOW) == []
    assert event.status == "pending"


@pytest.mark.asyncio
async def test_ignores_events_older_than_lookback(
    db_session: AsyncSession, default_program: str
) -> None:
    await _project(db_session)
    event = await _event(db_session, timedelta(days=3))
    assert await check_pending_deploys(db_session, NOW) == []
    assert event.status == "pending"


@pytest.mark.asyncio
async def test_ignored_when_no_live_project(db_session: AsyncSession, default_program: str) -> None:
    await _project(db_session, ProjectStatus.FINISHED)
    event = await _event(db_session, timedelta(hours=1))
    assert await check_pending_deploys(db_session, NOW) == []
    assert event.status == "ignored"


async def _enable_alert(db: AsyncSession) -> AlertDefinitionDB:
    definition = AlertDefinitionDB(
        name="sbom_missing_on_deploy",
        description="d",
        category="security",
        channel_type="leadership",
        schedule="event",
        is_enabled=True,
    )
    db.add(definition)
    await db.flush()
    db.add(
        MessageTemplateDB(
            alert_definition_id=definition.id,
            template_type="initial",
            message_template="{repository}|{commit_short}|{project_name}|{coverage_url}",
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
    assert sent == []
    await db_session.refresh(event)
    assert event.status == "missing"
    assert event.notified_at is None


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
    assert sent == [("C123", f"acme/widget|{SHA[:7]}|{project.name}|{job.COVERAGE_URL}")]
    await db_session.refresh(event)
    assert event.notified_at is not None
