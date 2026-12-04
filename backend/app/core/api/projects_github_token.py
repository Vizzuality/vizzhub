"""Per-project GitHub token (/api/projects/{project_id}/github-token), write-only."""

from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.api.deps import DBSession, get_project_or_404
from app.core.auth import TokenData
from app.core.models.project_github_token import GithubTokenStatus, GithubTokenUpdate
from app.core.permissions.actions import Action
from app.core.permissions.dependencies import require_permission
from app.core.services import project_github_token_service as service

logger = structlog.get_logger()

router = APIRouter()

SecretsManager = Annotated[TokenData, Depends(require_permission(Action.PROJECTS_MANAGE_SECRETS))]


@router.get("/{project_id}/github-token", responses={404: {"description": "Project not found"}})
async def get_github_token_status(
    project_id: UUID, db: DBSession, current_user: SecretsManager
) -> GithubTokenStatus:
    await get_project_or_404(db, project_id)
    return await service.get_status(db, project_id) or GithubTokenStatus(configured=False)


@router.put("/{project_id}/github-token", responses={404: {"description": "Project not found"}})
async def set_github_token(
    project_id: UUID, payload: GithubTokenUpdate, db: DBSession, current_user: SecretsManager
) -> GithubTokenStatus:
    await get_project_or_404(db, project_id)
    return await service.set_token(
        db, project_id, payload.token, payload.expires_at, UUID(current_user.user_id)
    )


@router.delete(
    "/{project_id}/github-token",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"description": "Project or token not found"}},
)
async def delete_github_token(
    project_id: UUID, db: DBSession, current_user: SecretsManager
) -> Response:
    await get_project_or_404(db, project_id)
    current = await service.get_status(db, project_id)
    if current is None or not await service.delete_token(db, project_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    logger.info(
        "project_github_token_deleted",
        project_id=str(project_id),
        user_id=current_user.user_id,
        last4=current.last4,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
