"""Tests for the collector identity check, jobs, uploads and failure reports."""

import gzip
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.api import ingest as ingest_api
from app.modules.sbom.models import (
    SbomCollectorComponentDB,
    SbomComponentDB,
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from app.modules.sbom.services import collector_service, storage
from app.modules.sbom.services.deploy_check import LOOKBACK
from app.modules.sbom.services.oidc import OidcClaims

URL = "/api/sbom/collector/jobs"
UPLOAD_URL = "/api/sbom/collector/uploads"
FAILURE_URL = "/api/sbom/collector/failures"
FIXTURE = Path(__file__).parent / "fixtures" / "syft_small.cdx.json"
DIGEST = "sha256:" + "d" * 64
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
    sha: str = SHA,
) -> SbomDeployEventDB:
    event = SbomDeployEventDB(
        deployment_id=deployment_id,
        repository_id=REPO_ID,
        repository_full_name=REPO,
        environment="production",
        raw_environment="Production",
        commit_sha=sha,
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
    db: AsyncSession,
    project: ProjectDB,
    name: str,
    context: str = "svc",
    target: str | None = None,
    source: str = "rebuild",
) -> None:
    db.add(
        SbomCollectorComponentDB(
            project_id=project.id,
            name=name,
            context=context,
            dockerfile="docker/Dockerfile",
            target=target,
            source=source,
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
        "source": "rebuild",
    }
    assert by_name["cron"] == {
        "name": "cron",
        "context": ".",
        "dockerfile": "Dockerfile",
        "target": None,
        "source": "rebuild",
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


async def test_job_components_carry_their_source(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    await _component(db_session, project, "client", context="client", source="lockfiles")
    await _event(db_session, deployment_id=1)
    await db_session.commit()

    components = (await _get(client)).json()[0]["components"]
    assert {c["name"]: c["source"] for c in components} == {"api": "rebuild", "client": "lockfiles"}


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


@pytest.fixture
def puts(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    stored: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "put_sbom", lambda key, data: stored.__setitem__(key, data))
    return stored


async def _upload(client: AsyncClient, **overrides: str | None) -> Any:
    headers: dict[str, str | None] = {
        "Authorization": "Bearer good-token",
        "Content-Encoding": "gzip",
        "X-Sbom-Image": "registry.example/acme/api:abc",
        "X-Sbom-Digest": DIGEST,
        "X-Sbom-Component": "api",
        "X-Sbom-Fidelity": "rebuilt",
    }
    headers.update(overrides)
    body = gzip.compress(FIXTURE.read_bytes())
    return await client.post(
        UPLOAD_URL, content=body, headers={k: v for k, v in headers.items() if v is not None}
    )


async def _count(db: AsyncSession, model: Any) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_upload_stores_rebuilt_document(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    event = await _event(db_session, deployment_id=1)
    await db_session.commit()

    response = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert response.status_code == 201
    assert response.json()["duplicate"] is False
    document = (await db_session.execute(select(SbomDocumentDB))).scalar_one()
    assert document.fidelity == "rebuilt"
    assert document.repository_id == REPO_ID
    assert document.commit_sha == SHA
    assert document.environment == "production"
    assert document.component == "api"
    assert document.ref == "deploy:Production"
    assert document.workflow_run_url.endswith("/actions/runs/5")
    assert document.expected_components == ["api"]
    assert len(puts) == 1
    link = (await db_session.execute(select(SbomDocumentProjectDB))).scalar_one()
    assert link.project_id == project.id
    assert link.is_current is True


async def test_upload_uses_event_expected_components(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    await _project(db_session)
    event = await _event(db_session, deployment_id=1, expected=["api", "web"])
    await db_session.commit()

    response = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert response.status_code == 201
    document = (await db_session.execute(select(SbomDocumentDB))).scalar_one()
    assert document.expected_components == ["api", "web"]
    assert document.fidelity == "rebuilt"


@pytest.mark.parametrize(
    ("overrides", "expected_status", "detail"),
    [
        ({"X-Sbom-Component": "other"}, 400, "unexpected_component"),
        ({"X-Sbom-Fidelity": "exact"}, 400, "invalid_fidelity"),
        ({"X-Sbom-Fidelity": None}, 400, "invalid_fidelity"),
        ({"X-Sbom-Deploy-Event": "not-a-uuid"}, 400, "invalid_event"),
        ({"X-Sbom-Deploy-Event": "00000000-0000-0000-0000-000000000000"}, 404, "unknown_event"),
    ],
)
async def test_upload_rejections_store_nothing(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
    overrides: dict[str, str | None],
    expected_status: int,
    detail: str,
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    event = await _event(db_session, deployment_id=1)
    await db_session.commit()

    headers = {"X-Sbom-Deploy-Event": str(event.id), **overrides}
    response = await _upload(client, **headers)
    assert response.status_code == expected_status
    assert response.json()["detail"] == detail
    assert await _count(db_session, SbomDocumentDB) == 0
    assert await _count(db_session, SbomComponentDB) == 0
    assert puts == {}


async def test_upload_for_action_event_is_forbidden(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    event = await _event(db_session, deployment_id=1, mode="action")
    await db_session.commit()

    response = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert response.status_code == 403
    assert response.json()["detail"] == "not_collector_event"
    assert await _count(db_session, SbomDocumentDB) == 0
    assert puts == {}


async def test_upload_requires_collector_identity(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    oidc["claims"] = _claims(repository_id=1)
    response = await _upload(
        client, **{"X-Sbom-Deploy-Event": "00000000-0000-0000-0000-000000000000"}
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "not_collector"


async def _failure(
    client: AsyncClient, event_id: Any, component: str = "api", error: str = "x"
) -> Any:
    return await client.post(
        FAILURE_URL,
        json={"event_id": str(event_id), "component": component, "error": error},
        headers={"Authorization": "Bearer good-token"},
    )


async def test_failures_count_attempts_and_drop_component(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    await _component(db_session, project, "web")
    event = await _event(db_session, deployment_id=1)
    await db_session.commit()

    for attempt in range(1, 4):
        assert (await _failure(client, event.id, error=f"boom {attempt}")).status_code == 204
        jobs = (await _get(client)).json()
        names = [c["name"] for c in jobs[0]["components"]]
        assert ("api" in names) is (attempt < 3)
        assert "web" in names
    await db_session.refresh(event)
    assert event.collector_attempts == {"api": 3}
    assert event.collector_error == "boom 3"


async def test_failure_error_keeps_last_2000_chars(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    event = await _event(db_session, deployment_id=1, expected=["api"])
    await db_session.commit()

    assert (await _failure(client, event.id, error="a" * 3000 + "tail")).status_code == 204
    await db_session.refresh(event)
    assert event.collector_error == "a" * 1996 + "tail"


async def test_record_failure_increments_in_sql(db_session: AsyncSession) -> None:
    event = await _event(db_session, deployment_id=1, expected=["api"])
    await db_session.commit()
    assert event.collector_attempts == {}
    await db_session.execute(
        update(SbomDeployEventDB)
        .where(SbomDeployEventDB.id == event.id)
        .values(collector_attempts={"api": 1})
        .execution_options(synchronize_session=False)
    )

    assert await collector_service.record_failure(db_session, event, "api", "x") == 2
    assert await collector_service.record_failure(db_session, event, "web", "y") == 1
    row = (
        await db_session.execute(
            select(SbomDeployEventDB.collector_attempts)
            .where(SbomDeployEventDB.id == event.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row == {"api": 2, "web": 1}


async def test_failure_for_unexpected_component_is_400(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    event = await _event(db_session, deployment_id=1, expected=["api"])
    await db_session.commit()

    response = await _failure(client, event.id, component="other")
    assert response.status_code == 400
    assert response.json()["detail"] == "unexpected_component"
    await db_session.refresh(event)
    assert event.collector_attempts == {}


async def test_duplicate_upload_is_200(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    await _project(db_session)
    event = await _event(db_session, deployment_id=1, expected=["api"])
    await db_session.commit()

    first = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    second = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["document_id"] == first.json()["document_id"]
    assert await _count(db_session, SbomDocumentDB) == 1


async def test_late_upload_of_older_deploy_is_not_current(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    await _project(db_session)
    older = await _event(
        db_session, deployment_id=1, age=timedelta(hours=5), expected=["api"], sha="a" * 40
    )
    newer = await _event(
        db_session, deployment_id=2, age=timedelta(hours=1), expected=["api"], sha="b" * 40
    )
    await db_session.commit()

    first = await _upload(client, **{"X-Sbom-Deploy-Event": str(newer.id)})
    late = await _upload(
        client,
        **{"X-Sbom-Deploy-Event": str(older.id), "X-Sbom-Digest": "sha256:" + "e" * 64},
    )
    assert first.status_code == 201
    assert late.status_code == 201
    links = {
        row.document_id: row.is_current
        for row in (await db_session.execute(select(SbomDocumentProjectDB))).scalars()
    }
    assert links[UUID(first.json()["document_id"])] is True
    late_id = UUID(late.json()["document_id"])
    assert links[late_id] is False
    assert await _count(db_session, SbomDocumentDB) == 2


async def test_failure_unknown_event_and_action_event(
    client: AsyncClient, db_session: AsyncSession, oidc: dict[str, OidcClaims], configured: None
) -> None:
    action = await _event(db_session, deployment_id=1, mode="action")
    await db_session.commit()

    missing = await _failure(client, "00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    forbidden = await _failure(client, action.id)
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == "not_collector_event"
    await db_session.refresh(action)
    assert action.collector_attempts == {}


async def test_failure_requires_collector_identity(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    oidc["claims"] = _claims(job_workflow_ref="other")
    response = await _failure(client, "00000000-0000-0000-0000-000000000000")
    assert response.status_code == 403
    assert response.json()["detail"] == "not_collector"


async def test_failure_invalid_body_is_400(
    client: AsyncClient, oidc: dict[str, OidcClaims], configured: None
) -> None:
    response = await client.post(
        FAILURE_URL,
        json={"event_id": "nope", "component": "API!", "error": "x"},
        headers={"Authorization": "Bearer good-token"},
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    ("status", "age"),
    [("ok", timedelta(hours=1)), ("ignored", timedelta(hours=1)), ("pending", LOOKBACK * 2)],
)
async def test_upload_and_failure_reject_finished_or_stale_events(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
    status: str,
    age: timedelta,
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    event = await _event(db_session, deployment_id=1, status=status, age=age)
    await db_session.commit()

    upload = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    failure = await _failure(client, event.id)
    assert upload.status_code == 404
    assert upload.json()["detail"] == "unknown_event"
    assert failure.status_code == 404
    assert await _count(db_session, SbomDocumentDB) == 0
    assert puts == {}


async def test_missing_event_still_takes_uploads(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    project = await _project(db_session)
    await _component(db_session, project, "api")
    event = await _event(db_session, deployment_id=1, status="missing")
    await db_session.commit()
    response = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert response.status_code == 201


async def test_upload_uses_stored_repository_name(
    client: AsyncClient,
    db_session: AsyncSession,
    oidc: dict[str, OidcClaims],
    configured: None,
    puts: dict[str, bytes],
) -> None:
    await _project(db_session, repo="acme/renamed")
    db_session.add(SbomRepositoryDB(repository_id=REPO_ID, full_name="acme/renamed"))
    event = await _event(db_session, deployment_id=1, expected=["api"])
    await db_session.commit()

    response = await _upload(client, **{"X-Sbom-Deploy-Event": str(event.id)})
    assert response.status_code == 201
    repo = await db_session.get(SbomRepositoryDB, REPO_ID)
    await db_session.refresh(repo)
    assert repo.full_name == "acme/renamed"
    assert repo.previous_full_name is None
