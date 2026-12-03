"""Manager API: map deploy environment names and declare collector components."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.api.deps import DBSession
from app.core.auth import TokenData
from app.core.models.project import ProjectDB
from app.core.permissions import Action, require_permission
from app.modules.sbom.schemas import (
    CollectorComponentIn,
    CollectorComponentOut,
    EnvironmentMappingUpdate,
    EnvironmentNameOut,
)
from app.modules.sbom.services import collector_config_service as service

router = APIRouter()

ViewUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_VIEW))]
ManageUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_MANAGE))]

_ERR_403 = {"description": "Missing permission"}
_ERR_404_PROJECT = {"description": "Project not found"}
_ERR_404_ENV = {"description": "Environment not found"}
_ERR_404_COMPONENT = {"description": "Collector component not found"}
_ERR_409 = {"description": "Component name already declared for this project"}


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Component name already declared for this project",
    )


async def _project_or_404(db: DBSession, project_id: UUID) -> ProjectDB:
    project = await db.get(ProjectDB, project_id)
    if project is None:
        raise _not_found("Project")
    return project


@router.get("/projects/{project_id}/environments", responses={403: _ERR_403, 404: _ERR_404_PROJECT})
async def list_environments(
    project_id: UUID, db: DBSession, _user: ViewUser
) -> list[EnvironmentNameOut]:
    return await service.list_environments(db, await _project_or_404(db, project_id))


@router.patch("/environments/{environment_id}", responses={403: _ERR_403, 404: _ERR_404_ENV})
async def map_environment(
    environment_id: UUID, payload: EnvironmentMappingUpdate, db: DBSession, _user: ManageUser
) -> EnvironmentNameOut:
    row = await service.get_environment(db, environment_id)
    if row is None:
        raise _not_found("Environment")
    return await service.map_environment(db, row, payload)


@router.get(
    "/projects/{project_id}/collector-components",
    responses={403: _ERR_403, 404: _ERR_404_PROJECT},
)
async def list_components(
    project_id: UUID, db: DBSession, _user: ViewUser
) -> list[CollectorComponentOut]:
    await _project_or_404(db, project_id)
    return await service.list_components(db, project_id)


@router.post(
    "/projects/{project_id}/collector-components",
    status_code=status.HTTP_201_CREATED,
    responses={403: _ERR_403, 404: _ERR_404_PROJECT, 409: _ERR_409},
)
async def create_component(
    project_id: UUID, payload: CollectorComponentIn, db: DBSession, _user: ManageUser
) -> CollectorComponentOut:
    await _project_or_404(db, project_id)
    try:
        return await service.create_component(db, project_id, payload)
    except service.DuplicateComponentError:
        raise _conflict() from None


@router.patch(
    "/collector-components/{component_id}",
    responses={403: _ERR_403, 404: _ERR_404_COMPONENT, 409: _ERR_409},
)
async def update_component(
    component_id: UUID, payload: CollectorComponentIn, db: DBSession, _user: ManageUser
) -> CollectorComponentOut:
    row = await service.get_component(db, component_id)
    if row is None:
        raise _not_found("Collector component")
    try:
        return await service.update_component(db, row, payload)
    except service.DuplicateComponentError:
        raise _conflict() from None


@router.delete(
    "/collector-components/{component_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={403: _ERR_403, 404: _ERR_404_COMPONENT},
)
async def delete_component(component_id: UUID, db: DBSession, _user: ManageUser) -> Response:
    row = await service.get_component(db, component_id)
    if row is None:
        raise _not_found("Collector component")
    await service.delete_component(db, row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
