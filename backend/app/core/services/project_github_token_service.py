from datetime import date
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.models.project_github_token import GithubTokenStatus, ProjectGithubTokenDB
from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.core.token_encryption import decrypt_token, encrypt_token

logger = structlog.get_logger()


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
    db: AsyncSession, project_id: UUID, token: str, expires_at: date | None, user_id: UUID
) -> GithubTokenStatus:
    row = await db.get(ProjectGithubTokenDB, project_id)
    if row is None:
        row = ProjectGithubTokenDB(project_id=project_id, created_by=user_id)
        db.add(row)
    row.token_encrypted = encrypt_token(token)
    row.last4 = token[-4:]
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


async def reveal(db: AsyncSession, project_id: UUID) -> tuple[str, date | None] | None:
    """Decrypt the stored token. Only the internal service endpoint may call this."""
    row = await db.get(ProjectGithubTokenDB, project_id)
    if row is None:
        return None
    return decrypt_token(row.token_encrypted), row.expires_at
