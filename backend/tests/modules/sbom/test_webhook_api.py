"""Tests for POST /api/sbom/github-webhook."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.sbom.api import webhook as webhook_api
from app.modules.sbom.models.deploy_event import SbomDeployEventDB

URL = "/api/sbom/github-webhook"
SECRET = "test-webhook-secret"
OWNER_ID = 4242


@pytest.fixture(autouse=True)
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(sbom_github_webhook_secret=SECRET, sbom_allowed_owner_ids=[OWNER_ID])
    monkeypatch.setattr(webhook_api, "get_settings", lambda: settings)


def _payload(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "deployment_status": {"state": "success", "created_at": "2026-12-01T10:00:00Z"},
        "deployment": {"id": 777, "environment": "production", "sha": "a" * 40},
        "repository": {"id": 55, "full_name": "acme/widget", "owner": {"id": OWNER_ID}},
    }
    data.update(overrides)
    return data


def _sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def _post(
    client: AsyncClient,
    payload: dict[str, Any] | None = None,
    event: str = "deployment_status",
    signature: str | None = None,
) -> Any:
    body = json.dumps(payload if payload is not None else _payload()).encode()
    headers = {
        "X-GitHub-Event": event,
        "X-Hub-Signature-256": signature or _sign(body),
        "Content-Type": "application/json",
    }
    return await client.post(URL, content=body, headers=headers)


async def _count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(SbomDeployEventDB))).scalar_one()


@pytest.mark.asyncio
async def test_rejects_bad_signature(client: AsyncClient, db_session: AsyncSession) -> None:
    response = await _post(client, signature="sha256=" + "0" * 64)
    assert response.status_code == 401
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_rejects_missing_signature(client: AsyncClient) -> None:
    response = await client.post(URL, content=b"{}", headers={"X-GitHub-Event": "ping"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_503_without_secret(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(webhook_api, "get_settings", lambda: Settings())
    response = await _post(client)
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_ping_is_acknowledged(client: AsyncClient) -> None:
    response = await _post(client, payload={"zen": "x"}, event="ping")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_records_successful_production_deploy(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    response = await _post(client)
    assert response.status_code == 202, response.text
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.deployment_id == 777
    assert event.repository_id == 55
    assert event.repository_full_name == "acme/widget"
    assert event.environment == "production"
    assert event.commit_sha == "a" * 40
    assert event.deployed_at == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    assert event.status == "pending"


@pytest.mark.asyncio
async def test_webhook_records_staging_deploy(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    payload = _payload(deployment={"id": 779, "environment": "staging", "sha": "a" * 40})
    assert (await _post(client, payload)).status_code == 202
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.environment == "staging"


@pytest.mark.asyncio
async def test_github_actions_environment_is_case_insensitive(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    deployment = {
        "id": 780,
        "environment": "Production",
        "sha": "a" * 40,
        "creator": {"login": "github-actions[bot]"},
    }
    assert (await _post(client, _payload(deployment=deployment))).status_code == 202
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.environment == "production"


@pytest.mark.asyncio
async def test_other_integrations_keep_exact_environment(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # Vercel's "Production" cannot upload an SBOM; tracking it would only raise alerts.
    deployment = {
        "id": 781,
        "environment": "Production",
        "sha": "a" * 40,
        "creator": {"login": "vercel[bot]"},
    }
    assert (await _post(client, _payload(deployment=deployment))).status_code == 202
    assert await _count(db_session) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environment", "state"),
    [("preview", "success"), ("production", "failure"), ("prod", "success")],
)
async def test_ignores_unsupported_and_failed_states(
    client: AsyncClient, db_session: AsyncSession, environment: str, state: str
) -> None:
    payload = _payload(
        deployment_status={"state": state, "created_at": "2026-12-01T10:00:00Z"},
        deployment={"id": 778, "environment": environment, "sha": "a" * 40},
    )
    response = await _post(client, payload)
    assert response.status_code == 202
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_ignores_foreign_owner(client: AsyncClient, db_session: AsyncSession) -> None:
    payload = _payload(repository={"id": 55, "full_name": "x/y", "owner": {"id": 1}})
    response = await _post(client, payload)
    assert response.status_code == 202
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_ignores_other_events(client: AsyncClient, db_session: AsyncSession) -> None:
    response = await _post(client, event="push")
    assert response.status_code == 202
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_redelivery_is_idempotent(client: AsyncClient, db_session: AsyncSession) -> None:
    assert (await _post(client)).status_code == 202
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    event.status = "ok"
    await db_session.flush()
    assert (await _post(client)).status_code == 202
    assert await _count(db_session) == 1
    await db_session.refresh(event)
    assert event.status == "ok"


@pytest.mark.asyncio
async def test_naive_created_at_is_stored_as_utc(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    payload = _payload(deployment_status={"state": "success", "created_at": "2026-12-01T10:00:00"})
    assert (await _post(client, payload)).status_code == 202
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.deployed_at == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_rejects_oversized_content_length(client: AsyncClient) -> None:
    response = await client.post(
        URL,
        content=b"{}",
        headers={
            "X-GitHub-Event": "deployment_status",
            "Content-Length": str(webhook_api.MAX_BODY_BYTES + 1),
        },
    )
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_chunked_body_over_limit_is_cut_without_reading_it_all(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook_api, "MAX_BODY_BYTES", 1024)
    sent: list[int] = []

    async def chunks() -> Any:
        for _ in range(100):
            sent.append(512)
            yield b"x" * 512

    response = await client.post(
        URL,
        content=chunks(),
        headers={"X-GitHub-Event": "deployment_status", "X-Hub-Signature-256": "sha256=0"},
    )

    assert response.status_code == 413
    assert len(sent) < 100


@pytest.mark.asyncio
async def test_chunked_body_within_limit_keeps_exact_bytes_for_hmac(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    body = json.dumps(_payload()).encode()

    async def chunks() -> Any:
        for start in range(0, len(body), 7):
            yield body[start : start + 7]

    response = await client.post(
        URL,
        content=chunks(),
        headers={"X-GitHub-Event": "deployment_status", "X-Hub-Signature-256": _sign(body)},
    )

    assert response.status_code == 202
    assert await _count(db_session) == 1
