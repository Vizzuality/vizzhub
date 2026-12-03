"""Endpoints for the central SBOM collector, authenticated by its GitHub OIDC token."""

from datetime import UTC, datetime
from typing import Annotated

import structlog
from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.core.api.deps import DBSession, limiter
from app.modules.sbom.api.ingest import verify_request
from app.modules.sbom.schemas import CollectorJob
from app.modules.sbom.services import collector_service
from app.modules.sbom.services.ingest_service import IngestRejectedError

logger = structlog.get_logger()

router = APIRouter()

MAX_JOBS = 50


def reject(exc: IngestRejectedError) -> HTTPException:
    logger.warning("sbom_collector_rejected", reason=exc.reason, status_code=exc.status_code)
    return HTTPException(
        status_code=exc.status_code,
        detail=exc.reason,
        headers=(
            {"WWW-Authenticate": "Bearer"}
            if exc.status_code == status.HTTP_401_UNAUTHORIZED
            else None
        ),
    )


@router.get(
    "/collector/jobs",
    responses={
        400: {"description": "Invalid limit"},
        401: {"description": "Missing or invalid GitHub OIDC token"},
        403: {"description": "Token is not the configured collector workflow (not_collector)"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "GitHub signing keys unavailable"},
    },
)
@limiter.limit("30/minute")
async def list_jobs(
    request: Request,
    response: Response,
    db: DBSession,
    limit: Annotated[int, Query(ge=1, le=MAX_JOBS)] = 10,
) -> list[CollectorJob]:
    try:
        claims = await verify_request(request)
        collector_service.require_collector(claims)
    except IngestRejectedError as exc:
        raise reject(exc) from None
    return await collector_service.pending_jobs(db, datetime.now(UTC), limit)
