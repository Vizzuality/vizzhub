"""SBOM documents received from production deploys and their project links."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class SbomDocumentDB(Base):
    __tablename__ = "sbom_documents"
    __table_args__ = (
        UniqueConstraint(
            "repository_id",
            "digest",
            "commit_sha",
            "component",
            "environment",
            name="uq_sbom_documents_deploy",
        ),
        Index("ix_sbom_documents_repo_commit_env", "repository_id", "commit_sha", "environment"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    repository_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sbom_repositories.repository_id"), nullable=False
    )
    component: Mapped[str] = mapped_column(String(64), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    image: Mapped[str] = mapped_column(String(512), nullable=False)
    digest: Mapped[str] = mapped_column(String(80), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    ref: Mapped[str] = mapped_column(String(255), nullable=False)
    workflow_run_url: Mapped[str] = mapped_column(Text, nullable=False)
    generator: Mapped[str | None] = mapped_column(String(255), nullable=True)
    spec_version: Mapped[str] = mapped_column(String(10), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    component_count: Mapped[int] = mapped_column(Integer, nullable=False)
    counts_by_type: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    licenses: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    # Every component the uploading run meant to send (X-Sbom-Expected-Components),
    # so a deploy with one failed image is not counted as covered. None: older action.
    expected_components: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # exact | rebuilt | approximated
    fidelity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="exact", server_default="exact"
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SbomDocumentProjectDB(Base):
    __tablename__ = "sbom_document_projects"
    __table_args__ = (
        Index(
            "ix_sbom_document_projects_current",
            "project_id",
            postgresql_where=text("is_current"),
        ),
    )

    document_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sbom_documents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False)
