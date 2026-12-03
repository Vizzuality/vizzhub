"""Single source of truth for which projects the SBOM inventory covers."""

from sqlalchemy import ColumnElement

from app.core.models.project import ProjectDB, ProjectStatus


def sbom_project_scope() -> ColumnElement[bool]:
    return ProjectDB.status == ProjectStatus.LIVE.value
