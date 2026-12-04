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
from app.modules.sbom.models.environment_name import SbomEnvironmentNameDB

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


def _platform_payload(deployment_id: int, name: str, **deployment_extra: Any) -> dict[str, Any]:
    deployment = {
        "id": deployment_id,
        "environment": name,
        "sha": "b" * 40,
        "creator": {"login": "railway-app[bot]"},
        **deployment_extra,
    }
    return _payload(
        deployment=deployment,
        repository={"id": 56, "full_name": "acme/app", "owner": {"id": OWNER_ID}},
    )


async def _names(db: AsyncSession) -> list[SbomEnvironmentNameDB]:
    return list((await db.execute(select(SbomEnvironmentNameDB))).scalars())


async def _map(db: AsyncSession, name: str, target: str, mode: str = "action") -> None:
    db.add(
        SbomEnvironmentNameDB(
            repository_id=56,
            repository_full_name="acme/app",
            name=name,
            target=target,
            mode=mode,
        )
    )
    await db.flush()


@pytest.mark.asyncio
async def test_unmapped_platform_name_is_recorded_not_tracked(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    response = await _post(client, _platform_payload(900, "acme-app / production"))
    assert response.json()["result"] == "ignored"
    (row,) = await _names(db_session)
    assert (row.name, row.target, row.deploy_count) == ("acme-app / production", None, 1)
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_mapped_name_creates_event_with_kind_and_raw_name(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _map(db_session, "acme-app / production", "production", "collector")
    response = await _post(client, _platform_payload(901, "acme-app / production"))
    assert response.json()["result"] == "recorded"
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.environment == "production"
    assert event.raw_environment == "acme-app / production"
    assert event.collection_mode == "collector"
    assert event.expected_components is None


@pytest.mark.asyncio
async def test_ignored_mapping_overrides_default_rule(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _map(db_session, "production", "ignored")
    await _post(client, _platform_payload(902, "production"))
    assert await _count(db_session) == 0


@pytest.mark.asyncio
async def test_redelivery_does_not_count_twice(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _map(db_session, "acme-app / production", "production")
    payload = _platform_payload(903, "acme-app / production")
    await _post(client, payload)
    await _post(client, payload)
    (row,) = await _names(db_session)
    assert row.deploy_count == 1
    assert await _count(db_session) == 1
    await _post(client, _platform_payload(904, "acme-app / production"))
    await db_session.refresh(row)
    assert row.deploy_count == 2


def _flightcontrol(services: list[dict[str, str]]) -> dict[str, Any]:
    return {"payload": {"deployment": {"serviceDeployments": services}}}


@pytest.mark.asyncio
async def test_flightcontrol_expected_components_skip_unchanged_and_managed(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _map(db_session, "production", "production", "collector")
    services = [
        {"serviceGivenId": "client", "type": "web", "status": "PROVISIONING"},
        {"serviceGivenId": "api", "type": "web", "status": "NO_CHANGE"},
        {"serviceGivenId": "db", "type": "rds", "status": "PROVISIONING"},
    ]
    await _post(client, _platform_payload(905, "production", **_flightcontrol(services)))
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.expected_components == ["client"]


@pytest.mark.asyncio
async def test_flightcontrol_components_use_service_name_not_given_id(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # Real payloads: serviceGivenId carries a random mixed-case suffix that is no valid
    # component name; serviceName is the stable, readable one.
    await _map(db_session, "production", "production", "collector")
    services = [
        {
            "serviceGivenId": "acme-api-6jwYRx",
            "serviceName": "acme-api",
            "type": "web",
            "status": "PROVISIONING",
        },
        {
            "serviceGivenId": "acme-worker-Ab12",
            "serviceName": "Acme Worker",
            "type": "worker",
            "status": "PROVISIONING",
        },
    ]
    await _post(client, _platform_payload(908, "production", **_flightcontrol(services)))
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.expected_components == ["acme-api"]


@pytest.mark.asyncio
async def test_flightcontrol_nothing_redeployed_creates_no_event(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _map(db_session, "production", "production", "collector")
    services = [{"serviceGivenId": "api", "type": "web", "status": "NO_CHANGE"}]
    await _post(client, _platform_payload(906, "production", **_flightcontrol(services)))
    assert await _count(db_session) == 0
    assert len(await _names(db_session)) == 1


@pytest.mark.asyncio
async def test_failed_state_does_not_record_name(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    payload = _platform_payload(907, "production")
    payload["deployment_status"]["state"] = "failure"
    await _post(client, payload)
    assert await _names(db_session) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("free_form", ['{"x":1}', "plain", 7, ["a"], None])
async def test_non_dict_deployment_payload_is_not_flightcontrol(
    client: AsyncClient, db_session: AsyncSession, free_form: Any
) -> None:
    await _map(db_session, "production", "production")
    response = await _post(client, _platform_payload(908, "production", payload=free_form))
    assert response.status_code == 202
    assert response.json()["result"] == "recorded"
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.expected_components is None


@pytest.mark.asyncio
async def test_unmapped_default_rule_stores_classified_name(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    payload = _platform_payload(909, "Production-EU", creator={"login": "github-actions[bot]"})
    await _post(client, payload)
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.environment == "production-eu"
    assert event.raw_environment == "Production-EU"
    assert event.collection_mode == "action"


@pytest.mark.asyncio
async def test_long_environment_name_is_recorded(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    name = "acme-app / " + "x" * 139
    await _map(db_session, name, "production", "collector")
    response = await _post(client, _platform_payload(910, name))
    assert response.status_code == 202
    assert response.json()["result"] == "recorded"
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.raw_environment == name


@pytest.mark.asyncio
async def test_unmapped_long_production_name_does_not_fail(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    name = "production-" + "x" * 189
    response = await _post(client, _platform_payload(911, name))
    assert response.status_code == 202
    event = (await db_session.execute(select(SbomDeployEventDB))).scalar_one()
    assert event.environment == name


@pytest.mark.asyncio
async def test_over_long_environment_name_is_ignored(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    response = await _post(client, _platform_payload(912, "e" * 300))
    assert response.status_code == 202
    assert response.json()["result"] == "ignored"
    assert await _names(db_session) == []
    assert await _count(db_session) == 0
