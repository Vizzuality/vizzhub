"""Docker build recipe of a project component, rebuilt by the central SBOM collector."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SbomCollectorComponentDB(Base):
    __tablename__ = "sbom_collector_components"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_sbom_collector_components_project_name"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    context: Mapped[str] = mapped_column(
        String(255), nullable=False, default=".", server_default="."
    )
    dockerfile: Mapped[str] = mapped_column(
        String(255), nullable=False, default="Dockerfile", server_default="Dockerfile"
    )
    target: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="rebuild", server_default="rebuild"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
