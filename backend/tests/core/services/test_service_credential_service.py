import pytest

from app.core.services.service_credential_service import (
    SCOPE_MCP_READ,
    SCOPE_PROJECTS_READ,
    authenticate,
    create_credential,
    revoke,
    rotate,
)


@pytest.mark.asyncio
async def test_create_returns_plaintext_once_and_stores_hash(db_session):
    record, secret = await create_credential(db_session, "cerebro", [SCOPE_PROJECTS_READ])
    assert secret.startswith("vzh_svc_")
    assert record.secret_hash != secret and len(record.secret_hash) == 64
    assert record.prefix == secret[:16]
    assert record.scopes == [SCOPE_PROJECTS_READ]


@pytest.mark.asyncio
async def test_create_duplicate_name_raises(db_session):
    await create_credential(db_session, "cerebro", [])
    with pytest.raises(ValueError):
        await create_credential(db_session, "cerebro", [])


@pytest.mark.asyncio
async def test_authenticate_accepts_valid_rejects_revoked(db_session):
    _, secret = await create_credential(db_session, "cerebro", [])
    record = await authenticate(db_session, secret)
    assert record is not None and record.name == "cerebro"
    assert record.last_used_at is not None
    assert await revoke(db_session, "cerebro") is True
    assert await authenticate(db_session, secret) is None


@pytest.mark.asyncio
async def test_authenticate_rejects_unknown(db_session):
    await create_credential(db_session, "cerebro", [])
    assert await authenticate(db_session, "vzh_svc_test_unknown") is None


@pytest.mark.asyncio
async def test_revoke_unknown_returns_false(db_session):
    assert await revoke(db_session, "missing") is False


@pytest.mark.asyncio
async def test_rotate_invalidates_old_secret(db_session):
    _, old = await create_credential(db_session, "cerebro", [SCOPE_MCP_READ])
    new = await rotate(db_session, "cerebro")
    assert new != old
    assert await authenticate(db_session, old) is None
    record = await authenticate(db_session, new)
    assert record is not None and record.scopes == [SCOPE_MCP_READ]


@pytest.mark.asyncio
async def test_rotate_unknown_raises(db_session):
    with pytest.raises(ValueError):
        await rotate(db_session, "missing")
