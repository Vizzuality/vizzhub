import hashlib
import hmac
import secrets
from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.service_credential import ServiceCredentialDB

logger = structlog.get_logger()

CREDENTIAL_PREFIX = "vzh_svc_"
PREFIX_LENGTH = 16

SCOPE_PROJECTS_READ = "internal:projects:read"
SCOPE_GITHUB_TOKEN_READ = "internal:github_token:read"
SCOPE_MCP_READ = "mcp:read"


def _hash_secret(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def _new_secret() -> str:
    return CREDENTIAL_PREFIX + secrets.token_urlsafe(32)


async def _get_by_name(db: AsyncSession, name: str) -> ServiceCredentialDB | None:
    result = await db.execute(select(ServiceCredentialDB).where(ServiceCredentialDB.name == name))
    return result.scalar_one_or_none()


async def create_credential(
    db: AsyncSession, name: str, scopes: list[str]
) -> tuple[ServiceCredentialDB, str]:
    if await _get_by_name(db, name) is not None:
        raise ValueError(f"Service credential '{name}' already exists")
    plaintext = _new_secret()
    record = ServiceCredentialDB(
        name=name,
        secret_hash=_hash_secret(plaintext),
        prefix=plaintext[:PREFIX_LENGTH],
        scopes=list(scopes),
    )
    db.add(record)
    await db.flush()
    logger.info("service_credential_created", name=name, scopes=scopes, prefix=record.prefix)
    return record, plaintext


async def authenticate(db: AsyncSession, plaintext: str) -> ServiceCredentialDB | None:
    digest = _hash_secret(plaintext)
    result = await db.execute(
        select(ServiceCredentialDB).where(ServiceCredentialDB.secret_hash == digest)
    )
    record = result.scalar_one_or_none()
    if record is None or not hmac.compare_digest(record.secret_hash, digest):
        return None
    if record.revoked_at is not None:
        return None
    record.last_used_at = datetime.now(UTC)
    await db.flush()
    return record


async def revoke(db: AsyncSession, name: str) -> bool:
    record = await _get_by_name(db, name)
    if record is None or record.revoked_at is not None:
        return False
    record.revoked_at = datetime.now(UTC)
    await db.flush()
    logger.info("service_credential_revoked", name=name, prefix=record.prefix)
    return True


async def rotate(db: AsyncSession, name: str) -> str:
    record = await _get_by_name(db, name)
    if record is None or record.revoked_at is not None:
        raise ValueError(f"No active service credential named '{name}'")
    plaintext = _new_secret()
    record.secret_hash = _hash_secret(plaintext)
    record.prefix = plaintext[:PREFIX_LENGTH]
    await db.flush()
    logger.info("service_credential_rotated", name=name, prefix=record.prefix)
    return plaintext
