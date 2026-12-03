"""Manual platform services per project (managed databases, queues, ...)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.api.deps import DBSession
from app.core.auth import TokenData
from app.core.models.project import ProjectDB
from app.core.permissions import Action, require_permission
from app.modules.sbom.schemas import (
    PlatformServiceCreate,
    PlatformServiceOut,
    PlatformServiceUpdate,
)
from app.modules.sbom.services import platform_service

router = APIRouter()

ViewUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_VIEW))]
ManageUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_MANAGE))]

_ERR_403 = {"description": "Missing permission"}
_ERR_404_PROJECT = {"description": "Project not found"}
_ERR_404_SERVICE = {"description": "Platform service not found"}
_ERR_409 = {"description": "Platform service already declared for this project"}


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Platform service already declared for this project",
    )


@router.get("/projects/{project_id}/platform", responses={403: _ERR_403, 404: _ERR_404_PROJECT})
async def list_platform(
    project_id: UUID, db: DBSession, _user: ViewUser
) -> list[PlatformServiceOut]:
    if await db.get(ProjectDB, project_id) is None:
        raise _not_found("Project")
    return await platform_service.get_project_platform(db, project_id)


@router.post(
    "/projects/{project_id}/platform",
    status_code=status.HTTP_201_CREATED,
    responses={403: _ERR_403, 404: _ERR_404_PROJECT, 409: _ERR_409},
)
async def create_platform(
    project_id: UUID, payload: PlatformServiceCreate, db: DBSession, _user: ManageUser
) -> PlatformServiceOut:
    if await db.get(ProjectDB, project_id) is None:
        raise _not_found("Project")
    try:
        return await platform_service.create_platform_service(db, project_id, payload)
    except platform_service.DuplicatePlatformServiceError:
        raise _conflict() from None


@router.patch(
    "/platform/{service_id}",
    responses={403: _ERR_403, 404: _ERR_404_SERVICE, 409: _ERR_409},
)
async def update_platform(
    service_id: UUID, payload: PlatformServiceUpdate, db: DBSession, _user: ManageUser
) -> PlatformServiceOut:
    row = await platform_service.get_platform_service(db, service_id)
    if row is None:
        raise _not_found("Platform service")
    try:
        return await platform_service.update_platform_service(db, row, payload)
    except platform_service.DuplicatePlatformServiceError:
        raise _conflict() from None


@router.delete(
    "/platform/{service_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={403: _ERR_403, 404: _ERR_404_SERVICE},
)
async def delete_platform(service_id: UUID, db: DBSession, _user: ManageUser) -> Response:
    row = await platform_service.get_platform_service(db, service_id)
    if row is None:
        raise _not_found("Platform service")
    await platform_service.delete_platform_service(db, row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
