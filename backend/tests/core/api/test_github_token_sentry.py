"""The GitHub token never reaches Sentry, even when a request fails with the token in flight."""

import json
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
import sentry_sdk
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.api.internal import get_cerebro_app_client
from app.core.auth import TokenData, get_current_user
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.services import project_github_token_service as token_service
from app.core.services.github_app_client import InstallationToken
from app.core.services.service_credential_service import SCOPE_GITHUB_TOKEN_READ, create_credential
from app.database import get_db
from app.main import app, sentry_options
from tests.conftest import DEFAULT_PROGRAM_ID

pytestmark = pytest.mark.asyncio

TOKEN = "ghp_test" + "s" * 32
APP_TOKEN = "ghs_test" + "t" * 32
ADMIN_ID = "00000000-0000-0000-0000-0000000000a1"


class _ListTransport(Transport):
    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        for item in envelope.items:
            if item.headers.get("type") == "event" and item.payload.json is not None:
                self.events.append(item.payload.json)


def _init_sentry(**overrides: Any) -> _ListTransport:
    transport = _ListTransport()
    sentry_sdk.init(
        dsn="https://public@sentry.invalid/1",
        transport=transport,
        **{**sentry_options(), **overrides},
    )
    return transport


@pytest.fixture
def reset_sentry() -> Generator[None]:
    yield
    sentry_sdk.init()  # no DSN: disables the client again for the rest of the suite


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program."""


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> ProjectDB:
    db_session.add(UserDB(id=UUID(ADMIN_ID), email="sentry-admin@test.com"))
    project = ProjectDB(
        id=uuid4(),
        name="Sentry Project",
        code="SEN",
        program_id=UUID(DEFAULT_PROGRAM_ID),
        status=ProjectStatus.LIVE,
        github_repo="acme/sentry",
    )
    db_session.add(project)
    await db_session.commit()
    return project


@pytest_asyncio.fixture
async def raw_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient]:
    """Client that lets the app turn crashes into 500s, as in production."""

    async def override_get_db() -> AsyncGenerator[AsyncSession]:
        yield db_session

    async def admin() -> TokenData:
        return TokenData(user_id=ADMIN_ID, email="a@test.com", roles=["admin"], permissions=["*"])

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = admin
    from app.core.api.deps import limiter  # noqa: PLC0415

    limiter.reset()
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


def _boom(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("simulated failure")


async def _async_boom(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("simulated failure")


def _app_frame_vars(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    frames = [
        frame
        for event in events
        for value in event.get("exception", {}).get("values", [])
        for frame in (value.get("stacktrace") or {}).get("frames", [])
    ]
    return [f.get("vars", {}) for f in frames if (f.get("module") or "").startswith("app.")]


async def _put_failing(raw_client: AsyncClient, project: ProjectDB) -> None:
    response = await raw_client.put(
        f"/api/projects/{project.id}/github-token", json={"token": TOKEN}
    )
    assert response.status_code == 500


async def test_put_crash_event_has_no_token(raw_client, project, monkeypatch, reset_sentry) -> None:
    transport = _init_sentry()
    monkeypatch.setattr(token_service, "encrypt_token", _boom)
    await _put_failing(raw_client, project)
    sentry_sdk.flush()
    assert transport.events, "the crash must reach Sentry for this test to mean anything"
    assert TOKEN not in json.dumps(transport.events)


async def test_internal_delivery_crash_event_has_no_token(
    raw_client, db_session, project, monkeypatch, reset_sentry
) -> None:
    transport = _init_sentry()
    await _get_failing_after_reveal(raw_client, db_session, project, monkeypatch)
    sentry_sdk.flush()
    assert transport.events
    assert TOKEN not in json.dumps(transport.events)


async def _get_failing_after_reveal(
    raw_client: AsyncClient, db_session: AsyncSession, project: ProjectDB, monkeypatch
) -> None:
    await token_service.set_token(db_session, project.id, SecretStr(TOKEN), date(2030, 1, 1), None)
    await db_session.commit()
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_GITHUB_TOKEN_READ])
    # The audit commit runs after reveal(): the plaintext is in flight when it fails.
    monkeypatch.setattr(db_session, "commit", _async_boom)
    response = await raw_client.get(
        f"/api/internal/projects/{project.id}/github-token",
        params={"reason": "job-1"},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 500


async def test_put_app_frames_hold_no_plaintext_with_locals_on(
    raw_client, db_session, project, monkeypatch, reset_sentry
) -> None:
    """Second layer: our own frames only ever hold the token masked (SecretStr)."""
    transport = _init_sentry(include_local_variables=True)
    monkeypatch.setattr(db_session, "flush", _async_boom)
    await _put_failing(raw_client, project)
    sentry_sdk.flush()
    app_vars = _app_frame_vars(transport.events)
    assert any("payload" in v for v in app_vars), "expected the endpoint frame's locals"
    assert TOKEN not in json.dumps(app_vars)


async def test_internal_app_frames_hold_no_plaintext_with_locals_on(
    raw_client, db_session, project, monkeypatch, reset_sentry
) -> None:
    transport = _init_sentry(include_local_variables=True)
    await _get_failing_after_reveal(raw_client, db_session, project, monkeypatch)
    sentry_sdk.flush()
    app_vars = _app_frame_vars(transport.events)
    assert any("resolved" in v for v in app_vars), "expected the endpoint frame's locals"
    assert TOKEN not in json.dumps(app_vars)


class _MintingApp:
    async def repo_token(self, repo: str) -> InstallationToken:
        return InstallationToken(token=APP_TOKEN, expires_at=datetime(2026, 12, 4, 13, tzinfo=UTC))


async def _get_failing_after_mint(
    raw_client: AsyncClient, db_session: AsyncSession, project: ProjectDB, monkeypatch
) -> None:
    app.dependency_overrides[get_cerebro_app_client] = _MintingApp
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_GITHUB_TOKEN_READ])
    # The audit commit runs after minting: the App token is in flight when it fails.
    monkeypatch.setattr(db_session, "commit", _async_boom)
    response = await raw_client.get(
        f"/api/internal/projects/{project.id}/github-token",
        params={"reason": "job-1"},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 500


@pytest.mark.parametrize("include_local_variables", [False, True])
async def test_app_token_crash_event_has_no_token(
    raw_client, db_session, project, monkeypatch, reset_sentry, include_local_variables
) -> None:
    transport = _init_sentry(include_local_variables=include_local_variables)
    await _get_failing_after_mint(raw_client, db_session, project, monkeypatch)
    sentry_sdk.flush()
    assert transport.events
    if include_local_variables:
        app_vars = _app_frame_vars(transport.events)
        assert any("resolved" in v for v in app_vars), "expected the endpoint frame's locals"
    assert APP_TOKEN not in json.dumps(transport.events)
