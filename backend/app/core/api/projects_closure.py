"""Signed closure document for finished projects (ISO 9001 §8.6)."""

from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.api.deps import DBSession
from app.core.auth import TokenData
from app.core.permissions import Action, require_permission
from app.core.services.project_closure import (
    ClosureDocument,
    ClosureDocumentUnavailableError,
    build_closure_document,
)

logger = structlog.get_logger()

router = APIRouter()

# Lists the project's invoices, so it needs the same permission as the invoices card.
TrackerManager = Annotated[TokenData, Depends(require_permission(Action.TRACKER_MANAGE))]


@router.get(
    "/{project_id}/closure-document",
    responses={
        404: {"description": "Project not found"},
        409: {"description": "Project is not finished or was closed before 2026-05-07"},
    },
)
async def get_closure_document(
    project_id: UUID, db: DBSession, user: TrackerManager
) -> ClosureDocument:
    try:
        document = await build_closure_document(db, project_id)
    except ClosureDocumentUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Closure documents exist only for projects closed on or after 2026-05-07.",
        ) from exc
    logger.info("closure_document_generated", project_id=str(project_id), user_id=user.user_id)
    return document
