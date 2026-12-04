import logging

import pytest
from fastapi import APIRouter, Depends

from app.core.api.internal_deps import ServiceCaller, require_service_scope
from app.core.services.service_credential_service import (
    SCOPE_MCP_READ,
    SCOPE_PROJECTS_READ,
    create_credential,
    revoke,
)
from app.main import app


@pytest.fixture
def probe_route():
    router = APIRouter()

    @router.get("/_test_service_probe")
    async def probe(
        caller: ServiceCaller = Depends(require_service_scope(SCOPE_PROJECTS_READ)),
    ) -> dict[str, str]:
        return {"name": caller.name}

    before = len(app.router.routes)
    app.include_router(router)
    yield "/_test_service_probe"
    del app.router.routes[before:]


def _bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


@pytest.mark.asyncio
async def test_missing_header_401(client, probe_route):
    response = await client.get(probe_route)
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_service_credential"


@pytest.mark.asyncio
async def test_unknown_secret_401(client, probe_route):
    response = await client.get(probe_route, headers=_bearer("vzh_svc_test_unknown"))
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_revoked_401(client, db_session, probe_route):
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_PROJECTS_READ])
    await revoke(db_session, "cerebro")
    response = await client.get(probe_route, headers=_bearer(secret))
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_wrong_scope_403(client, db_session, probe_route):
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_MCP_READ])
    response = await client.get(probe_route, headers=_bearer(secret))
    assert response.status_code == 403
    assert response.json()["detail"] == "missing_scope"


@pytest.mark.asyncio
async def test_valid_returns_caller(client, db_session, probe_route):
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_PROJECTS_READ])
    response = await client.get(probe_route, headers=_bearer(secret))
    assert response.status_code == 200 and response.json() == {"name": "cerebro"}


@pytest.mark.asyncio
async def test_auth_failure_log_has_no_secret(client, probe_route, caplog):
    secret = "vzh_svc_test" + "x" * 40
    with caplog.at_level(logging.DEBUG):
        response = await client.get(probe_route, headers=_bearer(secret))
    assert response.status_code == 401
    assert secret not in caplog.text
