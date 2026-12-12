"""SBOM command handler — runs approved policy-catalog writes through the SBOM service."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

import structlog
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.public import (
    CandidateApproval,
    CandidateDismissal,
    ProhibitedLibraryCreate,
    ProhibitedLibraryRemoval,
    catalog_service,
)

logger = structlog.get_logger()


def _uuid(target: str | None, label: str) -> UUID:
    if not target:
        raise ValueError(f"target ({label}) is required")
    try:
        return UUID(target)
    except ValueError as exc:
        raise ValueError(f"Invalid {label}: {target}") from exc


def _validated[T](model: type[T], payload: dict) -> T:
    try:
        return model(**payload)
    except ValidationError as exc:
        errors = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ValueError(errors) from exc


async def _approve_candidate(
    target: str | None, payload: dict, user_id: UUID, session: AsyncSession
) -> dict:
    candidate_id = _uuid(target, "candidate_id")
    body = _validated(CandidateApproval, payload)
    try:
        already = await catalog_service.approve_candidate(
            session, candidate_id, user_id, body.replacement, body.note
        )
    except catalog_service.CatalogNotFoundError as exc:
        raise ValueError(f"Candidate '{target}' not found") from exc
    except catalog_service.CatalogConflictError as exc:
        raise ValueError(f"Candidate '{target}' was already decided") from exc
    logger.info(
        "mcp_sbom_candidate_approved", candidate_id=str(candidate_id), already_prohibited=already
    )
    return {"candidate_id": str(candidate_id), "already_prohibited": already}


async def _dismiss_candidate(
    target: str | None, payload: dict, user_id: UUID, session: AsyncSession
) -> dict:
    candidate_id = _uuid(target, "candidate_id")
    body = _validated(CandidateDismissal, payload)
    try:
        await catalog_service.dismiss_candidate(session, candidate_id, user_id, body.note)
    except catalog_service.CatalogNotFoundError as exc:
        raise ValueError(f"Candidate '{target}' not found") from exc
    except catalog_service.CatalogConflictError as exc:
        raise ValueError(f"Candidate '{target}' was already decided") from exc
    logger.info("mcp_sbom_candidate_dismissed", candidate_id=str(candidate_id))
    return {"candidate_id": str(candidate_id), "status": "dismissed"}


async def _add_prohibited(
    target: str | None, payload: dict, user_id: UUID, session: AsyncSession
) -> dict:
    body = _validated(ProhibitedLibraryCreate, payload)
    try:
        library_id = await catalog_service.add_library(
            session, user_id, body.ecosystem, body.name, body.replacement, body.reason
        )
    except catalog_service.CatalogConflictError as exc:
        raise ValueError(f"{body.ecosystem}:{body.name} is already prohibited") from exc
    logger.info(
        "mcp_sbom_library_added",
        library_id=str(library_id),
        ecosystem=body.ecosystem,
        name=body.name,
    )
    return {"library_id": str(library_id), "ecosystem": body.ecosystem, "name": body.name}


async def _remove_prohibited(
    target: str | None, payload: dict, user_id: UUID, session: AsyncSession
) -> dict:
    library_id = _uuid(target, "library_id")
    body = _validated(ProhibitedLibraryRemoval, payload)
    try:
        await catalog_service.remove_library(session, library_id, user_id, body.reason)
    except catalog_service.CatalogNotFoundError as exc:
        raise ValueError(f"Prohibited library '{target}' not found") from exc
    logger.info("mcp_sbom_library_removed", library_id=str(library_id))
    return {"library_id": str(library_id), "status": "removed"}


type _Handler = Callable[[str | None, dict, UUID, AsyncSession], Awaitable[dict]]

_ACTIONS: dict[str, _Handler] = {
    "approve_candidate": _approve_candidate,
    "dismiss_candidate": _dismiss_candidate,
    "add_prohibited": _add_prohibited,
    "remove_prohibited": _remove_prohibited,
}


async def execute(
    action: str,
    target: str | None,
    payload: dict,
    user_id: UUID,
    session: AsyncSession,
) -> dict:
    """Dispatch an SBOM write action to the appropriate handler."""
    handler = _ACTIONS.get(action)
    if handler is None:
        raise ValueError(f"Unknown sbom action: '{action}'")
    return await handler(target, payload, user_id, session)
