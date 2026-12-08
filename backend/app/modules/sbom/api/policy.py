"""POL09 crypto-policy API: findings, run status and exception workflow."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.api.deps import AdminUser, DBSession
from app.core.auth import TokenData
from app.core.models.project import ProjectDB
from app.core.permissions import Action, require_permission
from app.modules.sbom.policy import exceptions_service, read_service
from app.modules.sbom.schemas import (
    ExceptionDecision,
    ExceptionRequest,
    PolicyException,
    PolicyFinding,
    PolicyRule,
    PolicyRunStatus,
    PolicySource,
    PolicyStatus,
    ProjectPolicy,
)

logger = structlog.get_logger()

router = APIRouter()

ViewUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_VIEW))]
ManageUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_MANAGE))]

_ERR_400_QUERY = {"description": "Invalid filter"}
_ERR_400_BODY = {"description": "Invalid body, or expires_at missing, past or beyond 183 days"}
_ERR_403 = {"description": "Missing permission"}
_ERR_404_PROJECT = {"description": "Project not found"}
_ERR_404_FINDING = {"description": "No unresolved finding for that rule and subject"}
_ERR_404_EXCEPTION = {"description": "Exception not found"}
_ERR_409_REQUEST = {"description": "A pending or active exception already exists"}
_ERR_409_DECISION = {"description": "Exception already decided"}


def _http(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


async def _exception_out(db: DBSession, exception_id: UUID, now: datetime) -> PolicyException:
    [out] = await exceptions_service.list_exceptions(db, now, exception_id=exception_id)
    return out


@router.get("/policy/findings", responses={400: _ERR_400_QUERY, 403: _ERR_403})
async def list_findings(
    db: DBSession,
    _user: ViewUser,
    status_filter: Annotated[PolicyStatus | None, Query(alias="status")] = None,
    rule: PolicyRule | None = None,
    source: PolicySource | None = None,
    project_id: UUID | None = None,
) -> list[PolicyFinding]:
    return await read_service.list_findings(
        db, datetime.now(UTC), status=status_filter, rule=rule, source=source, project_id=project_id
    )


@router.get("/policy/status", responses={403: _ERR_403})
async def run_status(db: DBSession, _user: ViewUser) -> PolicyRunStatus:
    return await read_service.run_status(db)


@router.get("/projects/{project_id}/policy", responses={403: _ERR_403, 404: _ERR_404_PROJECT})
async def project_policy(project_id: UUID, db: DBSession, _user: ViewUser) -> ProjectPolicy:
    project = await db.get(ProjectDB, project_id)
    if project is None:
        raise _http(status.HTTP_404_NOT_FOUND, "Project not found")
    return await read_service.project_policy(db, project, datetime.now(UTC))


@router.get("/policy/exceptions", responses={400: _ERR_400_QUERY, 403: _ERR_403})
async def list_exceptions(
    db: DBSession, _user: ViewUser, active: bool | None = None
) -> list[PolicyException]:
    return await exceptions_service.list_exceptions(db, datetime.now(UTC), active=active)


@router.post(
    "/projects/{project_id}/policy/exceptions",
    status_code=status.HTTP_201_CREATED,
    responses={400: _ERR_400_BODY, 403: _ERR_403, 404: _ERR_404_FINDING, 409: _ERR_409_REQUEST},
)
async def request_exception(
    project_id: UUID, payload: ExceptionRequest, db: DBSession, user: ManageUser
) -> PolicyException:
    now = datetime.now(UTC)
    try:
        exception = await exceptions_service.request_exception(
            db, project_id, payload, UUID(user.user_id), now
        )
    except exceptions_service.FindingNotFoundError:
        raise _http(status.HTTP_404_NOT_FOUND, _ERR_404_FINDING["description"]) from None
    except exceptions_service.ExceptionConflictError:
        raise _http(status.HTTP_409_CONFLICT, _ERR_409_REQUEST["description"]) from None
    logger.info(
        "sbom_policy_exception_requested",
        project_id=str(project_id),
        exception_id=str(exception.id),
        user_id=user.user_id,
        rule=payload.rule,
        subject=payload.subject,
    )
    return await _exception_out(db, exception.id, now)


async def _decide(
    db: DBSession, exception_id: UUID, decision: ExceptionDecision, user: TokenData, approve: bool
) -> PolicyException:
    now = datetime.now(UTC)
    try:
        exception = await exceptions_service.decide_exception(
            db,
            exception_id,
            approve=approve,
            decision=decision,
            decided_by_id=UUID(user.user_id),
            now=now,
        )
    except exceptions_service.ExceptionNotFoundError:
        raise _http(status.HTTP_404_NOT_FOUND, "Exception not found") from None
    except exceptions_service.ExceptionConflictError:
        raise _http(status.HTTP_409_CONFLICT, "Exception already decided") from None
    except exceptions_service.InvalidExpiryError as exc:
        raise _http(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    logger.info(
        "sbom_policy_exception_approved" if approve else "sbom_policy_exception_rejected",
        project_id=str(exception.project_id),
        exception_id=str(exception.id),
        user_id=user.user_id,
        rule=exception.rule,
        subject=exception.subject,
        expires_at=exception.expires_at.isoformat() if exception.expires_at else None,
    )
    return await _exception_out(db, exception.id, now)


_DECISION_RESPONSES = {
    400: _ERR_400_BODY,
    403: _ERR_403,
    404: _ERR_404_EXCEPTION,
    409: _ERR_409_DECISION,
}


@router.post("/policy/exceptions/{exception_id}/approve", responses=_DECISION_RESPONSES)
async def approve_exception(
    exception_id: UUID, decision: ExceptionDecision, db: DBSession, user: AdminUser
) -> PolicyException:
    return await _decide(db, exception_id, decision, user, approve=True)


@router.post("/policy/exceptions/{exception_id}/reject", responses=_DECISION_RESPONSES)
async def reject_exception(
    exception_id: UUID, decision: ExceptionDecision, db: DBSession, user: AdminUser
) -> PolicyException:
    return await _decide(db, exception_id, decision, user, approve=False)
