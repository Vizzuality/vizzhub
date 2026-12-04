"""GitHub token resolution: Cerebro App first, then the per-project token, else nothing."""

import logging
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.core.services import project_github_token_service as token_service
from app.core.services.github_app_client import GithubAppError, InstallationToken
from app.core.services.github_token_resolver import (
    GithubUnavailableError,
    ResolvedToken,
    resolve_github_token,
)
from tests.conftest import DEFAULT_PROGRAM_ID

pytestmark = pytest.mark.asyncio

APP_TOKEN = "ghs_test" + "b" * 32
PROJECT_TOKEN = "ghp_test" + "c" * 32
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


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program."""


async def _project(db: AsyncSession, github_repo: str | None = "acme/app") -> ProjectDB:
    project = ProjectDB(
        id=uuid4(),
        name="Resolver",
        code="RES",
        program_id=UUID(DEFAULT_PROGRAM_ID),
        status=ProjectStatus.LIVE,
        github_repo=github_repo,
    )
    db.add(project)
    await db.commit()
    return project


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> ProjectDB:
    return await _project(db_session)


async def _store_project_token(db: AsyncSession, project: ProjectDB) -> None:
    await token_service.set_token(db, project.id, SecretStr(PROJECT_TOKEN), date(2030, 1, 1), None)
    await db.commit()


def _installed() -> FakeApp:
    return FakeApp(InstallationToken(token=APP_TOKEN, expires_at=APP_EXPIRY))


async def test_app_token_wins_when_installed(db_session, project, caplog) -> None:
    await _store_project_token(db_session, project)
    app = _installed()
    with caplog.at_level(logging.DEBUG):
        resolved = await resolve_github_token(db_session, project, app)
    assert resolved == ResolvedToken(token=APP_TOKEN, expires_at=APP_EXPIRY, source="app")
    assert app.repos == ["acme/app"]
    assert APP_TOKEN not in repr(resolved)
    assert "github_app_token_minted" in caplog.text
    assert APP_TOKEN not in caplog.text


async def test_not_installed_falls_back_to_project_token(db_session, project) -> None:
    await _store_project_token(db_session, project)
    resolved = await resolve_github_token(db_session, project, FakeApp(None))
    assert resolved == ResolvedToken(
        token=PROJECT_TOKEN, expires_at=date(2030, 1, 1), source="project_token"
    )


@pytest.mark.parametrize("error", [GithubAppError("HTTP 502"), httpx.ConnectTimeout("t")])
async def test_app_error_falls_back_to_project_token(db_session, project, caplog, error) -> None:
    await _store_project_token(db_session, project)
    with caplog.at_level(logging.DEBUG):
        resolved = await resolve_github_token(db_session, project, FakeApp(error))
    assert resolved is not None
    assert resolved.source == "project_token"
    assert "github_app_token_failed" in caplog.text
    assert type(error).__name__ in caplog.text
    assert PROJECT_TOKEN not in caplog.text


async def test_app_error_without_project_token_is_unavailable(db_session, project) -> None:
    with pytest.raises(GithubUnavailableError):
        await resolve_github_token(db_session, project, FakeApp(GithubAppError("HTTP 500")))


async def test_no_app_uses_project_token(db_session, project) -> None:
    await _store_project_token(db_session, project)
    resolved = await resolve_github_token(db_session, project, None)
    assert resolved is not None
    assert resolved.source == "project_token"


@pytest.mark.parametrize("repo", [None, ""])
async def test_project_without_repo_never_calls_app(db_session, repo) -> None:
    project = await _project(db_session, github_repo=repo)
    app = _installed()
    assert await resolve_github_token(db_session, project, app) is None
    assert app.repos == []


async def test_nothing_configured_resolves_to_none(db_session, project) -> None:
    assert await resolve_github_token(db_session, project, FakeApp(None)) is None
