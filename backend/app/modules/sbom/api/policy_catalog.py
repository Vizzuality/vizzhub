"""POL09 catalog API: prohibited libraries, support windows, candidates and change history."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.api.deps import AdminUser, DBSession
from app.core.auth import TokenData
from app.core.permissions import Action, require_permission
from app.modules.sbom.policy import catalog_service
from app.modules.sbom.schemas import (
    CandidateApproval,
    CandidateDismissal,
    CatalogHistoryPage,
    PolicyCandidate,
    PolicyCatalog,
    ProhibitedLibraryCreate,
    ProhibitedLibraryRemoval,
    SupportWindow,
    SupportWindowUpdate,
)

router = APIRouter()

ViewUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_VIEW))]

_ERR_400 = {"description": "Invalid body, filter, unknown component or malformed line"}
_ERR_403 = {"description": "Missing permission"}
_ERR_404 = {"description": "Candidate or library not found"}
_ERR_409_CANDIDATE = {"description": "Candidate already decided"}
_ERR_409_LIBRARY = {"description": "Library already prohibited"}


def _http(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


@router.get("/policy/catalog", responses={403: _ERR_403})
async def get_catalog(db: DBSession, _user: ViewUser) -> PolicyCatalog:
    return await catalog_service.get_catalog(db, datetime.now(UTC))


@router.get("/policy/candidates", responses={400: _ERR_400, 403: _ERR_403})
async def list_candidates(
    db: DBSession,
    _user: ViewUser,
    status_filter: Annotated[
        Literal["pending", "approved", "dismissed", "all"], Query(alias="status")
    ] = "pending",
) -> list[PolicyCandidate]:
    return await catalog_service.list_candidates(db, status_filter)


@router.get("/policy/catalog/history", responses={400: _ERR_400, 403: _ERR_403})
async def catalog_history(
    db: DBSession,
    _user: ViewUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    kind: catalog_service.HistoryKind | None = None,
    origin: catalog_service.HistoryOrigin | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> CatalogHistoryPage:
    return await catalog_service.list_history(db, limit, offset, kind, origin, q)


@router.post(
    "/policy/candidates/{candidate_id}/approve",
    responses={400: _ERR_400, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409_CANDIDATE},
)
async def approve_candidate(
    candidate_id: UUID, body: CandidateApproval, db: DBSession, user: AdminUser
) -> dict[str, bool]:
    try:
        already = await catalog_service.approve_candidate(
            db, candidate_id, UUID(user.user_id), body.replacement, body.note
        )
    except catalog_service.CatalogNotFoundError:
        raise _http(status.HTTP_404_NOT_FOUND, "Candidate not found") from None
    except catalog_service.CatalogConflictError:
        raise _http(status.HTTP_409_CONFLICT, "Candidate already decided") from None
    return {"already_prohibited": already}


@router.post(
    "/policy/candidates/{candidate_id}/dismiss",
    responses={400: _ERR_400, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409_CANDIDATE},
)
async def dismiss_candidate(
    candidate_id: UUID, body: CandidateDismissal, db: DBSession, user: AdminUser
) -> dict[str, str]:
    try:
        await catalog_service.dismiss_candidate(db, candidate_id, UUID(user.user_id), body.note)
    except catalog_service.CatalogNotFoundError:
        raise _http(status.HTTP_404_NOT_FOUND, "Candidate not found") from None
    except catalog_service.CatalogConflictError:
        raise _http(status.HTTP_409_CONFLICT, "Candidate already decided") from None
    return {"status": "dismissed"}


@router.post(
    "/policy/catalog/prohibited",
    status_code=status.HTTP_201_CREATED,
    responses={400: _ERR_400, 403: _ERR_403, 409: _ERR_409_LIBRARY},
)
async def add_prohibited(
    body: ProhibitedLibraryCreate, db: DBSession, user: AdminUser
) -> dict[str, UUID]:
    try:
        library_id = await catalog_service.add_library(
            db, UUID(user.user_id), body.ecosystem, body.name, body.replacement, body.reason
        )
    except catalog_service.CatalogConflictError:
        raise _http(status.HTTP_409_CONFLICT, "Library already prohibited") from None
    return {"id": library_id}


@router.delete(
    "/policy/catalog/prohibited/{library_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={400: _ERR_400, 403: _ERR_403, 404: _ERR_404},
)
async def remove_prohibited(
    library_id: UUID, body: ProhibitedLibraryRemoval, db: DBSession, user: AdminUser
) -> None:
    try:
        await catalog_service.remove_library(db, library_id, UUID(user.user_id), body.reason)
    except catalog_service.CatalogNotFoundError:
        raise _http(status.HTTP_404_NOT_FOUND, "Library not found") from None


@router.put(
    "/policy/catalog/windows/{component}/{line}",
    responses={400: _ERR_400, 403: _ERR_403},
)
async def put_window(
    component: str, line: str, body: SupportWindowUpdate, db: DBSession, user: AdminUser
) -> SupportWindow:
    try:
        return await catalog_service.set_manual_window(
            db, UUID(user.user_id), component, line, body.end_of_support, body.reason
        )
    except catalog_service.UnknownComponentError:
        raise _http(status.HTTP_400_BAD_REQUEST, "Unknown component") from None
    except catalog_service.InvalidLineError:
        raise _http(
            status.HTTP_400_BAD_REQUEST, "Line does not match the component's release format"
        ) from None
