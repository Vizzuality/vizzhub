"""Public SBOM ingestion endpoint, authenticated only by a GitHub Actions OIDC token."""

from typing import Any

import structlog
from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.api.deps import DBSession, limiter
from app.modules.sbom.schemas import IngestResult
from app.modules.sbom.services import ingest_service
from app.modules.sbom.services.ingest_service import IngestRejectedError
from app.modules.sbom.services.oidc import OidcClaims, OidcError, verify_github_oidc

logger = structlog.get_logger()

router = APIRouter()

_OIDC_STATUS = {
    "owner_not_allowed": status.HTTP_403_FORBIDDEN,
    "jwks_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
}


def _bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise IngestRejectedError(status.HTTP_401_UNAUTHORIZED, "missing_token")
    return token


async def verify_request(request: Request) -> OidcClaims:
    token = _bearer_token(request)
    try:
        return await verify_github_oidc(token)
    except OidcError as exc:
        code = _OIDC_STATUS.get(exc.reason, status.HTTP_401_UNAUTHORIZED)
        raise IngestRejectedError(code, exc.reason) from None


def rejected_http(exc: IngestRejectedError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail=exc.reason,
        headers=(
            {"WWW-Authenticate": "Bearer"}
            if exc.status_code == status.HTTP_401_UNAUTHORIZED
            else None
        ),
    )


@router.post(
    "/ingest",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": IngestResult, "description": "Duplicate upload of a known deploy"},
        400: {"description": "Invalid headers, gzip, JSON or CycloneDX document"},
        401: {"description": "Missing or invalid GitHub OIDC token"},
        403: {"description": "Owner not allowed or unsupported environment"},
        404: {"description": "Repository has no live project"},
        409: {"description": "Repository name pinned to another repository id"},
        413: {"description": "Body, decompressed body or component count over the limit"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "GitHub signing keys unavailable"},
    },
)
@limiter.limit("30/minute")
async def ingest_sbom(request: Request, response: Response, db: DBSession) -> IngestResult:
    context: dict[str, Any] = {}
    try:
        claims = await verify_request(request)
        context["repository"] = claims.repository
        context["repository_id"] = claims.repository_id
        environment = ingest_service.check_environment(claims)
        context["environment"] = environment
        headers = ingest_service.parse_headers(request.headers)
        context["component"] = headers.component
        context["digest"] = headers.digest
        body = await ingest_service.read_gzip_body(
            request.stream(), request.headers.get("content-length")
        )
        parsed = await ingest_service.parse_body(body)
        outcome = await ingest_service.ingest(
            db, ingest_service.action_target(claims, environment), headers, body, parsed
        )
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
