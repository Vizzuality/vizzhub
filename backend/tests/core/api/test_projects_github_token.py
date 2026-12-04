"""Per-project GitHub token: write-only from the back office."""

from collections.abc import AsyncGenerator
from datetime import date
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import TokenData, get_current_user
from app.core.models.project import ProjectDB
from app.core.models.project_github_token import ProjectGithubTokenDB
from app.core.models.user import UserDB
from app.core.permissions.roles import ROLE_PERMISSIONS
from app.core.services import project_github_token_service as service
from app.core.token_encryption import decrypt_token
from app.main import app
from tests.conftest import DEFAULT_PROGRAM_ID

pytestmark = pytest.mark.asyncio

TOKEN = "ghp_test" + "x" * 32
ADMIN_ID = UUID("00000000-0000-0000-0000-0000000000a1")


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program on create."""


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession) -> UserDB:
    user = UserDB(id=ADMIN_ID, email="tok-admin@test.com", first_name="Ada", last_name="Min")
    db_session.add(user)
    await db_session.commit()
    return user


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> ProjectDB:
    project = ProjectDB(
        id=uuid4(), name="Token Project", code="TKN", program_id=UUID(DEFAULT_PROGRAM_ID)
    )
    db_session.add(project)
    await db_session.commit()
    return project


@pytest_asyncio.fixture
async def admin_client(client: AsyncClient, admin_user: UserDB) -> AsyncGenerator[AsyncClient]:
    async def mock_user() -> TokenData:
        return TokenData(
            user_id=str(ADMIN_ID), email="tok-admin@test.com", roles=["admin"], permissions=["*"]
        )

    app.dependency_overrides[get_current_user] = mock_user
    yield client
    app.dependency_overrides.pop(get_current_user, None)


@pytest_asyncio.fixture
async def manager_client(client: AsyncClient) -> AsyncGenerator[AsyncClient]:
    async def mock_user() -> TokenData:
        perms = sorted(ROLE_PERMISSIONS["user"] | ROLE_PERMISSIONS["manager"])
        return TokenData(
            user_id="00000000-0000-0000-0000-0000000000b1",
            email="mgr@test.com",
            roles=["user", "manager"],
            permissions=perms,
        )

    app.dependency_overrides[get_current_user] = mock_user
    yield client
    app.dependency_overrides.pop(get_current_user, None)


def _url(project: ProjectDB) -> str:
    return f"/api/projects/{project.id}/github-token"


async def test_put_then_get_never_returns_token(admin_client: AsyncClient, project: ProjectDB):
    r = await admin_client.put(_url(project), json={"token": TOKEN, "expires_at": "2027-06-01"})
    assert r.status_code == 200
    assert "ghp_test" not in r.text
    assert r.json()["last4"] == "xxxx"
    resp = await admin_client.get(_url(project))
    assert "ghp_test" not in resp.text
    g = resp.json()
    assert g["configured"] is True
    assert g["expires_at"] == "2027-06-01"
    assert g["updated_by_name"] == "Ada Min"


async def test_get_unconfigured(admin_client: AsyncClient, project: ProjectDB):
    r = await admin_client.get(_url(project))
    assert r.status_code == 200
    assert r.json() == {
        "configured": False,
        "last4": None,
        "expires_at": None,
        "updated_at": None,
        "updated_by_name": None,
    }


async def test_stored_value_is_encrypted(
    admin_client: AsyncClient, db_session: AsyncSession, project: ProjectDB
):
    await admin_client.put(_url(project), json={"token": TOKEN})
    row = (
        await db_session.execute(
            select(ProjectGithubTokenDB).where(ProjectGithubTokenDB.project_id == project.id)
        )
    ).scalar_one()
    assert row.token_encrypted != TOKEN
    assert TOKEN not in row.token_encrypted
    assert decrypt_token(row.token_encrypted) == TOKEN
    assert row.created_by == ADMIN_ID


async def test_put_replaces_existing(admin_client: AsyncClient, project: ProjectDB):
    await admin_client.put(_url(project), json={"token": TOKEN})
    other = "ghp_test" + "y" * 32
    r = await admin_client.put(_url(project), json={"token": other, "expires_at": None})
    assert r.json()["last4"] == "yyyy"


@pytest.mark.parametrize("method", ["get", "put", "delete"])
async def test_manager_without_permission_gets_403(
    manager_client: AsyncClient, project: ProjectDB, method: str
):
    kwargs = {"json": {"token": TOKEN}} if method == "put" else {}
    r = await manager_client.request(method, _url(project), **kwargs)
    assert r.status_code == 403


@pytest.mark.parametrize(
    "token", ["short", "ghp_test" + "x" * 5, "ghp_test with space" + "x" * 20, " " * 30]
)
async def test_invalid_token_400(admin_client: AsyncClient, project: ProjectDB, token: str):
    r = await admin_client.put(_url(project), json={"token": token})
    assert r.status_code == 400


async def test_token_is_stripped(admin_client: AsyncClient, project: ProjectDB):
    r = await admin_client.put(_url(project), json={"token": f"  {TOKEN}\n"})
    assert r.status_code == 200
    assert r.json()["last4"] == "xxxx"


async def test_delete_then_get_unconfigured(admin_client: AsyncClient, project: ProjectDB):
    await admin_client.put(_url(project), json={"token": TOKEN})
    assert (await admin_client.delete(_url(project))).status_code == 204
    assert (await admin_client.get(_url(project))).json()["configured"] is False
    assert (await admin_client.delete(_url(project))).status_code == 404


async def test_missing_project_404(admin_client: AsyncClient):
    url = f"/api/projects/{uuid4()}/github-token"
    assert (await admin_client.get(url)).status_code == 404
    assert (await admin_client.put(url, json={"token": TOKEN})).status_code == 404
    assert (await admin_client.delete(url)).status_code == 404


async def test_project_detail_payload_has_no_token_fields(
    admin_client: AsyncClient, project: ProjectDB
):
    await admin_client.put(_url(project), json={"token": TOKEN})
    r = await admin_client.get(f"/api/projects/{project.id}")
    assert r.status_code == 200
    assert "github_token" not in r.text
    assert "token_encrypted" not in r.text
    assert "ghp_test" not in r.text


async def test_logs_never_contain_token(
    admin_client: AsyncClient, project: ProjectDB, caplog: pytest.LogCaptureFixture
):
    caplog.set_level("DEBUG")
    await admin_client.put(_url(project), json={"token": TOKEN})
    await admin_client.delete(_url(project))
    assert TOKEN not in caplog.text
    assert "project_github_token_set" in caplog.text
    assert "project_github_token_deleted" in caplog.text


async def test_project_delete_drops_token_keeps_audit(
    admin_client: AsyncClient, db_session: AsyncSession, project: ProjectDB
):
    await admin_client.put(_url(project), json={"token": TOKEN})
    await db_session.execute(
        text(
            "INSERT INTO github_token_access_log (project_id, caller, reason, outcome) "
            "VALUES (:p, 'cerebro', 'test', 'delivered')"
        ),
        {"p": project.id},
    )
    await db_session.commit()
    await db_session.execute(text("DELETE FROM projects WHERE id = :p"), {"p": project.id})
    await db_session.commit()
    tokens = (
        await db_session.execute(text("SELECT count(*) FROM project_github_tokens"))
    ).scalar_one()
    assert tokens == 0
    audit = (
        await db_session.execute(text("SELECT project_id, caller FROM github_token_access_log"))
    ).all()
    assert [tuple(row) for row in audit] == [(None, "cerebro")]


async def test_reveal_returns_plaintext_and_expiry(
    db_session: AsyncSession, project: ProjectDB, admin_user: UserDB
):
    assert await service.reveal(db_session, project.id) is None
    await service.set_token(db_session, project.id, SecretStr(TOKEN), date(2027, 6, 1), ADMIN_ID)
    revealed = await service.reveal(db_session, project.id)
    assert revealed is not None
    assert revealed.token.get_secret_value() == TOKEN
    assert revealed.expires_at == date(2027, 6, 1)
    assert TOKEN not in repr(revealed)


@pytest.mark.parametrize("bad", ["ghp_test\n" + "x" * 5 + " " + "z" * 30, "ghp_testshort"])
async def test_invalid_put_never_logs_token(
    admin_client: AsyncClient,
    project: ProjectDB,
    caplog: pytest.LogCaptureFixture,
    bad: str,
):
    caplog.set_level("DEBUG")
    r = await admin_client.put(_url(project), json={"token": bad})
    assert r.status_code == 400
    assert "request_validation_failed" in caplog.text
    assert "ghp_test" not in caplog.text
    assert "zzzz" not in caplog.text


@pytest.mark.asyncio
async def test_github_repo_change_is_logged(
    admin_client: AsyncClient, project: ProjectDB, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    with caplog.at_level(logging.INFO):
        first = await admin_client.patch(
            f"/api/projects/{project.id}", json={"github_repo": "acme/one"}
        )
        same = await admin_client.patch(
            f"/api/projects/{project.id}", json={"github_repo": "acme/one"}
        )
        second = await admin_client.patch(
            f"/api/projects/{project.id}", json={"github_repo": "acme/two"}
        )
    assert first.status_code == same.status_code == second.status_code == 200
    changed = [
        r.msg
        for r in caplog.records
        if isinstance(r.msg, dict) and r.msg.get("event") == "project_github_repo_changed"
    ]
    assert [(c["old_repo"], c["new_repo"]) for c in changed] == [
        (None, "acme/one"),
        ("acme/one", "acme/two"),
    ]
    assert all(c["project_id"] == str(project.id) for c in changed)
    assert all(c["user_id"] == str(ADMIN_ID) for c in changed)
