"""Individual components (packages) listed in an SBOM document."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SbomComponentDB(Base):
    __tablename__ = "sbom_components"
    __table_args__ = (
        Index("ix_sbom_components_normalized_name", "normalized_name"),
        Index("ix_sbom_components_document_id", "document_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sbom_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    purl: Mapped[str | None] = mapped_column(Text, nullable=True)
    licenses: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
