"""Internal read API for service callers (Cerebro), authenticated with service credentials."""

from collections.abc import AsyncGenerator
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.api.deps import DBSession, limiter
from app.core.api.internal_deps import ServiceCaller, require_service_scope, service_rate_key
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.project_github_token import GithubTokenAccessLogDB, ProjectGithubTokenDB
from app.core.models.user import UserDB
from app.core.services.github_app_client import (
    GITHUB_TIMEOUT_SECONDS,
    GithubAppClient,
    cerebro_app_client,
)
from app.core.services.github_token_resolver import (
    GithubUnavailableError,
    TokenSource,
    resolve_github_token,
)
from app.core.services.service_credential_service import (
    SCOPE_GITHUB_TOKEN_READ,
    SCOPE_MCP_READ,
    SCOPE_PROJECTS_READ,
)
from app.core.services.service_mcp_token import mint_service_mcp_token
from app.core.sql_helpers import user_display_name_expr
from app.modules.sbom.public import project_sbom_snapshot

logger = structlog.get_logger()

INTERNAL_PATH_PREFIX = b"/api/internal/"


def _require_literal_internal_path(request: Request) -> None:
    """404 unless the path was requested literally as /api/internal/....

    The internal API is served by the internal ALB; the public ALB answers a fixed 404 for the
    literal /api/internal/ path. That rule matches the still percent-encoded path while
    Starlette routes on the decoded one, so /api/%69nternal/... would slip past the public
    rule yet reach these routes. This guard closes those variants and answers like an unknown
    route so the bypass reveals nothing.
    """
    raw_path = request.scope.get("raw_path") or b""
    if not raw_path.startswith(INTERNAL_PATH_PREFIX):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


router = APIRouter(dependencies=[Depends(_require_literal_internal_path)])

DEFAULT_LIMIT = "60/minute"
TOKEN_LIMIT = "30/minute"
MCP_TOKEN_LIMIT = "10/minute"
MAX_REASON_LENGTH = 500

AUTH_RESPONSES: dict[int | str, dict[str, str]] = {
    401: {"description": "invalid_service_credential"},
    403: {"description": "missing_scope"},
    429: {"description": "Rate limit exceeded"},
}

ProjectsReader = Annotated[ServiceCaller, Depends(require_service_scope(SCOPE_PROJECTS_READ))]
TokenReader = Annotated[ServiceCaller, Depends(require_service_scope(SCOPE_GITHUB_TOKEN_READ))]
McpReader = Annotated[ServiceCaller, Depends(require_service_scope(SCOPE_MCP_READ))]


class InternalProjectSummary(BaseModel):
    id: UUID
    name: str
    code: str | None
    status: str
    github_repo: str | None


class InternalProjectManager(BaseModel):
    name: str
    slack_user_id: str | None


class InternalGithubTokenStatus(BaseModel):
    configured: bool
    expires_at: date | None


class InternalProjectDetail(InternalProjectSummary):
    jira_project_key: str | None
    slack_channel_id: str | None
    project_manager: InternalProjectManager | None
    github_token: InternalGithubTokenStatus


class InternalGithubToken(BaseModel):
    token: str
    # A datetime for App installation tokens (1 h), a date (or none) for project tokens.
    expires_at: datetime | date | None
    source: TokenSource


class InternalMcpToken(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_at: datetime


def _log_call(caller: ServiceCaller, endpoint: str, project_id: UUID | None = None) -> None:
    logger.info(
        "internal_api_called",
        caller=caller.name,
        endpoint=endpoint,
        project_id=str(project_id) if project_id else None,
    )


def _summary(project: ProjectDB) -> InternalProjectSummary:
    return InternalProjectSummary(
        id=project.id,
        name=project.name,
        code=project.code,
        status=project.status,
        github_repo=project.github_repo,
    )


async def _details(db: AsyncSession, projects: list[ProjectDB]) -> list[InternalProjectDetail]:
    manager_ids = {p.project_manager_id for p in projects if p.project_manager_id is not None}
    manager_rows = await db.execute(
        select(UserDB.id, user_display_name_expr(UserDB), UserDB.slack_user_id).where(
            UserDB.id.in_(manager_ids)
        )
    )
    managers = {
        user_id: InternalProjectManager(name=name, slack_user_id=slack_user_id)
        for user_id, name, slack_user_id in manager_rows.tuples()
    }
    token_rows = await db.execute(
        select(ProjectGithubTokenDB.project_id, ProjectGithubTokenDB.expires_at).where(
            ProjectGithubTokenDB.project_id.in_([p.id for p in projects])
        )
    )
    tokens = dict(token_rows.tuples().all())
    return [
        InternalProjectDetail(
            **_summary(p).model_dump(),
            jira_project_key=p.jira_project_key,
            slack_channel_id=p.slack_channel_id,
            project_manager=managers.get(p.project_manager_id),
            github_token=InternalGithubTokenStatus(
                configured=p.id in tokens, expires_at=tokens.get(p.id)
            ),
        )
        for p in projects
    ]


async def _project_or_404(db: AsyncSession, project_id: UUID) -> ProjectDB:
    project = await db.get(ProjectDB, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="project_not_found")
    return project


async def get_cerebro_app_client() -> AsyncGenerator[GithubAppClient | None]:
    """Per-request App client; None when the Cerebro App is not configured."""
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT_SECONDS) as http:
        yield cerebro_app_client(http)


