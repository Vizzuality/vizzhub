"""Asset inventory transfer-device API."""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from httpx._transports.asgi import ASGITransport
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.main import app
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from tests.iso_docs.asset_inventory_fixtures import seed_asset_inventory
from tests.iso_docs.test_classification_access import REGULAR_TOKEN, _override_user

BASE = "/api/iso-docs/asset-inventory"


@pytest_asyncio.fixture
async def seeded(db_session: AsyncSession) -> dict:
    return await seed_asset_inventory(db_session)


def _body(**overrides) -> dict:
    body = {"destination": "person", "to_user": "Bea Test", "date": "2026-02-01", "document": "D-1"}
    body.update(overrides)
    return body


async def _transfer(client: AsyncClient, seeded: dict, serial: str, **overrides):
    row_id = seeded["rows"][serial].id
    return await client.post(f"{BASE}/devices/{row_id}/transfer", json=_body(**overrides))


async def _history(client: AsyncClient, seeded: dict, serial: str) -> list[dict]:
    row_id = seeded["rows"][serial].id
    return (await client.get(f"{BASE}/devices/{row_id}/history")).json()


async def _count(db: AsyncSession, node_id) -> int:
    return await db.scalar(
        select(func.count()).select_from(RegistryRowDB).where(RegistryRowDB.node_id == node_id)
    )


@pytest.mark.asyncio
async def test_transfer_person_to_person(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111")
    assert resp.status_code == 200, resp.text
    device = resp.json()
    assert device["holder"] == "Bea Test"
    assert device["status"] == "Active"
    assert device["entry_date"] == "2026-02-01"
    assert device["delivery_doc"] == "D-1"
    last = (await _history(client, seeded, "AAA111"))[-1]
    assert last["status"] == "Transferred"
    assert last["from_user"] == "Ana Test"
    assert last["to_user"] == "Bea Test"


@pytest.mark.asyncio
async def test_transfer_from_storage_is_assigned(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "BBB222", to_user="Ana Test")
    assert resp.status_code == 200, resp.text
    assert resp.json()["holder"] == "Ana Test"
    assert resp.json()["status"] == "Active"
    history = await _history(client, seeded, "BBB222")
    assert history[-1]["status"] == "Assigned"
    assert history[-1]["from_user"] is None


@pytest.mark.asyncio
async def test_transfer_to_storage(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", destination="storage", to_user=None)
    assert resp.status_code == 200, resp.text
    assert resp.json()["holder"] is None
    assert resp.json()["status"] == "Stored"
    last = (await _history(client, seeded, "AAA111"))[-1]
    assert last["status"] == "Stored"
    assert last["from_user"] == "Ana Test"
    assert last["to_user"] is None


@pytest.mark.asyncio
async def test_transfer_retire_sets_return_fields(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", destination="retired", to_user=None)
    assert resp.status_code == 200, resp.text
    device = resp.json()
    assert device["status"] == "Retired"
    assert device["holder"] is None
    assert device["return_date"] == "2026-02-01"
    assert device["return_doc"] == "D-1"
    last = (await _history(client, seeded, "AAA111"))[-1]
    assert last["status"] == "Retired"
    assert last["from_user"] == "Ana Test"


@pytest.mark.asyncio
async def test_transfer_sold_from_storage(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "BBB222", destination="sold", to_user=None)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "Sold"
    assert (await _history(client, seeded, "BBB222"))[-1]["from_user"] is None


@pytest.mark.asyncio
async def test_transfer_gone_device_409(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "CCC333")
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_transfer_to_same_holder_409(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", to_user="Ana Test")
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_transfer_stored_to_storage_409(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "BBB222", destination="storage", to_user=None)
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_transfer_before_last_movement_rejected_and_nothing_written(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    before = await _count(db_session, seeded["movements_node"].id)
    resp = await _transfer(client, seeded, "AAA111", date="2025-05-01")
    assert resp.status_code == 409, resp.text
    assert await _count(db_session, seeded["movements_node"].id) == before
    device = (await client.get(f"{BASE}/devices")).json()
    ana = next(d for d in device if d["serial_number"] == "AAA111")
    assert ana["holder"] == "Ana Test"


@pytest.mark.asyncio
async def test_transfer_on_latest_movement_date_allowed(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", date="2025-06-01")
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_transfer_person_without_to_user_400(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", to_user=None)
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_transfer_to_storage_with_to_user_400(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", destination="storage")
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_transfer_unknown_user_400(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", to_user="Nobody Here")
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_transfer_unknown_device_404(client: AsyncClient, seeded: dict):
    resp = await client.post(
        f"{BASE}/devices/{seeded['equipments_node'].id}/transfer", json=_body()
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_transfer_forbidden_for_non_editor(db_session: AsyncSession, seeded: dict):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user(REGULAR_TOKEN)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            row_id = seeded["rows"]["AAA111"].id
            resp = await c.post(f"{BASE}/devices/{row_id}/transfer", json=_body())
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert resp.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("document", ["javascript:alert(1)", "data:text/html,x", "vbscript:x"])
async def test_transfer_unsafe_document_scheme_400(
    client: AsyncClient, db_session: AsyncSession, seeded: dict, document: str
):
    movements = await _count(db_session, seeded["movements_node"].id)
    resp = await _transfer(client, seeded, "AAA111", document=document)
    assert resp.status_code == 400, resp.text
    assert await _count(db_session, seeded["movements_node"].id) == movements
    device = next(
        d for d in (await client.get(f"{BASE}/devices")).json() if d["serial_number"] == "AAA111"
    )
    assert device["holder"] == "Ana Test"


@pytest.mark.asyncio
async def test_transfer_https_document_allowed(client: AsyncClient, seeded: dict):
    resp = await _transfer(client, seeded, "AAA111", document="https://docs.example.com/t")
    assert resp.status_code == 200, resp.text
    assert resp.json()["delivery_doc"] == "https://docs.example.com/t"
