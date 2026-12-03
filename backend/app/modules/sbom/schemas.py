"""Pydantic schemas for the SBOM API."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.sbom.services.environments import EnvironmentKind


class IngestResult(BaseModel):
    document_id: UUID
    duplicate: bool
    project_ids: list[UUID]


class WebhookResult(BaseModel):
    result: str


class SearchHit(BaseModel):
    source: Literal["image", "platform"] = "image"
    version_known: bool = True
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


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class PlatformServiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    version: str | None = Field(default=None, max_length=100)
    provider: str | None = Field(default=None, max_length=100)
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @field_validator("version", "provider", "notes")
    @classmethod
    def _blank(cls, value: str | None) -> str | None:
        return _blank_to_none(value)


class PlatformServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    version: str | None = Field(default=None, max_length=100)
    provider: str | None = Field(default=None, max_length=100)
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("name must not be null")
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @field_validator("version", "provider", "notes")
    @classmethod
    def _blank(cls, value: str | None) -> str | None:
        return _blank_to_none(value)


class PlatformServiceOut(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    version: str | None
    provider: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
