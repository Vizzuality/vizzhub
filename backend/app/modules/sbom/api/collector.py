"""Endpoints for the central SBOM collector, authenticated by its GitHub OIDC token."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Request, Response, status

from app.core.api.deps import DBSession, limiter
from app.modules.sbom.api.ingest import rejected_http, verify_request
from app.modules.sbom.models import SbomRepositoryDB
from app.modules.sbom.schemas import CollectorFailure, CollectorJob, IngestResult
from app.modules.sbom.services import collector_service, ingest_service
from app.modules.sbom.services.ingest_service import IngestRejectedError

logger = structlog.get_logger()

router = APIRouter()

MAX_JOBS = 50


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
        logger.warning("sbom_rejected", reason=exc.reason, status_code=exc.status_code)
        raise rejected_http(exc) from None
    return await collector_service.pending_jobs(db, datetime.now(UTC), limit)


def _event_id(value: str | None) -> UUID:
    try:
        return UUID(value or "")
    except ValueError:
        raise IngestRejectedError(400, "invalid_event") from None


@router.post(
    "/collector/uploads",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": IngestResult, "description": "Duplicate upload of a known build"},
        400: {
            "description": (
                "Invalid headers, event, fidelity, gzip, JSON or CycloneDX document, "
                "or a component the deploy does not expect (unexpected_component)"
            )
        },
        401: {"description": "Missing or invalid GitHub OIDC token"},
        403: {"description": "Not the collector workflow, or an action-mode deploy"},
        404: {
            "description": (
                "Unknown, finished or stale (past the lookback) deploy event, "
                "or repository without a live project"
            )
        },
        409: {"description": "Repository name pinned to another repository id"},
        413: {"description": "Body, decompressed body or component count over the limit"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "GitHub signing keys unavailable"},
    },
)
@limiter.limit("30/minute")
async def upload_sbom(request: Request, response: Response, db: DBSession) -> IngestResult:
    context: dict[str, Any] = {}
    try:
        claims = await verify_request(request)
        collector_service.require_collector(claims)
        event = await collector_service.collector_event(
            db, _event_id(request.headers.get("x-sbom-deploy-event"))
        )
        context.update(event_id=str(event.id), repository_id=event.repository_id)
        fidelity = request.headers.get("x-sbom-fidelity", "").strip()
        if fidelity not in collector_service.COLLECTOR_FIDELITIES:
            raise IngestRejectedError(400, "invalid_fidelity")
        parsed_headers = ingest_service.parse_headers(request.headers)
        context["component"] = parsed_headers.component
        wanted = await collector_service.expected_for_upload(db, event, parsed_headers.component)
        headers = replace(parsed_headers, expected_components=sorted(wanted))
        body = await ingest_service.read_gzip_body(
            request.stream(), request.headers.get("content-length")
        )
        parsed = await ingest_service.parse_body(body)
        stored = await db.get(SbomRepositoryDB, event.repository_id)
        target = ingest_service.collector_target(
            claims, event, fidelity, stored.full_name if stored else None
        )
        outcome = await ingest_service.ingest(db, target, headers, body, parsed)
    except IngestRejectedError as exc:
        logger.warning("sbom_rejected", reason=exc.reason, status_code=exc.status_code, **context)
        raise rejected_http(exc) from None

    if outcome.duplicate:
        response.status_code = status.HTTP_200_OK
    return IngestResult(
        document_id=outcome.document_id,
        duplicate=outcome.duplicate,
        project_ids=outcome.project_ids,
    )


@router.post(
    "/collector/failures",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"description": "Invalid body"},
        401: {"description": "Missing or invalid GitHub OIDC token"},
        403: {"description": "Not the collector workflow, or an action-mode deploy"},
        404: {"description": "Unknown, finished or stale deploy event"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "GitHub signing keys unavailable"},
    },
)
@limiter.limit("30/minute")
async def report_failure(
    request: Request, response: Response, db: DBSession, payload: CollectorFailure
) -> None:
    try:
        claims = await verify_request(request)
        collector_service.require_collector(claims)
        event = await collector_service.collector_event(db, payload.event_id)
        await collector_service.expected_for_upload(db, event, payload.component)
    except IngestRejectedError as exc:
        logger.warning("sbom_rejected", reason=exc.reason, status_code=exc.status_code)
        raise rejected_http(exc) from None
    attempts = await collector_service.record_failure(db, event, payload.component, payload.error)
    logger.warning(
        "sbom_collector_failed",
        event_id=str(event.id),
        repository_id=event.repository_id,
        component=payload.component,
        attempts=attempts,
    )
