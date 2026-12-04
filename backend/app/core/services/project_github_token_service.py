from dataclasses import dataclass
from datetime import date
from uuid import UUID

import structlog
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.models.project_github_token import GithubTokenStatus, ProjectGithubTokenDB
from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.core.token_encryption import decrypt_token, encrypt_token

logger = structlog.get_logger()


@dataclass(frozen=True)
class RevealedToken:
    """Decrypted token; SecretStr keeps it out of reprs (Sentry frame locals, tracebacks)."""

    token: SecretStr
    expires_at: date | None


async def get_status(db: AsyncSession, project_id: UUID) -> GithubTokenStatus | None:
    updater = aliased(UserDB)
    row = (
        await db.execute(
            select(ProjectGithubTokenDB, user_display_name_expr(updater))
            .outerjoin(updater, updater.id == ProjectGithubTokenDB.updated_by)
            .where(ProjectGithubTokenDB.project_id == project_id)
        )
    ).first()
    if row is None:
        return None
    token, updated_by_name = row
    return GithubTokenStatus(
        configured=True,
        last4=token.last4,
        expires_at=token.expires_at,
        updated_at=token.updated_at,
        updated_by_name=updated_by_name,
    )


async def set_token(
    db: AsyncSession,
    project_id: UUID,
    token: SecretStr,
    expires_at: date | None,
    user_id: UUID,
) -> GithubTokenStatus:
    row = await db.get(ProjectGithubTokenDB, project_id)
    if row is None:
        row = ProjectGithubTokenDB(project_id=project_id, created_by=user_id)
        db.add(row)
    # Unwrapped inline, never bound to a local, so no stack frame holds the plaintext.
    row.token_encrypted = encrypt_token(token.get_secret_value())
    row.last4 = token.get_secret_value()[-4:]
    row.expires_at = expires_at
    row.updated_by = user_id
    await db.flush()
    await db.refresh(row)
    logger.info(
        "project_github_token_set",
        project_id=str(project_id),
        user_id=str(user_id),
        last4=row.last4,
    )
    status = await get_status(db, project_id)
    if status is None:
        raise RuntimeError("project_github_token row missing right after flush")
    return status


async def delete_token(db: AsyncSession, project_id: UUID, user_id: UUID) -> str | None:
    """Delete the token; returns its last4, or None when none was stored."""
    result = await db.execute(
        delete(ProjectGithubTokenDB)
        .where(ProjectGithubTokenDB.project_id == project_id)
        .returning(ProjectGithubTokenDB.last4)
    )
    last4 = result.scalar_one_or_none()
    if last4 is not None:
        logger.info(
            "project_github_token_deleted",
            project_id=str(project_id),
            user_id=str(user_id),
            last4=last4,
        )
    return last4


async def reveal(db: AsyncSession, project_id: UUID) -> RevealedToken | None:
    """Decrypt the stored token. Only the internal service endpoint may call this."""
    row = await db.get(ProjectGithubTokenDB, project_id)
    if row is None:
        return None
    return RevealedToken(
        token=SecretStr(decrypt_token(row.token_encrypted)), expires_at=row.expires_at
    )
