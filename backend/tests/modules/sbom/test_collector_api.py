"""Tests for the collector identity check and GET /api/sbom/collector/jobs."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.api import ingest as ingest_api
from app.modules.sbom.models import (
    SbomCollectorComponentDB,
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomRepositoryDB,
)
from app.modules.sbom.services.deploy_check import LOOKBACK
from app.modules.sbom.services.oidc import OidcClaims

URL = "/api/sbom/collector/jobs"
REPO = "acme/app"
REPO_ID = 7700
COLLECTOR_ID = 9900
WORKFLOW_REF = "acme/collector/.github/workflows/collect.yml@refs/heads/main"
SHA = "e" * 40
pytestmark = pytest.mark.asyncio
_seq = 0


def _claims(**overrides: Any) -> OidcClaims:
    values: dict[str, Any] = {
        "repository": "acme/collector",
        "repository_id": COLLECTOR_ID,
        "repository_owner_id": 1,
        "sha": "c" * 40,
        "ref": "refs/heads/main",
        "environment": None,
        "run_id": "5",
        "job_workflow_ref": WORKFLOW_REF,
    }
    values.update(overrides)
    return OidcClaims(**values)


@pytest.fixture
def oidc(monkeypatch: pytest.MonkeyPatch) -> dict[str, OidcClaims]:
    holder = {"claims": _claims()}

    async def fake_verify(token: str) -> OidcClaims:
        assert token == "good-token"
        return holder["claims"]

    monkeypatch.setattr(ingest_api, "verify_github_oidc", fake_verify)
    return holder


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sbom_collector_repository_id", COLLECTOR_ID)
    monkeypatch.setattr(settings, "sbom_collector_workflow_ref", WORKFLOW_REF)


async def _get(client: AsyncClient, query: str = "") -> Any:
    return await client.get(URL + query, headers={"Authorization": "Bearer good-token"})


async def _project(db: AsyncSession, repo: str = REPO) -> ProjectDB:
    global _seq
    _seq += 1
    project = ProjectDB(
        name=f"col-{_seq}", code=f"COL{_seq}", status=ProjectStatus.LIVE.value, github_repo=repo
    )
    db.add(project)
    await db.flush()
    return project


async def _event(
    db: AsyncSession,
    *,
    deployment_id: int,
    mode: str = "collector",
    status: str = "pending",
    age: timedelta = timedelta(hours=1),
    expected: list[str] | None = None,
    attempts: dict[str, int] | None = None,
) -> SbomDeployEventDB:
    event = SbomDeployEventDB(
        deployment_id=deployment_id,
        repository_id=REPO_ID,
        repository_full_name=REPO,
        environment="production",
        raw_environment="Production",
        commit_sha=SHA,
        deployed_at=datetime.now(UTC) - age,
        status=status,
        collection_mode=mode,
        expected_components=expected,
        collector_attempts=attempts or {},
    )
    db.add(event)
    await db.flush()
    return event


async def _component(
    db: AsyncSession, project: ProjectDB, name: str, context: str = "svc", target: str | None = None
) -> None:
    db.add(
        SbomCollectorComponentDB(
            project_id=project.id,
            name=name,
            context=context,
            dockerfile="docker/Dockerfile",
            target=target,
        )
    )
    await db.flush()


async def _document(db: AsyncSession, component: str) -> None:
    if await db.get(SbomRepositoryDB, REPO_ID) is None:
        db.add(SbomRepositoryDB(repository_id=REPO_ID, full_name=REPO))
        await db.flush()
    db.add(
        SbomDocumentDB(
            repository_id=REPO_ID,
            component=component,
            environment="production",
            image="img",
            digest="sha256:" + "a" * 64,
            commit_sha=SHA,
            ref="refs/heads/main",
            workflow_run_url="https://github.com/acme/app/actions/runs/1",
            spec_version="1.5",
            storage_key="k",
            size_bytes=1,
            component_count=0,
            counts_by_type={},
            licenses=[],
        )
    )
    await db.flush()


@pytest.mark.parametrize(
    ("repository_id", "workflow_ref"), [(0, ""), (COLLECTOR_ID, ""), (0, WORKFLOW_REF)]
)
async def test_disabled_without_settings(
    client: AsyncClient,
    oidc: dict[str, OidcClaims],
    monkeypatch: pytest.MonkeyPatch,
    repository_id: int,
    workflow_ref: str,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sbom_collector_repository_id", repository_id)
    monkeypatch.setattr(settings, "sbom_collector_workflow_ref", workflow_ref)
    response = await _get(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "not_collector"


async def test_missing_token_is_401(client: AsyncClient, configured: None) -> None:
    response = await client.get(URL)
    assert response.status_code == 401


async def test_wrong_repository_id(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    oidc["claims"] = _claims(repository_id=1)
    assert (await _get(client)).status_code == 403


async def test_wrong_workflow_ref(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    oidc["claims"] = _claims(job_workflow_ref=WORKFLOW_REF.replace("main", "feature"))
    response = await _get(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "not_collector"


async def test_absent_workflow_ref(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    oidc["claims"] = _claims(job_workflow_ref=None)
    assert (await _get(client)).status_code == 403


async def test_returns_missing_components_only(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api", context="backend", target="prod")
    await _component(db_session, project, "web", context="frontend")
    await _component(db_session, project, "worker")
    event = await _event(db_session, deployment_id=1, expected=["api", "web", "worker", "cron"])
    await _document(db_session, "web")
    await _event(db_session, deployment_id=2, mode="action")
    await _event(db_session, deployment_id=3, age=LOOKBACK + timedelta(hours=1))
    await _event(db_session, deployment_id=4, status="ok")
    await _event(db_session, deployment_id=5, attempts={"api": 3}, expected=["api"])
    await db_session.commit()

    response = await _get(client)
    assert response.status_code == 200
    jobs = response.json()
    assert len(jobs) == 1
    job = jobs[0]
    assert job["event_id"] == str(event.id)
    assert job["repository"] == REPO
    assert job["repository_id"] == REPO_ID
    assert job["commit_sha"] == SHA
    assert job["environment"] == "production"
    by_name = {c["name"]: c for c in job["components"]}
    assert set(by_name) == {"api", "worker", "cron"}
    assert by_name["api"] == {
        "name": "api",
        "context": "backend",
        "dockerfile": "docker/Dockerfile",
        "target": "prod",
    }
    assert by_name["cron"] == {
        "name": "cron",
        "context": ".",
        "dockerfile": "Dockerfile",
        "target": None,
    }


async def test_defaults_to_configured_components_and_skips_exhausted(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    await _component(db_session, project, "web")
    await _event(db_session, deployment_id=1, status="missing", attempts={"api": 3, "web": 2})
    await db_session.commit()

    jobs = (await _get(client)).json()
    assert [c["name"] for c in jobs[0]["components"]] == ["web"]


async def test_event_with_nothing_left_is_skipped(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    await _event(db_session, deployment_id=1, attempts={"api": 3})
    await _event(db_session, deployment_id=2)
    await _document(db_session, "api")
    await db_session.commit()

    assert (await _get(client)).json() == []


async def test_oldest_first_and_limit(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    for i, hours in enumerate((1, 5, 3), start=1):
        await _event(db_session, deployment_id=i, age=timedelta(hours=hours), expected=[f"c{i}"])
    await db_session.commit()

    jobs = (await _get(client, "?limit=2")).json()
    assert [j["components"][0]["name"] for j in jobs] == ["c2", "c3"]
    assert (await _get(client, "?limit=51")).status_code == 400
    assert (await _get(client, "?limit=0")).status_code == 400
