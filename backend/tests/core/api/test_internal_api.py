"""Internal REST API for the Cerebro service caller."""

import base64
import logging
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.api.internal import get_cerebro_app_client
from app.core.auth import create_access_token
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.project_github_token import GithubTokenAccessLogDB
from app.core.models.user import UserDB
from app.core.services import project_github_token_service as token_service
from app.core.services.github_app_client import (
    GITHUB_API,
    GithubAppError,
    InstallationToken,
)
from app.core.services.service_credential_service import (
    SCOPE_GITHUB_TOKEN_READ,
    SCOPE_MCP_READ,
    SCOPE_PROJECTS_READ,
    create_credential,
    revoke,
)
from app.main import app as fastapi_app
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from tests.conftest import DEFAULT_PROGRAM_ID

pytestmark = pytest.mark.asyncio

TOKEN = "ghp_test" + "y" * 32
PM_ID = UUID("00000000-0000-0000-0000-0000000000b1")


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program."""


async def _project(db: AsyncSession, name: str, **kwargs) -> ProjectDB:
    project = ProjectDB(
        id=uuid4(), name=name, code=name[:3].upper(), program_id=UUID(DEFAULT_PROGRAM_ID), **kwargs
    )
    db.add(project)
    await db.commit()
    return project


@pytest_asyncio.fixture
async def service_client(client: AsyncClient, db_session: AsyncSession) -> AsyncClient:
    _, secret = await create_credential(
        db_session, "cerebro", [SCOPE_PROJECTS_READ, SCOPE_GITHUB_TOKEN_READ]
    )
    client.headers["Authorization"] = f"Bearer {secret}"
    return client


@pytest_asyncio.fixture
async def projects_only_client(client: AsyncClient, db_session: AsyncSession) -> AsyncClient:
    _, secret = await create_credential(db_session, "reader", [SCOPE_PROJECTS_READ])
    client.headers["Authorization"] = f"Bearer {secret}"
    return client


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> ProjectDB:
    manager = UserDB(
        id=PM_ID,
        email="pm@test.com",
        first_name="Pat",
        last_name="Manager",
        slack_user_id="U123",
    )
    db_session.add(manager)
    await db_session.commit()
    return await _project(
        db_session,
        "Alpha",
        status=ProjectStatus.LIVE,
        github_repo="acme/alpha",
        jira_project_key="ALP",
        slack_channel_id="C999",
        project_manager_id=PM_ID,
    )


async def _with_token(db: AsyncSession, project: ProjectDB, expires_at: date | None) -> None:
    await token_service.set_token(db, project.id, SecretStr(TOKEN), expires_at, None)
    await db.commit()


async def _audit_rows(db: AsyncSession) -> list[GithubTokenAccessLogDB]:
    return list((await db.execute(select(GithubTokenAccessLogDB))).scalars())


async def test_list_only_live_with_repo(service_client, db_session) -> None:
    await _project(db_session, "Zeta", status=ProjectStatus.LIVE, github_repo="acme/zeta")
    live = await _project(db_session, "Beta", status=ProjectStatus.LIVE, github_repo="acme/beta")
    await _project(db_session, "Prop", status=ProjectStatus.PROPOSAL, github_repo="acme/prop")
    await _project(db_session, "NoRepo", status=ProjectStatus.LIVE)
    body = (await service_client.get("/api/internal/projects")).json()
    assert [p["name"] for p in body] == ["Beta", "Zeta"]
    assert body[0] == {
        "id": str(live.id),
        "name": "Beta",
        "code": "BET",
        "status": "live",
        "github_repo": "acme/beta",
    }


async def test_list_excludes_empty_repo(service_client, db_session) -> None:
    await _project(db_session, "Blank", status=ProjectStatus.LIVE, github_repo="")
    await _project(db_session, "Real", status=ProjectStatus.LIVE, github_repo="acme/real")
    body = (await service_client.get("/api/internal/projects")).json()
    assert [p["name"] for p in body] == ["Real"]


async def test_percent_encoded_path_is_404_even_with_valid_credential(
    service_client, project
) -> None:
    assert (await service_client.get("/api/internal/projects")).status_code == 200
    for path in ("/api/%69nternal/projects", f"/api/%69nternal/projects/{project.id}"):
        response = await service_client.get(path)
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}


async def test_detail_shape(service_client, project) -> None:
    response = await service_client.get(f"/api/internal/projects/{project.id}")
    body = response.json()
    assert set(body) == {
        "id",
        "name",
        "code",
        "status",
        "github_repo",
        "jira_project_key",
        "slack_channel_id",
        "project_manager",
        "github_token",
    }
    assert body["project_manager"] == {"name": "Pat Manager", "slack_user_id": "U123"}
    assert body["github_token"] == {"configured": False, "expires_at": None}


async def test_detail_without_manager_and_with_token(service_client, db_session) -> None:
    project = await _project(db_session, "Solo", status=ProjectStatus.LIVE)
    await _with_token(db_session, project, date(2030, 1, 2))
    body = (await service_client.get(f"/api/internal/projects/{project.id}")).json()
    assert body["project_manager"] is None
    assert body["github_token"] == {"configured": True, "expires_at": "2030-01-02"}
    assert TOKEN not in str(body)


async def test_detail_404(service_client) -> None:
    response = await service_client.get(f"/api/internal/projects/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["detail"] == "project_not_found"


async def test_sbom_matches_mcp_shape(service_client, project, db_session) -> None:
    repo = SbomRepositoryDB(repository_id=777, full_name="acme/alpha")
    db_session.add(repo)
    await db_session.flush()
    document = SbomDocumentDB(
        repository_id=777,
        component="api",
        environment="production",
        image="ghcr.io/acme/img",
        digest=f"sha256:{1:064d}",
        commit_sha=f"{1:040x}",
        ref="refs/heads/main",
        workflow_run_url="https://github.com/acme/x/actions/runs/1",
        generator="syft 1.4.1",
        spec_version="1.5",
        storage_key="sbom/1/1.cdx.json.gz",
        size_bytes=10,
        component_count=1,
        counts_by_type={"library": 1},
        licenses=[],
        received_at=datetime(2026, 12, 3, 12, 0, tzinfo=UTC),
        fidelity="exact",
    )
    db_session.add(document)
    await db_session.flush()
    db_session.add(
        SbomDocumentProjectDB(document_id=document.id, project_id=project.id, is_current=True)
    )
    db_session.add(
        SbomComponentDB(
            document_id=document.id,
            name="requests",
            normalized_name="requests",
            version="2.0",
            type="library",
            purl="pkg:generic/requests@2.0",
            licenses=["MIT"],
        )
    )
    await db_session.commit()
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/sbom", params={"component": "req", "page_size": 5}
    )
    body = response.json()
    assert set(body) == {"project_id", "documents", "platform_services"}
    assert body["project_id"] == str(project.id)
    assert body["documents"][0]["components"]["items"][0]["name"] == "requests"


async def test_sbom_page_size_bounds_400(service_client, project) -> None:
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/sbom", params={"page_size": 501}
    )
    assert response.status_code == 400


async def test_github_token_delivered_and_audited(service_client, db_session, project) -> None:
    await _with_token(db_session, project, date.today() + timedelta(days=5))
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/github-token",
        params={"reason": " job-123 "},
        headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.7"},
    )
    assert response.status_code == 200
    assert response.json()["token"] == TOKEN
    assert response.headers["cache-control"] == "no-store"
    (row,) = await _audit_rows(db_session)
    assert (row.caller, row.reason, row.outcome, row.ip) == (
        "cerebro",
        "job-123",
        "delivered",
        "203.0.113.7",
    )
    assert row.project_id == project.id
    assert row.source == "project_token"
    assert response.json()["source"] == "project_token"


async def test_github_token_ip_falls_back_to_client_host(
    service_client, db_session, project
) -> None:
    await _with_token(db_session, project, None)
    await service_client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
    )
    (row,) = await _audit_rows(db_session)
    assert row.ip == "127.0.0.1"


@pytest.mark.parametrize("reason", [None, "", "   ", "x" * 501])
async def test_github_token_bad_reason_400_no_audit(
    service_client, db_session, project, reason
) -> None:
    await _with_token(db_session, project, None)
    params = {} if reason is None else {"reason": reason}
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/github-token", params=params
    )
    assert response.status_code == 400
    assert TOKEN not in response.text
    assert await _audit_rows(db_session) == []


async def test_github_token_not_configured_404(service_client, project) -> None:
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "token_not_configured"


async def test_github_token_unknown_project_404(service_client) -> None:
    response = await service_client.get(
        f"/api/internal/projects/{uuid4()}/github-token", params={"reason": "r"}
    )
    assert response.status_code == 404


async def test_github_token_expired_410_audited(service_client, db_session, project) -> None:
    await _with_token(db_session, project, date.today() - timedelta(days=1))
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
    )
    assert response.status_code == 410
    assert response.json()["detail"] == "token_expired"
    assert TOKEN not in response.text
    (row,) = await _audit_rows(db_session)
    assert row.outcome == "expired"


async def test_github_token_expiring_today_is_delivered(
    service_client, db_session, project
) -> None:
    await _with_token(db_session, project, date.today())
    response = await service_client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
    )
    assert response.status_code == 200


async def test_github_token_needs_scope_403(projects_only_client, db_session, project) -> None:
    await _with_token(db_session, project, None)
    response = await projects_only_client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
    )
    assert response.status_code == 403
    assert await _audit_rows(db_session) == []


ROUTES = [
    "/api/internal/projects",
    "/api/internal/projects/{id}",
    "/api/internal/projects/{id}/sbom",
    "/api/internal/projects/{id}/github-token?reason=r",
]


@pytest.mark.parametrize("route", ROUTES)
async def test_revoked_credential_401_everywhere(
    service_client, db_session, project, route
) -> None:
    await revoke(db_session, "cerebro")
    response = await service_client.get(route.format(id=project.id))
    assert response.status_code == 401


@pytest.mark.parametrize("route", ROUTES)
async def test_no_credential_401(client, project, route) -> None:
    response = await client.get(route.format(id=project.id))
    assert response.status_code == 401


async def test_token_not_in_logs(service_client, db_session, project, caplog) -> None:
    await _with_token(db_session, project, None)
    with caplog.at_level(logging.DEBUG):
        response = await service_client.get(
            f"/api/internal/projects/{project.id}/github-token", params={"reason": "r"}
        )
    assert response.status_code == 200
    assert "project_github_token_delivered" in caplog.text
    assert "internal_api_called" in caplog.text
    assert TOKEN not in caplog.text


async def test_user_session_jwt_is_not_accepted(client, project) -> None:
    jwt = create_access_token(
        {"sub": str(uuid4()), "user_id": str(uuid4()), "email": "a@test.com", "roles": ["admin"]}
    )
    for kwargs in (
        {"headers": {"Authorization": f"Bearer {jwt}"}},
        {"cookies": {"access_token": jwt}},
    ):
        response = await client.get(f"/api/internal/projects/{project.id}", **kwargs)
        assert response.status_code == 401
        assert response.json()["detail"] == "invalid_service_credential"


@pytest_asyncio.fixture
async def mcp_client(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncClient:
    monkeypatch.setattr(get_settings(), "mcp_enabled", True)
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_MCP_READ])
    client.headers["Authorization"] = f"Bearer {secret}"
    return client


def _mcp_verifier_modules():
    """Import the MCP verifier (repo-root package, not on the backend test path)."""
    repo_root = str(Path(__file__).resolve().parents[4])
    if repo_root not in sys.path:
        sys.path.append(repo_root)
    from mcp_server.auth.token_verifier import VizzHubTokenVerifier  # noqa: PLC0415
    from mcp_server.data.base import user_context_from_claims  # noqa: PLC0415

    return VizzHubTokenVerifier, user_context_from_claims


async def test_mcp_token_accepted_by_mcp_verifier(mcp_client, caplog) -> None:
    verifier_cls, user_context_from_claims = _mcp_verifier_modules()
    with caplog.at_level(logging.INFO):
        response = await mcp_client.post("/api/internal/mcp-token")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_at"}
    assert body["token_type"] == "Bearer"
    assert response.headers["Cache-Control"] == "no-store"
    expires_at = datetime.fromisoformat(body["expires_at"])
    assert timedelta(minutes=14) < expires_at - datetime.now(UTC) <= timedelta(minutes=15)
    assert "service_mcp_token_issued" in caplog.text
    assert body["access_token"] not in caplog.text

    access = await verifier_cls(get_settings().jwt_secret_key).verify_token(body["access_token"])
    assert access is not None
    assert "read" in access.scopes
    ctx = user_context_from_claims(access.claims)
    assert ctx.is_service is True
    assert ctx.user_id == "service:cerebro"


async def test_mcp_token_needs_scope_403(projects_only_client) -> None:
    response = await projects_only_client.post("/api/internal/mcp-token")
    assert response.status_code == 403


async def test_mcp_token_revoked_401(mcp_client, db_session) -> None:
    await revoke(db_session, "cerebro")
    response = await mcp_client.post("/api/internal/mcp-token")
    assert response.status_code == 401


async def test_mcp_token_without_credential_401(client) -> None:
    response = await client.post("/api/internal/mcp-token")
    assert response.status_code == 401


async def test_mcp_token_503_when_mcp_disabled(mcp_client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "mcp_enabled", False)
    response = await mcp_client.post("/api/internal/mcp-token")
    assert response.status_code == 503
    assert response.json()["detail"] == "mcp_unavailable"


async def test_mcp_token_503_without_jwt_secret(mcp_client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "jwt_secret_key", "")
    response = await mcp_client.post("/api/internal/mcp-token")
    assert response.status_code == 503
    assert response.json()["detail"] == "mcp_unavailable"


APP_TOKEN = "ghs_test" + "z" * 32
APP_EXPIRY = datetime(2026, 12, 4, 13, 0, tzinfo=UTC)


class FakeApp:
    def __init__(self, result: InstallationToken | None | Exception) -> None:
        self.result = result
        self.repos: list[str] = []

    async def repo_token(self, repo: str) -> InstallationToken | None:
        self.repos.append(repo)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def use_app():
    def install(result: InstallationToken | None | Exception) -> FakeApp:
        fake = FakeApp(result)
        fastapi_app.dependency_overrides[get_cerebro_app_client] = lambda: fake
        return fake

    yield install
    fastapi_app.dependency_overrides.pop(get_cerebro_app_client, None)


def _minted() -> InstallationToken:
    return InstallationToken(token=APP_TOKEN, expires_at=APP_EXPIRY)


async def _get_token(client: AsyncClient, project: ProjectDB):
    return await client.get(
        f"/api/internal/projects/{project.id}/github-token", params={"reason": "job-7"}
    )


async def test_github_token_from_app(service_client, db_session, project, use_app, caplog) -> None:
    await _with_token(db_session, project, date.today() + timedelta(days=5))
    fake = use_app(_minted())
    with caplog.at_level(logging.DEBUG):
        response = await _get_token(service_client, project)
    assert response.status_code == 200
    assert response.json() == {
        "token": APP_TOKEN,
        "expires_at": "2026-12-04T13:00:00Z",
        "source": "app",
    }
    assert response.headers["cache-control"] == "no-store"
    assert fake.repos == ["acme/alpha"]
    (row,) = await _audit_rows(db_session)
    assert (row.outcome, row.source, row.reason) == ("delivered", "app", "job-7")
    assert "github_app_token_minted" in caplog.text
    assert APP_TOKEN not in caplog.text
    assert TOKEN not in caplog.text


async def test_github_token_app_ignores_expired_project_token(
    service_client, db_session, project, use_app
) -> None:
    await _with_token(db_session, project, date.today() - timedelta(days=1))
    use_app(_minted())
    response = await _get_token(service_client, project)
    assert response.status_code == 200
    assert response.json()["source"] == "app"


async def test_github_token_not_installed_falls_back(
    service_client, db_session, project, use_app
) -> None:
    await _with_token(db_session, project, date(2030, 1, 2))
    use_app(None)
    response = await _get_token(service_client, project)
    assert response.json() == {
        "token": TOKEN,
        "expires_at": "2030-01-02",
        "source": "project_token",
    }
    (row,) = await _audit_rows(db_session)
    assert (row.outcome, row.source) == ("delivered", "project_token")


async def test_github_token_app_error_falls_back(
    service_client, db_session, project, use_app, caplog
) -> None:
    await _with_token(db_session, project, None)
    use_app(GithubAppError("token request failed with HTTP 502"))
    with caplog.at_level(logging.DEBUG):
        response = await _get_token(service_client, project)
    assert response.status_code == 200
    assert response.json()["source"] == "project_token"
    assert "github_app_token_failed" in caplog.text
    assert TOKEN not in caplog.text


async def test_github_token_app_error_without_fallback_502_audited(
    service_client, db_session, project, use_app, caplog
) -> None:
    use_app(GithubAppError("token request failed with HTTP 502"))
    with caplog.at_level(logging.DEBUG):
        response = await _get_token(service_client, project)
    assert response.status_code == 502
    assert response.json() == {"detail": "github_unavailable"}
    (row,) = await _audit_rows(db_session)
    assert (row.outcome, row.source, row.caller) == ("failed", "app", "cerebro")
    assert "github_token_unavailable" in caplog.text


async def test_github_token_not_installed_and_no_project_token_404(
    service_client, db_session, project, use_app
) -> None:
    use_app(None)
    response = await _get_token(service_client, project)
    assert response.status_code == 404
    assert response.json()["detail"] == "token_not_configured"
    assert await _audit_rows(db_session) == []


async def test_github_token_real_app_client_from_settings(
    service_client, db_session, project, monkeypatch, respx_mock
) -> None:
    """The default dependency builds the App client from settings and calls GitHub."""
    from cryptography.hazmat.primitives import serialization  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: PLC0415

    pem = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        .decode()
    )
    monkeypatch.setattr(get_settings(), "cerebro_github_app_id", "12345")
    monkeypatch.setattr(
        get_settings(),
        "cerebro_github_app_private_key_b64",
        base64.b64encode(pem.encode()).decode(),
    )
    respx_mock.route(host="test").pass_through()
    respx_mock.get(f"{GITHUB_API}/repos/acme/alpha/installation").respond(200, json={"id": 9})
    respx_mock.post(f"{GITHUB_API}/app/installations/9/access_tokens").respond(
        201, json={"token": APP_TOKEN, "expires_at": "2026-12-04T13:00:00Z"}
    )
    response = await _get_token(service_client, project)
    assert response.status_code == 200
    assert response.json()["source"] == "app"
    assert response.json()["token"] == APP_TOKEN
