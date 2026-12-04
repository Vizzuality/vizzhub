import logging
from uuid import uuid4

import pytest
from fastapi import APIRouter, Depends
from starlette.requests import Request

from app.core.api.deps import limiter
from app.core.api.internal_deps import ServiceCaller, require_service_scope, service_rate_key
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
    assert "service_auth_failed" in caplog.text
    assert secret not in caplog.text


@pytest.mark.asyncio
async def test_auth_failure_logs_no_part_of_a_foreign_bearer(client, probe_route, caplog):
    github_token = "ghp_test" + "q" * 32
    with caplog.at_level(logging.DEBUG):
        response = await client.get(probe_route, headers=_bearer(github_token))
    assert response.status_code == 401
    assert "service_auth_failed" in caplog.text
    assert "ghp_" not in caplog.text
    assert "qqqq" not in caplog.text


@pytest.mark.asyncio
async def test_auth_failure_logs_prefix_of_our_credential(client, probe_route, caplog):
    secret = "vzh_svc_test" + "x" * 40
    with caplog.at_level(logging.DEBUG):
        await client.get(probe_route, headers=_bearer(secret))
    assert "vzh_svc_testxxxx" in caplog.text


def _request(headers: dict[str, str], state_caller: ServiceCaller | None) -> Request:
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": ("203.0.113.9", 1234),
        "state": {},
    }
    request = Request(scope)
    if state_caller is not None:
        request.state.service_caller = state_caller
    return request


def test_rate_key_ignores_unverified_bearer():
    request = _request({"Authorization": "Bearer vzh_svc_test_random"}, None)
    assert service_rate_key(request) == "203.0.113.9"


def test_rate_key_uses_authenticated_caller():
    caller = ServiceCaller(id=uuid4(), name="cerebro", scopes=frozenset())
    assert service_rate_key(_request({}, caller)) == "svc:cerebro"


@pytest.fixture
def limited_route():
    router = APIRouter()

    @router.get("/_test_service_limited")
    @limiter.limit("2/minute", key_func=service_rate_key)
    async def limited(
        request: Request,
        caller: ServiceCaller = Depends(require_service_scope(SCOPE_PROJECTS_READ)),
    ) -> dict[str, str]:
        return {"name": caller.name}

    before = len(app.router.routes)
    app.include_router(router)
    yield "/_test_service_limited"
    del app.router.routes[before:]


@pytest.mark.asyncio
async def test_rate_limit_buckets_by_authenticated_credential(client, db_session, limited_route):
    _, secret = await create_credential(db_session, "cerebro", [SCOPE_PROJECTS_READ])
    statuses = [
        (await client.get(limited_route, headers=_bearer(secret))).status_code for _ in range(3)
    ]
    assert statuses == [200, 200, 429]
