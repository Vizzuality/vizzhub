"""GitHub organization webhook that records successful production deployments."""

import hmac
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

import structlog
from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import get_settings
from app.core.api.deps import DBSession
from app.modules.sbom.models.deploy_event import SbomDeployEventDB
from app.modules.sbom.schemas import WebhookResult
from app.modules.sbom.services.environment_mapping import (
    effective_environment,
    flightcontrol_services,
    record_environment_name,
    resolve_target,
)

logger = structlog.get_logger()

router = APIRouter()

MAX_BODY_BYTES = 25 * 1024 * 1024


class _BodyTooLargeError(Exception):
    pass


async def read_capped_body(chunks: AsyncIterator[bytes], limit: int) -> bytes:
    """Read the raw body, stopping as soon as it exceeds `limit` (chunked bodies included)."""
    body = bytearray()
    async for chunk in chunks:
        body.extend(chunk)
        if len(body) > limit:
            raise _BodyTooLargeError
    return bytes(body)


def _signature_matches(secret: str, raw_body: bytes, header: str | None) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, sha256).hexdigest()
    return header is not None and hmac.compare_digest(expected, header)


MAX_ENVIRONMENT_NAME = 255  # GitHub's own limit; storage columns are sized to match


def _parse_deploy(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return the payload facts of a successful deploy from an allowed owner, else None."""
    deployment_status = payload.get("deployment_status") or {}
    deployment = payload.get("deployment") or {}
    repository = payload.get("repository") or {}
    owner_id = (repository.get("owner") or {}).get("id")
    raw_name = deployment.get("environment") or deployment_status.get("environment")
    if deployment_status.get("state") != "success" or not isinstance(raw_name, str):
        return None
    if len(raw_name) > MAX_ENVIRONMENT_NAME:
        return None
    if owner_id not in get_settings().sbom_allowed_owner_ids:
        return None
    try:
        deployed_at = datetime.fromisoformat(deployment_status["created_at"])
        if deployed_at.tzinfo is None:
            deployed_at = deployed_at.replace(tzinfo=UTC)
        return {
            "raw_environment": raw_name,
            "creator": (deployment.get("creator") or {}).get("login") or "",
            "deployment_id": int(deployment["id"]),
            "repository_id": int(repository["id"]),
            "repository_full_name": str(repository["full_name"]),
            "commit_sha": str(deployment["sha"]),
            "deployed_at": deployed_at,
        }
    except (KeyError, TypeError, ValueError):
        return None


@router.post(
    "/github-webhook",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"model": WebhookResult, "description": "Ping acknowledged"},
        400: {"description": "Body is not valid JSON"},
        401: {"description": "Missing or invalid webhook signature"},
        413: {"description": "Body over the size limit"},
        503: {"description": "Webhook secret not configured"},
    },
)
async def github_webhook(request: Request, response: Response, db: DBSession) -> WebhookResult:
    secret = get_settings().sbom_github_webhook_secret
    if not secret:
        logger.warning("sbom_rejected", reason="webhook_not_configured", status_code=503)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "webhook_not_configured")

    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and int(declared) > MAX_BODY_BYTES:
        logger.warning("sbom_rejected", reason="body_too_large", status_code=413)
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "body_too_large")
    try:
        raw_body = await read_capped_body(request.stream(), MAX_BODY_BYTES)
    except _BodyTooLargeError:
        logger.warning("sbom_rejected", reason="body_too_large", status_code=413)
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "body_too_large") from None
    if not _signature_matches(secret, raw_body, request.headers.get("x-hub-signature-256")):
        logger.warning("sbom_rejected", reason="bad_signature", status_code=401)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bad_signature")

    event = request.headers.get("x-github-event", "")
    if event == "ping":
        response.status_code = status.HTTP_200_OK
        return WebhookResult(result="pong")
    if event != "deployment_status":
        return WebhookResult(result="ignored")

    try:
        payload = json.loads(raw_body)
    except ValueError:
        logger.warning("sbom_rejected", reason="invalid_json", status_code=400)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_json") from None
    if not isinstance(payload, dict):
        return WebhookResult(result="ignored")

    parsed = _parse_deploy(payload)
    if parsed is None:
        return WebhookResult(result="ignored")

    row = await record_environment_name(
        db,
        parsed["repository_id"],
        parsed["repository_full_name"],
        parsed["raw_environment"],
        parsed["deployment_id"],
    )
    kind = resolve_target(row, parsed["raw_environment"], parsed["creator"])
    services = flightcontrol_services(payload)
    if kind is None or services == []:
        return WebhookResult(result="ignored")

    # Mapped names store the kind; unmapped ones keep the classified name (e.g. production-eu).
    environment = (
        kind if row.target else effective_environment(parsed["raw_environment"], parsed["creator"])
    )
    values: dict[str, Any] = {
        "deployment_id": parsed["deployment_id"],
        "repository_id": parsed["repository_id"],
        "repository_full_name": parsed["repository_full_name"],
        "environment": environment,
        "raw_environment": parsed["raw_environment"],
        "collection_mode": row.mode,
        "commit_sha": parsed["commit_sha"],
        "deployed_at": parsed["deployed_at"],
    }
    if services is not None:
        values["expected_components"] = services

    # Redelivery must not reset a status the checker already decided.
    await db.execute(
        pg_insert(SbomDeployEventDB)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["deployment_id"])
    )
    logger.info(
        "sbom_deploy_recorded",
        repository=values["repository_full_name"],
        repository_id=values["repository_id"],
        environment=values["environment"],
        deployment_id=values["deployment_id"],
    )
    return WebhookResult(result="recorded")
