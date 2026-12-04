from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

import structlog
from fastapi import HTTPException, Request, status
from slowapi.util import get_remote_address

from app.core.api.deps import DBSession
from app.core.services.service_credential_service import (
    PREFIX_LENGTH,
    authenticate,
)

logger = structlog.get_logger()


@dataclass(frozen=True)
class ServiceCaller:
    id: UUID
    name: str
    scopes: frozenset[str]


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def service_rate_key(request: Request) -> str:
    """Rate-limit bucket: the authenticated credential, never the unverified header."""
    caller: ServiceCaller | None = getattr(request.state, "service_caller", None)
    if caller is not None:
        return f"svc:{caller.name}"
    return get_remote_address(request)


def require_service_scope(scope: str) -> Callable[..., Awaitable[ServiceCaller]]:
    async def dependency(request: Request, db: DBSession) -> ServiceCaller:
        token = _bearer_token(request)
        record = await authenticate(db, token) if token else None
        if record is None:
            logger.warning(
                "service_auth_failed",
                reason="invalid_credential",
                prefix=token[:PREFIX_LENGTH] if token else None,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid_service_credential",
                headers={"WWW-Authenticate": "Bearer"},
            )
        caller = ServiceCaller(id=record.id, name=record.name, scopes=frozenset(record.scopes))
        request.state.service_caller = caller
        if scope not in record.scopes:
            logger.warning(
                "service_auth_failed",
                reason="missing_scope",
                name=record.name,
                scope=scope,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="missing_scope")
        return caller

    return dependency
