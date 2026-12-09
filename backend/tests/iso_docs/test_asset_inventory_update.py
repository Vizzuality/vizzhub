"""Asset inventory update-device API."""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.iso_docs.asset_inventory_fixtures import seed_asset_inventory

BASE = "/api/iso-docs/asset-inventory"


@pytest_asyncio.fixture
async def seeded(db_session: AsyncSession) -> dict:
    return await seed_asset_inventory(db_session)


async def _patch(client: AsyncClient, seeded: dict, serial: str, body: dict):
    row_id = seeded["rows"][serial].id
    return await client.patch(f"{BASE}/devices/{row_id}", json=body)


@pytest.mark.asyncio
async def test_update_device_descriptive_fields(client: AsyncClient, seeded: dict):
    resp = await _patch(
        client,
        seeded,
        "AAA111",
        {"equipment_name": "Laptop Z", "description": "14 inch", "model": "M1", "asset_owner": "X"},
    )
    assert resp.status_code == 200, resp.text
    device = resp.json()
    assert device["equipment_name"] == "Laptop Z"
    assert device["description"] == "14 inch"
    assert device["model"] == "M1"
    assert device["asset_owner"] == "X"
    assert device["holder"] == "Ana Test"
    assert device["status"] == "Active"

    resp = await _patch(client, seeded, "AAA111", {"description": None})
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] is None
    assert resp.json()["model"] == "M1"


@pytest.mark.asyncio
async def test_update_serial_rewrites_history(client: AsyncClient, seeded: dict):
    resp = await _patch(client, seeded, "AAA111", {"serial_number": " new999 "})
    assert resp.status_code == 200, resp.text
    assert resp.json()["serial_number"] == "NEW999"
    history = await client.get(f"{BASE}/devices/{seeded['rows']['AAA111'].id}/history")
    assert len(history.json()) == 2


@pytest.mark.asyncio
async def test_update_same_serial_is_noop(client: AsyncClient, seeded: dict):
    resp = await _patch(client, seeded, "AAA111", {"serial_number": "aaa111"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["serial_number"] == "AAA111"


@pytest.mark.asyncio
async def test_update_serial_duplicate_409(client: AsyncClient, seeded: dict):
    resp = await _patch(client, seeded, "AAA111", {"serial_number": "bbb222"})
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_update_device_rejects_holder_and_status_400(client: AsyncClient, seeded: dict):
    for body in ({"user": "Bea Test"}, {"holder": "Bea Test"}, {"status": "Stored"}):
        resp = await _patch(client, seeded, "AAA111", body)
        assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_update_required_field_empty_400(client: AsyncClient, seeded: dict):
    resp = await _patch(client, seeded, "AAA111", {"equipment_name": ""})
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_update_unknown_device_404(client: AsyncClient, seeded: dict):
    resp = await client.patch(f"{BASE}/devices/{seeded['equipments_node'].id}", json={"model": "M"})
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["equipment_name", "asset_owner"])
async def test_update_whitespace_required_field_400(client: AsyncClient, seeded: dict, field: str):
    resp = await _patch(client, seeded, "AAA111", {field: "   "})
    assert resp.status_code == 400, resp.text
