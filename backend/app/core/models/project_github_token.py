from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, Text, desc
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base

_SET_NULL = "SET NULL"


class ProjectGithubTokenDB(Base):
    """GitHub write token of a project, Fernet-encrypted; the plaintext is never returned."""

    __tablename__ = "project_github_tokens"

    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    last4: Mapped[str] = mapped_column(String(4), nullable=False)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete=_SET_NULL), nullable=True
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete=_SET_NULL), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class GithubTokenAccessLogDB(Base):
    """Audit trail of every delivery of a project token to a machine caller."""

    __tablename__ = "github_token_access_log"
    __table_args__ = (
        Index("ix_github_token_access_log_project_accessed", "project_id", desc("accessed_at")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # SET NULL, not CASCADE: the audit trail must outlive the project it refers to.
    project_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("projects.id", ondelete=_SET_NULL), nullable=True
    )
    caller: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    # "app" (Cerebro GitHub App installation token) or "project_token".
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="project_token", server_default="project_token"
    )
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GithubTokenStatus(BaseModel):
    configured: bool
    last4: str | None = None
    expires_at: date | None = None
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class GithubTokenUpdate(BaseModel):
    # SecretStr masks the value in repr, so error reporters that dump frame locals
    # (Sentry) never see the plaintext.
    token: SecretStr = Field(min_length=20, max_length=255)
    expires_at: date | None = None

    @field_validator("token", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("token")
    @classmethod
    def _no_whitespace(cls, value: SecretStr) -> SecretStr:
        if any(ch.isspace() for ch in value.get_secret_value()):
            raise ValueError("token must not contain whitespace")
        return value
