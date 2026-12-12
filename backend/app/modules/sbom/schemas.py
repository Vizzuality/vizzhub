"""Pydantic schemas for the SBOM API."""

import re
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.sbom.services.environments import EnvironmentKind

Fidelity = Literal["exact", "rebuilt", "approximated"]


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
    fidelity: Fidelity = "exact"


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
    fidelity: Fidelity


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
    fidelity: Fidelity | None
    # Open findings without an active exception, overdue included.
    open_findings: int
    # False until the policy check has run on the project without failing.
    policy_checked: bool
    # What the last check could read: the deployed production SBOM, or only the repository.
    policy_scope: Literal["deployed", "repository"] | None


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


MappingTarget = Literal["production", "staging", "ignored"]
CollectionMode = Literal["action", "collector"]
CollectorSource = Literal["rebuild", "lockfiles"]


class EnvironmentNameOut(BaseModel):
    id: UUID
    name: str
    target: MappingTarget | None
    mode: CollectionMode
    deploy_count: int
    first_seen_at: datetime
    last_seen_at: datetime


class EnvironmentMappingUpdate(BaseModel):
    target: MappingTarget | None
    mode: CollectionMode


_COMPONENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def _relative_path(value: str) -> str:
    if value.startswith("/") or ".." in value.split("/"):
        raise ValueError("must be a relative path without '..' segments")
    return value


class CollectorComponentIn(BaseModel):
    name: str
    context: str = Field(default=".", min_length=1, max_length=255)
    dockerfile: str = Field(default="Dockerfile", min_length=1, max_length=255)
    target: str | None = Field(default=None, max_length=64)
    # rebuild: build the Dockerfile; lockfiles: no build, scan the context's lockfiles
    # (frontends a platform deploys without an image, e.g. Vercel).
    source: CollectorSource = "rebuild"

    @field_validator("name")
    @classmethod
    def _valid_name(cls, value: str) -> str:
        if not _COMPONENT_NAME.fullmatch(value):
            raise ValueError("name must match [a-z0-9][a-z0-9-]{0,63}")
        return value

    @field_validator("context", "dockerfile")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        return _relative_path(value)

    @field_validator("target")
    @classmethod
    def _blank_target(cls, value: str | None) -> str | None:
        return _blank_to_none(value)


class CollectorJobComponent(BaseModel):
    name: str
    context: str
    dockerfile: str
    target: str | None
    source: CollectorSource


class CollectorFailure(BaseModel):
    event_id: UUID
    component: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    error: str = Field(max_length=100_000)


class CollectorJob(BaseModel):
    event_id: UUID
    repository: str
    repository_id: int
    commit_sha: str
    environment: str
    components: list[CollectorJobComponent]


class CollectorComponentOut(BaseModel):
    id: UUID
    name: str
    context: str
    dockerfile: str
    target: str | None
    source: str


PolicyStatus = Literal["upcoming", "open", "overdue", "excepted", "resolved"]
PolicyRule = Literal[
    "prohibited_library", "openssl_1", "unsupported_runtime", "unsupported_base_system"
]
PolicySource = Literal["deployed", "repository"]
PolicyExceptionStatus = Literal["pending", "approved", "rejected"]


class PolicyFinding(BaseModel):
    id: UUID
    project_id: UUID
    project_name: str
    rule: str
    subject: str
    detected_version: str | None
    locations: list[Any]
    source: str
    status: PolicyStatus
    first_detected_at: datetime
    deadline_at: datetime
    # Whole UTC days to the deadline, negative once overdue; null when resolved.
    days_left: int | None
    # The active exception covering the finding, if any.
    exception_id: UUID | None


class PolicyException(BaseModel):
    id: UUID
    project_id: UUID
    project_name: str
    rule: str
    subject: str
    reason: str
    compensating_measures: str
    requested_by_id: UUID | None
    requested_by_name: str | None
    requested_at: datetime
    status: PolicyExceptionStatus
    decided_by_id: UUID | None
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    expires_at: datetime | None
    active: bool


class PolicyProjectStatus(BaseModel):
    project_id: UUID
    project_name: str
    last_run_at: datetime
    ok: bool
    error: str | None
    undetermined: list[dict[str, Any]]


class PolicyUncheckedProject(BaseModel):
    project_id: UUID
    project_name: str
    # no_repository: no GitHub repository linked yet; not_run: linked but not checked yet.
    reason: Literal["no_repository", "not_run"]


class PolicyRunStatus(BaseModel):
    last_run_at: datetime | None
    failed: list[PolicyProjectStatus]
    not_checked: list[PolicyUncheckedProject]


class ProjectPolicy(BaseModel):
    findings: list[PolicyFinding]
    exceptions: list[PolicyException]
    status: PolicyProjectStatus | None


class ExceptionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rule: str = Field(min_length=1, max_length=40)
    subject: str = Field(min_length=1, max_length=255)
    reason: str = Field(min_length=10, max_length=5000)
    compensating_measures: str = Field(min_length=10, max_length=5000)


class ExceptionDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    note: str | None = Field(default=None, max_length=5000)
    # Required to approve; ignored on reject.
    expires_at: datetime | None = None


class ProhibitedLibrary(BaseModel):
    id: UUID
    ecosystem: str
    name: str
    replacement: str
    reason: str
    origin: str
    added_at: datetime
    added_by_name: str | None


class SupportWindow(BaseModel):
    component: str
    line: str
    end_of_support: date | None
    source: str
    # A live project still runs this line: an unresolved runtime or base-system finding cites it.
    in_use: bool = False


class WindowComponentFreshness(BaseModel):
    component: str
    refreshed_at: datetime | None
    stale: bool


class PolicyCatalog(BaseModel):
    prohibited: list[ProhibitedLibrary]
    windows: list[SupportWindow]
    window_components: list[WindowComponentFreshness]
    windows_refreshed_at: datetime | None
    windows_stale: bool


class PolicyCandidate(BaseModel):
    id: UUID
    ecosystem: str
    name: str
    signals: list[Any]
    evidence: list[Any]
    projects: list[Any]
    status: str
    first_seen_at: datetime
    decided_at: datetime | None
    decided_by_name: str | None
    note: str | None


class CatalogChange(BaseModel):
    at: datetime
    actor_name: str | None
    # "refresh" for the automatic daily refresh, "people" for a change someone made.
    origin: Literal["people", "refresh"]
    action: str
    subject: str
    detail: str


class CatalogHistoryPage(BaseModel):
    items: list[CatalogChange]
    total: int


class CandidateApproval(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    replacement: str = Field(min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=1000)


class CandidateDismissal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    note: str = Field(min_length=1, max_length=1000)


class ProhibitedLibraryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ecosystem: Literal["npm", "pypi"]
    name: str = Field(min_length=1, max_length=255)
    replacement: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=1000)


class ProhibitedLibraryRemoval(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=1000)


class SupportWindowUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    end_of_support: date | None
    reason: str = Field(min_length=1, max_length=1000)
