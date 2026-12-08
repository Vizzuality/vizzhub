"""Exceptions to the crypto policy: approved, time-boxed waivers for a finding."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy import SbomPolicyExceptionDB


async def active_exception(
    db: AsyncSession, project_id: UUID, rule: str, subject: str, now: datetime
) -> SbomPolicyExceptionDB | None:
    return (
        (
            await db.execute(
                select(SbomPolicyExceptionDB)
                .where(
                    SbomPolicyExceptionDB.project_id == project_id,
                    SbomPolicyExceptionDB.rule == rule,
                    SbomPolicyExceptionDB.subject == subject,
                    SbomPolicyExceptionDB.status == "approved",
                    SbomPolicyExceptionDB.expires_at > now,
                )
                .order_by(SbomPolicyExceptionDB.expires_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
