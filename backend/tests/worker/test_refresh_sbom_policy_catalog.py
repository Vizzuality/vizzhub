"""Daily POL09 catalog refresh job."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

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


async def _alert(db: AsyncSession, enabled: bool = True) -> None:
    definition = AlertDefinitionDB(
        name="sbom_policy_candidate",
        description="d",
        category="security",
        channel_type="leadership",
        schedule="daily",
        is_enabled=enabled,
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
        return {"ok": True}

    monkeypatch.setattr(job, "refresh_support_windows", fake_windows)
    monkeypatch.setattr(job, "detect_candidates", fake_candidates)
    monkeypatch.setattr(job, "get_slack_bot_token", bot_token)
    monkeypatch.setattr(job, "get_slack_leadership_channel", leadership)
    monkeypatch.setattr(job.SlackService, "send_message", send)
    sent.append(("calls", calls))  # type: ignore[arg-type]
    return sent


@pytest.mark.asyncio
async def test_job_runs_both_steps_when_one_fails(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _patch(monkeypatch, [_candidate("crypto-js")], windows=RuntimeError("boom"))
    calls = sent.pop(0)[1]
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["status"] == "completed"
    assert calls == {"windows": 1, "candidates": 1}
    assert result["windows_added"] == 0
    assert result["new_candidates"] == 1
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_job_survives_candidate_failure(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _patch(monkeypatch, RuntimeError("boom"))
    sent.pop(0)
    await _alert(db_session)

    result = await job.refresh_sbom_policy_catalog({"db": db_session})

    assert result["windows_added"] == 1
    assert result["windows_changed"] == 2
    assert result["new_candidates"] == 0
    assert sent == []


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
