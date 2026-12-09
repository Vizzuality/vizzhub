"""POL09 policy catalog: prohibited libraries, support windows, candidates and their audit."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Date,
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

from app.database import Base


def _now() -> datetime:
    return datetime.now(UTC)


class SbomPolicyProhibitedLibraryDB(Base):
    __tablename__ = "sbom_policy_prohibited_libraries"
    __table_args__ = (
        Index(
            "uq_sbom_policy_prohibited_active",
            "ecosystem",
            "name",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    ecosystem: Mapped[str] = mapped_column(String(20), nullable=False)
    # Normalized with normalize_name; display_name keeps the original spelling.
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    replacement: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    # seed | candidate | manual
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    added_by_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SbomPolicySupportWindowDB(Base):
    __tablename__ = "sbom_policy_support_windows"
    __table_args__ = (UniqueConstraint("component", "line", name="uq_sbom_policy_window_line"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    component: Mapped[str] = mapped_column(String(20), nullable=False)
    line: Mapped[str] = mapped_column(String(20), nullable=False)
    end_of_support: Mapped[date | None] = mapped_column(Date, nullable=True)
    # seed | endoflife.date | manual
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    refreshed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )


class SbomPolicyCandidateDB(Base):
    __tablename__ = "sbom_policy_candidates"
    __table_args__ = (UniqueConstraint("ecosystem", "name", name="uq_sbom_policy_candidate"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    ecosystem: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # [{kind: "deprecated" | "unmaintained", detail: str, url: str | None}]
    signals: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    evidence: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    # [{project_id, project_name}]
    projects: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    # pending | approved | dismissed
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    decided_by_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class SbomPolicyCatalogChangeDB(Base):
    __tablename__ = "sbom_policy_catalog_changes"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    # NULL = the system (refresh job)
    actor_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # library_added | library_removed | candidate_dismissed | window_added | window_changed
    # | window_manual
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)


class SbomPolicyObservedPackageDB(Base):
    __tablename__ = "sbom_policy_observed_packages"

    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    ecosystem: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )


class SbomPolicyPackageMetaDB(Base):
    """Cache of the deprecation and maintenance signals fetched per package."""

    __tablename__ = "sbom_policy_package_meta"

    ecosystem: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    deprecated: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    maintained_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_project: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
