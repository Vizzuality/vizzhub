"""Asset inventory create-device API."""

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


def _payload(**overrides) -> dict:
    body = {
        "equipment_name": "Laptop D",
        "description": "14 inch",
        "model": "Model X",
        "serial_number": "ddd444",
        "asset_owner": "Owner Co",
        "holder": "Bea Test",
        "date": "2026-02-01",
        "document": "DOC-1",
    }
    body.update(overrides)
    return body


async def _count(db: AsyncSession, node_id) -> int:
    return await db.scalar(
        select(func.count()).select_from(RegistryRowDB).where(RegistryRowDB.node_id == node_id)
    )


@pytest.mark.asyncio
async def test_create_device_with_holder_writes_device_and_assigned_movement(
    client: AsyncClient, seeded: dict
):
    resp = await client.post(f"{BASE}/devices", json=_payload())
    assert resp.status_code == 201, resp.text
    device = resp.json()
    assert device["serial_number"] == "DDD444"
    assert device["status"] == "Active"
    assert device["holder"] == "Bea Test"
    assert device["entry_date"] == "2026-02-01"
    assert device["delivery_doc"] == "DOC-1"
    assert device["asset_owner"] == "Owner Co"

    history = await client.get(f"{BASE}/devices/{device['row_id']}/history")
    assert history.status_code == 200, history.text
    movements = history.json()
    assert len(movements) == 1
    assert movements[0]["status"] == "Assigned"
    assert movements[0]["from_user"] is None
    assert movements[0]["to_user"] == "Bea Test"
    assert movements[0]["document"] == "DOC-1"
    assert movements[0]["date"] == "2026-02-01"


@pytest.mark.asyncio
async def test_create_device_to_storage_writes_stored_movement(client: AsyncClient, seeded: dict):
    resp = await client.post(
        f"{BASE}/devices", json=_payload(holder=None, document=None, serial_number="EEE555")
    )
    assert resp.status_code == 201, resp.text
    device = resp.json()
    assert device["status"] == "Stored"
    assert device["holder"] is None
    assert device["entry_date"] is None

    history = await client.get(f"{BASE}/devices/{device['row_id']}/history")
    movements = history.json()
    assert [m["status"] for m in movements] == ["Stored"]
    assert movements[0]["to_user"] is None


@pytest.mark.asyncio
async def test_create_device_duplicate_serial_normalized(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    before = await _count(db_session, seeded["equipments_node"].id)
    resp = await client.post(f"{BASE}/devices", json=_payload(serial_number=" aaa111 "))
    assert resp.status_code == 409, resp.text
    assert await _count(db_session, seeded["equipments_node"].id) == before


@pytest.mark.asyncio
async def test_create_device_duplicate_of_retired_serial_409(client: AsyncClient, seeded: dict):
    resp = await client.post(f"{BASE}/devices", json=_payload(serial_number="ccc333"))
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_create_device_unknown_holder_400(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    before = await _count(db_session, seeded["equipments_node"].id)
    resp = await client.post(f"{BASE}/devices", json=_payload(holder="Nobody Here"))
    assert resp.status_code == 400, resp.text
    assert "Unknown user: Nobody Here" in resp.text
    assert await _count(db_session, seeded["equipments_node"].id) == before


@pytest.mark.asyncio
async def test_create_device_blank_serial_400(client: AsyncClient, seeded: dict):
    resp = await client.post(f"{BASE}/devices", json=_payload(serial_number=""))
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_create_device_forbidden_for_non_editor(db_session: AsyncSession, seeded: dict):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user(REGULAR_TOKEN)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post(f"{BASE}/devices", json=_payload())
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert resp.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "document", ["javascript:alert(1)", "  JavaScript:alert(1)", "data:text/html,x"]
)
async def test_create_device_unsafe_document_scheme_400(
    client: AsyncClient, db_session: AsyncSession, seeded: dict, document: str
):
    equipments = await _count(db_session, seeded["equipments_node"].id)
    movements = await _count(db_session, seeded["movements_node"].id)
    resp = await client.post(f"{BASE}/devices", json=_payload(document=document))
    assert resp.status_code == 400, resp.text
    assert await _count(db_session, seeded["equipments_node"].id) == equipments
    assert await _count(db_session, seeded["movements_node"].id) == movements


@pytest.mark.asyncio
@pytest.mark.parametrize("document", ["https://docs.example.com/d", "DOC-2", "", None])
async def test_create_device_allowed_document_values(
    client: AsyncClient, seeded: dict, document: str | None
):
    resp = await client.post(f"{BASE}/devices", json=_payload(document=document))
    assert resp.status_code == 201, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["equipment_name", "asset_owner"])
async def test_create_device_whitespace_required_field_400(
    client: AsyncClient, seeded: dict, field: str
):
    resp = await client.post(f"{BASE}/devices", json=_payload(**{field: "   "}))
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_create_device_strips_name_and_owner(client: AsyncClient, seeded: dict):
    resp = await client.post(
        f"{BASE}/devices", json=_payload(equipment_name="  Laptop D ", asset_owner=" Owner Co ")
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["equipment_name"] == "Laptop D"
    assert resp.json()["asset_owner"] == "Owner Co"
