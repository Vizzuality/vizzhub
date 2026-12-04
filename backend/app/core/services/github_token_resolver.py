"""Single entry point for a project's GitHub write token.

Order: a Cerebro App installation token narrowed to the project's repo, else the
per-project token, else nothing. Tokens only travel inside repr-masked types.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.core.services import project_github_token_service as token_service
from app.core.services.github_app_client import GithubAppClient, GithubAppError

logger = structlog.get_logger()

TokenSource = Literal["app", "project_token"]


@dataclass(frozen=True)
class ResolvedToken:
    token: str = field(repr=False)
    expires_at: datetime | date | None
    source: TokenSource


class GithubUnavailableError(Exception):
    """GitHub failed while minting and there is no per-project token to fall back to."""


async def _project_token(db: AsyncSession, project: ProjectDB) -> ResolvedToken | None:
    revealed = await token_service.reveal(db, project.id)
    if revealed is None:
        return None
    return ResolvedToken(
        token=revealed.token.get_secret_value(),
        expires_at=revealed.expires_at,
        source="project_token",
    )


async def resolve_github_token(
    db: AsyncSession, project: ProjectDB, app: GithubAppClient | None
) -> ResolvedToken | None:
    repo = project.github_repo
    if app is None or not repo:
        return await _project_token(db, project)
    try:
        minted = await app.repo_token(repo)
    except (GithubAppError, httpx.HTTPError) as exc:
        logger.warning(
            "github_app_token_failed",
            repo=repo,
            project_id=str(project.id),
            error=type(exc).__name__,
        )
        fallback = await _project_token(db, project)
        if fallback is None:
            raise GithubUnavailableError from None
        return fallback
    if minted is None:
        return await _project_token(db, project)
    logger.info(
        "github_app_token_minted",
        repo=repo,
        project_id=str(project.id),
        expires_at=minted.expires_at.isoformat(),
    )
    return ResolvedToken(token=minted.token, expires_at=minted.expires_at, source="app")
