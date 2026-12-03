"""GitHub deployment events checked for a matching SBOM."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class SbomDeployEventDB(Base):
    __tablename__ = "sbom_deploy_events"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    deployment_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    repository_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repository_full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # pending | ok | missing | ignored
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    # Components without an SBOM when status is missing; empty means none arrived.
    missing_components: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # Environment name as GitHub sent it; `environment` holds the resolved kind.
    raw_environment: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # action | collector
    collection_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="action", server_default="action"
    )
    expected_components: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # Component name -> failed collector attempts.
    collector_attempts: Mapped[dict[str, int]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    collector_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
