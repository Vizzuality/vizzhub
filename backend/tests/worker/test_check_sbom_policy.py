"""Daily POL09 policy check job."""

import ast
import inspect
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
import structlog
import structlog.testing
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.notifications.public import AlertDefinitionDB, AlertSilenceDB, MessageTemplateDB
from app.modules.sbom.models.policy import (
    SbomPolicyExceptionDB,
    SbomPolicyFindingDB,
    SbomPolicyProjectStatusDB,
)
from app.modules.sbom.models.policy_catalog import (
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog_seed import seed_catalog_rows
from app.modules.sbom.policy.evaluate import RULE_PROHIBITED, RULE_RUNTIME, Observation
from app.modules.sbom.policy.github_source import RepositoryCheckError, RepositoryRateLimitedError
from app.worker import check_sbom_policy as job

CRYPTO_JS = Observation("package", "npm", "crypto-js", "4.2.0", "package-lock.json", "repository")
PYCRYPTO = Observation("package", "pypi", "pycrypto", "2.6.1", "uv.lock", "repository")


@pytest_asyncio.fixture
async def live_project(db_session: AsyncSession, default_program: str) -> ProjectDB:
    project = ProjectDB(
        name="policy",
        code="POL2",
        status=ProjectStatus.LIVE.value,
        github_repo="acme/widget",
        slack_channel_id="CPROJ",
    )
    db_session.add(project)
    libraries, windows = seed_catalog_rows()
    db_session.add_all(
        [SbomPolicyProhibitedLibraryDB(**row) for row in libraries]
        + [SbomPolicySupportWindowDB(**row) for row in windows]
    )
    await db_session.commit()
    return project


def _patch_tokens(monkeypatch: pytest.MonkeyPatch, github: str | None = "ghp-test") -> None:
    async def get_token(db: AsyncSession, provider: str) -> str | None:
        return github if provider == "github" else None

    async def bot_token(db: AsyncSession) -> str:
        return "xoxb-test"

    async def leadership(db: AsyncSession) -> str:
        return "CLEAD"

    monkeypatch.setattr(job.IntegrationTokenService, "get_token", get_token)
    monkeypatch.setattr(job, "get_slack_bot_token", bot_token)
    monkeypatch.setattr(job, "get_slack_leadership_channel", leadership)


def _patch_repository(
    monkeypatch: pytest.MonkeyPatch,
    observations: list[Observation] | None = None,
    error: str | None = None,
) -> None:
    async def fake(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        assert token == "ghp-test"
        assert repo == "acme/widget"
        if error is not None:
            raise RepositoryCheckError(error)
        return list(observations or []), [{"subject": "python", "looked_at": ["Dockerfile"]}]

    monkeypatch.setattr(job, "repository_observations", fake)


def _patch_slack(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []

    async def send(bot_token: str, channel_id: str, message: str, **kw: Any) -> dict[str, Any]:
        sent.append((channel_id, message))
        return {"ok": True}

    monkeypatch.setattr(job.SlackService, "send_message", send)
    return sent


async def _alert(db: AsyncSession, enabled: bool = True) -> AlertDefinitionDB:
    definition = AlertDefinitionDB(
        name="sbom_policy_finding",
        description="d",
        category="security",
        channel_type="project",
        schedule="daily",
        is_enabled=enabled,
    )
    db.add(definition)
    await db.flush()
    db.add(
        MessageTemplateDB(
            alert_definition_id=definition.id,
            template_type="initial",
            message_template="{project_name}|{summary}|{policy_url}",
            is_active=True,
        )
    )
    await db.commit()
    return definition


async def _findings(db: AsyncSession) -> list[SbomPolicyFindingDB]:
    db.expire_all()
    return list((await db.execute(select(SbomPolicyFindingDB))).scalars().all())


@pytest.mark.asyncio
async def test_job_repository_error_keeps_findings_and_records_status(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add(
        SbomPolicyFindingDB(
            project_id=live_project.id,
            rule=RULE_PROHIBITED,
            subject="crypto-js",
            detected_version="4.2.0",
            locations=["package-lock.json"],
            source="repository",
            status="open",
            first_detected_at=now - timedelta(days=3),
            effective_at=now - timedelta(days=3),
            deadline_at=now + timedelta(days=27),
            last_seen_at=now - timedelta(days=1),
            notified_state="open",
        )
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, error="dependency graph unavailable (403)")
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    result = await job.check_sbom_policy({"db": db_session})

    assert result["status"] == "completed"
    assert result["projects_failed"] == 1
    findings = await _findings(db_session)
    assert [(f.subject, f.status) for f in findings] == [("crypto-js", "open")]
    status = (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalar_one()
    assert status.ok is False
    assert "403" in (status.error or "")
    assert sent == []


@pytest.mark.asyncio
async def test_job_notifies_project_channel_and_leadership_for_overdue(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    deadline = now - timedelta(days=1)
    db_session.add(
        SbomPolicyFindingDB(
            project_id=live_project.id,
            rule=RULE_PROHIBITED,
            subject="pycrypto",
            detected_version="2.6.1",
            locations=["uv.lock"],
            source="repository",
            status="open",
            first_detected_at=now - timedelta(days=31),
            effective_at=now - timedelta(days=31),
            deadline_at=deadline,
            last_seen_at=now - timedelta(days=1),
            notified_state="open",
        )
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS, PYCRYPTO])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    result = await job.check_sbom_policy({"db": db_session})

    assert result["status"] == "completed"
    assert result["projects_checked"] == 1
    assert result["changes"] == 2
    url = f"https://hub.vizzuality.com/projects/{live_project.id}/sbom"
    new_deadline = (now + timedelta(days=30)).date().isoformat()
    full = f"policy|crypto-js 4.2.0: open, deadline {new_deadline}; pycrypto 2.6.1: overdue|{url}"
    overdue_only = f"policy|pycrypto 2.6.1: overdue|{url}"
    assert sent == [("CPROJ", full), ("CLEAD", overdue_only)]
    status = (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalar_one()
    assert status.ok is True
    assert status.undetermined == [{"subject": "python", "looked_at": ["Dockerfile"]}]


@pytest.mark.asyncio
async def test_job_falls_back_to_leadership_without_project_channel(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    live_project.slack_channel_id = None
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    await job.check_sbom_policy({"db": db_session})

    assert [channel for channel, _ in sent] == ["CLEAD"]


@pytest.mark.asyncio
async def test_job_records_excepted_findings_without_sending(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add(
        SbomPolicyExceptionDB(
            project_id=live_project.id,
            rule=RULE_PROHIBITED,
            subject="crypto-js",
            reason="r",
            compensating_measures="m",
            requested_at=now,
            status="approved",
            expires_at=now + timedelta(days=60),
        )
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    result = await job.check_sbom_policy({"db": db_session})

    assert sent == []
    # The transition is still recorded, so the expiry is a new state that gets notified.
    findings = await _findings(db_session)
    assert [(f.status, f.notified_state) for f in findings] == [("open", "excepted")]
    assert result["changes"] == 1


@pytest.mark.asyncio
async def test_job_notifies_overdue_when_exception_expires(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add_all(
        [
            SbomPolicyFindingDB(
                project_id=live_project.id,
                rule=RULE_PROHIBITED,
                subject="pycrypto",
                detected_version="2.6.1",
                locations=["uv.lock"],
                source="repository",
                status="open",
                first_detected_at=now - timedelta(days=90),
                effective_at=now - timedelta(days=90),
                deadline_at=now - timedelta(days=60),
                last_seen_at=now - timedelta(days=1),
                notified_state="excepted",
            ),
            SbomPolicyExceptionDB(
                project_id=live_project.id,
                rule=RULE_PROHIBITED,
                subject="pycrypto",
                reason="r",
                compensating_measures="m",
                requested_at=now - timedelta(days=80),
                status="approved",
                expires_at=now - timedelta(hours=1),
            ),
        ]
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [PYCRYPTO])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    await job.check_sbom_policy({"db": db_session})

    url = f"https://hub.vizzuality.com/projects/{live_project.id}/sbom"
    message = f"policy|pycrypto 2.6.1: overdue|{url}"
    assert sent == [("CPROJ", message), ("CLEAD", message)]
    findings = await _findings(db_session)
    assert [f.notified_state for f in findings] == ["overdue"]


@pytest.mark.asyncio
async def test_job_with_alert_disabled_records_without_sending(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session, enabled=False)

    await job.check_sbom_policy({"db": db_session})

    assert sent == []
    findings = await _findings(db_session)
    assert [(f.subject, f.notified_state) for f in findings] == [("crypto-js", "open")]


@pytest.mark.asyncio
async def test_job_fails_without_github_token(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tokens(monkeypatch, github=None)
    _patch_repository(monkeypatch, [CRYPTO_JS])

    result = await job.check_sbom_policy({"db": db_session})

    assert result["status"] == "error"
    assert await _findings(db_session) == []


@pytest.mark.asyncio
async def test_job_ignores_projects_out_of_scope_or_without_repo(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_session.add_all(
        [
            ProjectDB(name="a", code="POL3", status=ProjectStatus.LIVE.value),
            ProjectDB(
                name="b",
                code="POL4",
                status=ProjectStatus.PROPOSAL.value,
                github_repo="acme/widget",
            ),
        ]
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS])

    result = await job.check_sbom_policy({"db": db_session})

    assert result["projects_checked"] == 0
    assert await _findings(db_session) == []


def _open_finding(
    project: ProjectDB, subject: str, now: datetime, deadline: datetime
) -> SbomPolicyFindingDB:
    return SbomPolicyFindingDB(
        project_id=project.id,
        rule=RULE_PROHIBITED,
        subject=subject,
        detected_version="2.6.1",
        locations=["uv.lock"],
        source="repository",
        status="open",
        first_detected_at=now - timedelta(days=31),
        effective_at=now - timedelta(days=31),
        deadline_at=deadline,
        last_seen_at=now - timedelta(days=1),
        notified_state="open",
    )


@pytest.mark.asyncio
async def test_job_silence_mutes_project_channel_but_not_overdue_escalation(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add(_open_finding(live_project, "pycrypto", now, now - timedelta(days=1)))
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [CRYPTO_JS, PYCRYPTO])
    sent = _patch_slack(monkeypatch)
    alert = await _alert(db_session)
    db_session.add(AlertSilenceDB(project_id=live_project.id, alert_definition_id=alert.id))
    await db_session.commit()

    await job.check_sbom_policy({"db": db_session})

    url = f"https://hub.vizzuality.com/projects/{live_project.id}/sbom"
    assert sent == [("CLEAD", f"policy|pycrypto 2.6.1: overdue|{url}")]


@pytest.mark.asyncio
async def test_job_unexpected_error_on_one_project_keeps_going(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    last_seen = now - timedelta(days=1)
    db_session.add(_open_finding(live_project, "pycrypto", now, now + timedelta(days=5)))
    other = ProjectDB(
        name="zeta", code="POL6", status=ProjectStatus.LIVE.value, github_repo="acme/other"
    )
    db_session.add(other)
    await db_session.commit()
    # Read ids now: the job's rollback expires every loaded row.
    failing_id, other_id = live_project.id, other.id
    _patch_tokens(monkeypatch)
    _patch_slack(monkeypatch)
    real_deployed = job.deployed_observations

    async def deployed(db: AsyncSession, project_id: Any) -> list[Observation]:
        if project_id == failing_id:
            raise RuntimeError("boom")
        return await real_deployed(db, project_id)

    async def repository(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        return [CRYPTO_JS], []

    monkeypatch.setattr(job, "deployed_observations", deployed)
    monkeypatch.setattr(job, "repository_observations", repository)

    result = await job.check_sbom_policy({"db": db_session})

    assert result["status"] == "completed"
    assert result["projects_checked"] == 1
    assert result["projects_failed"] == 1
    findings = {(f.project_id, f.subject): f for f in await _findings(db_session)}
    untouched = findings[(failing_id, "pycrypto")]
    assert (untouched.status, untouched.last_seen_at) == ("open", last_seen)
    assert (failing_id, "crypto-js") not in findings
    assert findings[(other_id, "crypto-js")].status == "open"
    statuses = {
        s.project_id: s
        for s in (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalars()
    }
    assert statuses[failing_id].ok is False
    assert statuses[failing_id].error == "internal error"
    assert statuses[other_id].ok is True


@pytest.mark.asyncio
async def test_failed_check_still_advances_time_based_states(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add(_open_finding(live_project, "pycrypto", now, now - timedelta(days=1)))
    db_session.add(
        SbomPolicyFindingDB(
            project_id=live_project.id,
            rule=RULE_RUNTIME,
            subject="node",
            detected_version="20",
            locations=["Dockerfile"],
            source="repository",
            status="upcoming",
            first_detected_at=now - timedelta(days=40),
            effective_at=now - timedelta(days=2),
            deadline_at=now + timedelta(days=88),
            last_seen_at=now - timedelta(days=3),
            notified_state="upcoming",
        )
    )
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, error="dependency graph unavailable (500)")
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    result = await job.check_sbom_policy({"db": db_session})

    assert result["projects_failed"] == 1
    assert result["changes"] == 2
    url = f"https://hub.vizzuality.com/projects/{live_project.id}/sbom"
    deadline = (now + timedelta(days=88)).date().isoformat()
    full = f"policy|node 20: open, deadline {deadline}; pycrypto 2.6.1: overdue|{url}"
    assert sent == [("CPROJ", full), ("CLEAD", f"policy|pycrypto 2.6.1: overdue|{url}")]
    findings = {f.subject: f for f in await _findings(db_session)}
    # A failed check resolves nothing and rewrites no stored status.
    assert {s: (f.status, f.resolved_at) for s, f in findings.items()} == {
        "pycrypto": ("open", None),
        "node": ("upcoming", None),
    }
    assert {s: f.notified_state for s, f in findings.items()} == {
        "pycrypto": "overdue",
        "node": "open",
    }

    sent.clear()
    await job.check_sbom_policy({"db": db_session})
    assert sent == []


@pytest.mark.asyncio
async def test_unexpected_failure_still_notifies_overdue(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    db_session.add(_open_finding(live_project, "pycrypto", now, now - timedelta(days=1)))
    await db_session.commit()
    _patch_tokens(monkeypatch)
    _patch_repository(monkeypatch, [])
    sent = _patch_slack(monkeypatch)
    await _alert(db_session)

    async def deployed(db: AsyncSession, project_id: Any) -> list[Observation]:
        raise RuntimeError("boom")

    monkeypatch.setattr(job, "deployed_observations", deployed)

    result = await job.check_sbom_policy({"db": db_session})

    assert result["projects_failed"] == 1
    assert [channel for channel, _ in sent] == ["CPROJ", "CLEAD"]
    [finding] = await _findings(db_session)
    assert (finding.status, finding.notified_state) == ("open", "overdue")


@pytest.mark.asyncio
async def test_rate_limit_stops_checking_the_remaining_projects(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    later = ProjectDB(
        name="zeta", code="POL7", status=ProjectStatus.LIVE.value, github_repo="acme/other"
    )
    db_session.add(later)
    await db_session.flush()
    previous = now - timedelta(days=1)
    db_session.add(
        SbomPolicyProjectStatusDB(
            project_id=later.id, last_run_at=previous, ok=True, error=None, undetermined=[]
        )
    )
    db_session.add(_open_finding(later, "pycrypto", now, now + timedelta(days=5)))
    await db_session.commit()
    later_id = later.id
    _patch_tokens(monkeypatch)
    _patch_slack(monkeypatch)
    calls: list[str] = []

    async def repository(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        calls.append(repo)
        raise RepositoryRateLimitedError("dependency graph unavailable (rate limited)")

    monkeypatch.setattr(job, "repository_observations", repository)

    with structlog.testing.capture_logs() as logs:
        result = await job.check_sbom_policy({"db": db_session})

    assert result["status"] == "completed"
    assert calls == ["acme/widget"]
    assert (result["projects_failed"], result["projects_skipped"]) == (1, 1)
    statuses = {
        s.project_id: s
        for s in (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalars()
    }
    assert "rate limited" in (statuses[live_project.id].error or "")
    assert (statuses[later_id].ok, statuses[later_id].last_run_at) == (True, previous)
    [finding] = await _findings(db_session)
    assert finding.status == "open"
    [event] = [e for e in logs if e["event"] == "sbom_policy_rate_limited"]
    assert event["skipped"] == 1


@pytest.mark.asyncio
async def test_undetermined_subjects_covered_by_production_sbom_are_dropped(
    db_session: AsyncSession, live_project: ProjectDB, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tokens(monkeypatch)
    _patch_slack(monkeypatch)

    async def deployed(db: AsyncSession, project_id: Any) -> list[Observation]:
        return [
            Observation("runtime", "node", "node", "22.1.0", "web", "deployed"),
            Observation("runtime", "debian", "debian", "12.8", "web", "deployed"),
        ]

    async def repository(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        return [], [
            {"subject": "base system", "looked_at": ["Dockerfile"]},
            {"subject": "node", "looked_at": ["package.json"]},
            {"subject": "python", "looked_at": ["pyproject.toml"]},
        ]

    monkeypatch.setattr(job, "deployed_observations", deployed)
    monkeypatch.setattr(job, "repository_observations", repository)

    await job.check_sbom_policy({"db": db_session})

    status = (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalar_one()
    assert status.undetermined == [{"subject": "python", "looked_at": ["pyproject.toml"]}]


def test_job_does_not_import_dependabot_modules() -> None:
    tree = ast.parse(inspect.getsource(job))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
        elif isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
    assert not [m for m in imported if "dependabot" in m]
