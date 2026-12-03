"""Pydantic schemas for the SBOM API."""

from uuid import UUID

from pydantic import BaseModel


class IngestResult(BaseModel):
    document_id: UUID
    duplicate: bool
    project_ids: list[UUID]


class WebhookResult(BaseModel):
    result: str
