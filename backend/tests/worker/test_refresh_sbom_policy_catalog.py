"""Daily POL09 catalog refresh job."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models.slack import ScheduledJobRunDB
from app.modules.notifications.public import AlertDefinitionDB, MessageTemplateDB
from app.modules.sbom.models.policy_catalog import SbomPolicyCandidateDB
from app.modules.sbom.policy.window_refresh import WindowRefreshResult
from app.worker import refresh_sbom_policy_catalog as job
from app.worker.settings import WorkerSettings


def _candidate(name: str, ecosystem: str = "npm") -> SbomPolicyCandidateDB:
    now = datetime.now(UTC)
    return SbomPolicyCandidateDB(
        ecosystem=ecosystem,
        name=name,
        display_name=name,
        signals=[],
        evidence=[],
        projects=[],
        status="pending",
        first_seen_at=now,
        last_seen_at=now,
    )


async def _alert(db: AsyncSession, enabled: bool = True, channel_id: str = "") -> None:
    definition = AlertDefinitionDB(
        name="sbom_policy_candidate",
        description="d",
        category="security",
        channel_type="leadership",
        schedule="daily",
        is_enabled=enabled,
        config_json={"recipient_slack_channel_id": channel_id},
    )
    db.add(definition)
    await db.flush()
    db.add(
        MessageTemplateDB(
            alert_definition_id=definition.id,
            template_type="initial",
            message_template=":mag: SBOM policy: {summary} <{catalog_url}|Review>",
            is_active=True,
        )
    )
    await db.commit()


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    candidates: list[SbomPolicyCandidateDB] | Exception,
    windows: WindowRefreshResult | Exception | None = None,
    channel: str | None = "CLEAD",
    slack_response: dict[str, Any] | None = None,
) -> list[tuple[str, str]]:
    calls: dict[str, int] = {"windows": 0, "candidates": 0}
    sent: list[tuple[str, str]] = []

    async def fake_windows(
        db: AsyncSession, client: httpx.AsyncClient, now: datetime
    ) -> WindowRefreshResult:
        calls["windows"] += 1
        if isinstance(windows, Exception):
            raise windows
        return windows or WindowRefreshResult(added=1, changed=2)

    async def fake_candidates(
        db: AsyncSession, client: httpx.AsyncClient, now: datetime
    ) -> list[SbomPolicyCandidateDB]:
        calls["candidates"] += 1
        if isinstance(candidates, Exception):
            raise candidates
        return candidates

    async def bot_token(db: AsyncSession) -> str:
        return "xoxb-test"

    async def leadership(db: AsyncSession) -> str | None:
        return channel

    async def send(bot_token: str, channel_id: str, message: str, **kw: Any) -> dict[str, Any]:
        sent.append((channel_id, message))
        return slack_response or {"ok": True}

    monkeypatch.setattr(job, "refresh_support_windows", fake_windows)
    monkeypatch.setattr(job, "detect_candidates", fake_candidates)
    monkeypatch.setattr(job, "get_slack_bot_token", bot_token)
    monkeypatch.setattr(job, "get_slack_leadership_channel", leadership)
    monkeypatch.setattr(job.SlackService, "send_message", send)
    sent.append(("calls", calls))  # type: ignore[arg-type]
    return sent


async def _job_run(db: AsyncSession) -> ScheduledJobRunDB:
    db.expire_all()
    return (
        await db.execute(
            select(ScheduledJobRunDB).where(ScheduledJobRunDB.job_name == job.JOB_NAME)
        )
    ).scalar_one()


@pytest.mark.asyncio
async def test_job_runs_both_steps_when_one_fails(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sent = _patch(monkeypatch, [_candidate("crypto-js")], windows=RuntimeError("boom"))
    calls = sent.pop(0)[1]
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["status"] == "error"
    assert result["error"] == "windows: RuntimeError"
    assert calls == {"windows": 1, "candidates": 1}
    assert result["windows_added"] == 0
    assert result["new_candidates"] == 1
    assert len(sent) == 1
    assert "sbom_catalog_refresh_failed" in caplog.text
    run = await _job_run(db_session)
    assert (run.status, run.error_message, run.alerts_sent) == (
        "error",
        "windows: RuntimeError",
        1,
    )
    assert run.completed_at is not None


@pytest.mark.asyncio
async def test_job_survives_candidate_failure(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sent = _patch(monkeypatch, RuntimeError("boom"))
    sent.pop(0)
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["status"] == "error"
    assert result["windows_added"] == 1
    assert result["windows_changed"] == 2
    assert result["new_candidates"] == 0
    assert sent == []
    assert "sbom_catalog_refresh_failed" in caplog.text
    run = await _job_run(db_session)
    assert (run.status, run.error_message) == ("error", "candidates: RuntimeError")


@pytest.mark.asyncio
async def test_failed_components_are_recorded_on_a_completed_run(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    windows = WindowRefreshResult(added=1, failed_components=["alpine", "debian"])
    sent = _patch(monkeypatch, [], windows=windows)
    sent.pop(0)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["status"] == "completed"
    assert result["failed_components"] == ["alpine", "debian"]
    run = await _job_run(db_session)
    assert (run.status, run.error_message) == (
        "completed",
        "windows: alpine failed, debian failed",
    )


@pytest.mark.asyncio
async def test_clean_run_has_no_error_message(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _patch(monkeypatch, [])
    sent.pop(0)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["status"] == "completed"
    run = await _job_run(db_session)
    assert (run.status, run.error_message) == ("completed", None)


@pytest.mark.asyncio
async def test_slack_rejection_logs_and_counts_nothing(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sent = _patch(
        monkeypatch, [_candidate("crypto-js")], slack_response={"ok": False, "error": "nope"}
    )
    sent.pop(0)
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["alerts_sent"] == 0
    assert len(sent) == 1
    assert "alert_send_failed" in caplog.text
    assert (await _job_run(db_session)).alerts_sent == 0


@pytest.mark.asyncio
async def test_job_posts_one_message_for_new_candidates(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _patch(monkeypatch, [_candidate("crypto-js"), _candidate("pycrypto", "pypi")])
    sent.pop(0)
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["alerts_sent"] == 1
    assert len(sent) == 1
    channel, text = sent[0]
    assert channel == "CLEAD"
    assert "2 new prohibited-library candidate(s)" in text
    assert "crypto-js (npm)" in text and "pycrypto (pypi)" in text
    assert "/sbom/compliance/candidates" in text


@pytest.mark.asyncio
async def test_job_posts_to_the_channel_picked_in_the_admin(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _patch(monkeypatch, [_candidate("crypto-js")])
    sent.pop(0)
    await _alert(db_session, channel_id="CPICKED")

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["alerts_sent"] == 1
    assert [channel for channel, _ in sent] == ["CPICKED"]


@pytest.mark.asyncio
async def test_summary_lists_at_most_ten_names() -> None:
    summary = job.summarize_candidates([_candidate(f"pkg{i}") for i in range(13)])
    assert summary.startswith("13 new prohibited-library candidate(s): ")
    assert "pkg9 (npm)" in summary and "pkg10" not in summary
    assert summary.endswith("and 3 more")


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["disabled", "no_candidates", "no_channel"])
async def test_job_stays_silent(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    sent = _patch(
        monkeypatch,
        [] if case == "no_candidates" else [_candidate("crypto-js")],
        channel=None if case == "no_channel" else "CLEAD",
    )
    sent.pop(0)
    await _alert(db_session, enabled=case != "disabled")

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["alerts_sent"] == 0
    assert sent == []


def test_job_is_scheduled() -> None:
    assert job.refresh_sbom_policy_catalog in WorkerSettings.functions
    crons = [c for c in WorkerSettings.cron_jobs if c.coroutine is job.refresh_sbom_policy_catalog]
    assert len(crons) == 1
    assert crons[0].hour == 6 and crons[0].minute == 0

    from app.modules.notifications.api.scheduled_jobs import SCHEDULED_JOBS

    assert SCHEDULED_JOBS["refresh_sbom_policy_catalog"]["schedule"] == "Daily 06:00 UTC"