CerebroApp = Annotated[GithubAppClient | None, Depends(get_cerebro_app_client)]


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For", "")
    # A single trusted proxy (the ALB) appends the real client IP, so only the last hop is
    # trustworthy; earlier hops are whatever the caller sent.
    last_hop = forwarded.split(",")[-1].strip()
    if last_hop:
        return last_hop[:64]
    return request.client.host if request.client else None


@router.get("/projects", responses=AUTH_RESPONSES)
@limiter.limit(DEFAULT_LIMIT, key_func=service_rate_key)
async def list_projects(
    request: Request,
    db: DBSession,
    caller: ProjectsReader,
    slack_channel_id: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
) -> list[InternalProjectDetail]:
    _log_call(caller, "list_projects")
    query = (
        select(ProjectDB)
        .where(
            ProjectDB.status == ProjectStatus.LIVE.value,
            ProjectDB.github_repo.is_not(None),
            ProjectDB.github_repo != "",
        )
        .order_by(ProjectDB.name)
    )
    if slack_channel_id is not None:
        query = query.where(ProjectDB.slack_channel_id == slack_channel_id)
    return await _details(db, list((await db.execute(query)).scalars()))


@router.get(
    "/projects/{project_id}",
    responses={**AUTH_RESPONSES, 404: {"description": "project_not_found"}},
)
@limiter.limit(DEFAULT_LIMIT, key_func=service_rate_key)
async def get_project(
    request: Request, project_id: UUID, db: DBSession, caller: ProjectsReader
) -> InternalProjectDetail:
    _log_call(caller, "get_project", project_id)
    project = await _project_or_404(db, project_id)
    return (await _details(db, [project]))[0]


@router.get(
    "/projects/{project_id}/sbom",
    responses={**AUTH_RESPONSES, 404: {"description": "project_not_found"}},
)
@limiter.limit(DEFAULT_LIMIT, key_func=service_rate_key)
async def get_project_sbom(
    request: Request,
    project_id: UUID,
    db: DBSession,
    caller: ProjectsReader,
    component: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    _log_call(caller, "get_project_sbom", project_id)
    await _project_or_404(db, project_id)
    return await project_sbom_snapshot(db, project_id, component, page, page_size)


@router.get(
    "/projects/{project_id}/github-token",
    responses={
        **AUTH_RESPONSES,
        400: {"description": "A reason of 1-500 characters is required"},
        404: {"description": "project_not_found or token_not_configured"},
        410: {"description": "token_expired"},
        502: {"description": "github_unavailable"},
    },
)
@limiter.limit(TOKEN_LIMIT, key_func=service_rate_key)
async def get_project_github_token(
    request: Request,
    project_id: UUID,
    response: Response,
    db: DBSession,
    caller: TokenReader,
    app_client: CerebroApp,
    reason: str = "",
) -> InternalGithubToken:
    _log_call(caller, "get_project_github_token", project_id)
    reason = reason.strip()
    if not reason or len(reason) > MAX_REASON_LENGTH:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid_reason")
    project = await _project_or_404(db, project_id)

    def audit(outcome: str, source: TokenSource) -> None:
        db.add(
            GithubTokenAccessLogDB(
                project_id=project_id,
                caller=caller.name,
                reason=reason,
                outcome=outcome,
                source=source,
                ip=_client_ip(request),
            )
        )

    try:
        resolved = await resolve_github_token(db, project, app_client)
    except GithubUnavailableError:
        audit("failed", "app")
        # Persist the audit row before raising: the request session rolls back on errors.
        await db.commit()
        logger.error("github_token_unavailable", project_id=str(project_id), caller=caller.name)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="github_unavailable"
        ) from None
    if resolved is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="token_not_configured")
    expires_at = resolved.expires_at
    # Only per-project tokens carry a user-set expiry date; App tokens are freshly minted.
    expired = (
        resolved.source == "project_token" and expires_at is not None and expires_at < date.today()
    )
    audit("expired" if expired else "delivered", resolved.source)
    await db.commit()
    if expired:
        logger.warning(
            "project_github_token_expired",
            project_id=str(project_id),
            caller=caller.name,
            expires_at=expires_at.isoformat() if expires_at else None,
        )
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="token_expired")
    logger.info(
        "project_github_token_delivered",
        project_id=str(project_id),
        caller=caller.name,
        source=resolved.source,
        reason_length=len(reason),
    )
    response.headers["Cache-Control"] = "no-store"
    return InternalGithubToken(token=resolved.token, expires_at=expires_at, source=resolved.source)


@router.post(
    "/mcp-token",
    responses={**AUTH_RESPONSES, 503: {"description": "mcp_unavailable"}},
)
@limiter.limit(MCP_TOKEN_LIMIT, key_func=service_rate_key)
async def issue_mcp_token(
    request: Request, response: Response, caller: McpReader
) -> InternalMcpToken:
    _log_call(caller, "issue_mcp_token")
    settings = get_settings()
    if not settings.mcp_enabled or not settings.jwt_secret_key:
        logger.warning("service_mcp_token_unavailable", caller=caller.name)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="mcp_unavailable"
        )
    # Same secret the MCP token verifier is built with in main.py.
    token, expires_at = mint_service_mcp_token(caller.name, settings.jwt_secret_key)
    logger.info("service_mcp_token_issued", caller=caller.name, expires_at=expires_at.isoformat())
    response.headers["Cache-Control"] = "no-store"
    return InternalMcpToken(access_token=token, expires_at=expires_at)
