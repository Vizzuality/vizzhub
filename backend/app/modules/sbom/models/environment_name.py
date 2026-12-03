"""GitHub deployment environment names seen per repository, with an optional mapping."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SbomEnvironmentNameDB(Base):
    __tablename__ = "sbom_environment_names"
    __table_args__ = (
        UniqueConstraint("repository_id", "name", name="uq_sbom_environment_names_repo_name"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # No FK: the webhook sees repositories before any SBOM has been ingested.
    repository_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repository_full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # production | staging | ignored; NULL = unmapped
    target: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # action | collector
    mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="action", server_default="action"
    )
    deploy_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_deployment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
