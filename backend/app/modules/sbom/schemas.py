"""Pydantic schemas for the SBOM API."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app.modules.sbom.services.environments import EnvironmentKind


class IngestResult(BaseModel):
    document_id: UUID
    duplicate: bool
    project_ids: list[UUID]


class WebhookResult(BaseModel):
    result: str


class SearchHit(BaseModel):
    project_id: UUID
    project_name: str
    component: str
    environment: str
    environment_kind: EnvironmentKind
    package: str
    version: str | None
    type: str
    purl: str | None
    commit_sha: str
    image: str
    digest: str
    received_at: datetime
    is_current: bool


class SearchResult(BaseModel):
    items: list[SearchHit]
    total: int
    truncated: bool


class DocumentSummary(BaseModel):
    id: UUID
    component: str
    environment: str
    environment_kind: EnvironmentKind
    image: str
    digest: str
    commit_sha: str
    ref: str
    workflow_run_url: str
    generator: str | None
    received_at: datetime
    component_count: int
    counts_by_type: dict[str, int]
    licenses: list[dict[str, Any]]
    is_current: bool


class ComponentOut(BaseModel):
    name: str
    version: str | None
    type: str
    purl: str | None
    licenses: list[str]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class CoverageRow(BaseModel):
    project_id: UUID
    project_name: str
    github_repo: str
    repo_renamed_to: str | None
    last_deploy_at: datetime | None
    last_sbom_at: datetime | None
    status: Literal["ok", "missing", "never"]
    staging_status: Literal["ok", "missing", "never"] | None
    staging_last_deploy_at: datetime | None
    staging_last_sbom_at: datetime | None
