"""Asset inventory read API: device list and per-device movement history."""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from httpx._transports.asgi import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.main import app
from tests.iso_docs.asset_inventory_fixtures import seed_asset_inventory
from tests.iso_docs.test_classification_access import REGULAR_TOKEN, _override_user

BASE = "/api/iso-docs/asset-inventory"


@pytest_asyncio.fixture
async def seeded(db_session: AsyncSession) -> dict:
    return await seed_asset_inventory(db_session)


@pytest.mark.asyncio
async def test_list_devices_returns_all_with_status_and_holder(client: AsyncClient, seeded: dict):
    resp = await client.get(f"{BASE}/devices")
    assert resp.status_code == 200, resp.text
    devices = {d["serial_number"]: d for d in resp.json()}
    assert set(devices) == {"AAA111", "BBB222", "CCC333"}
    assert devices["AAA111"]["holder"] == "Ana Test"
    assert devices["AAA111"]["status"] == "Active"
    assert devices["AAA111"]["entry_date"] == "2025-01-10"
    assert devices["BBB222"]["holder"] is None
    assert devices["BBB222"]["status"] == "Stored"
    assert resp.json()[0]["serial_number"] == "AAA111"


@pytest.mark.asyncio
async def test_device_history_ordered_by_date(client: AsyncClient, seeded: dict):
    row_id = seeded["rows"]["AAA111"].id
    resp = await client.get(f"{BASE}/devices/{row_id}/history")
    assert resp.status_code == 200, resp.text
    history = resp.json()
    assert [m["status"] for m in history] == ["Assigned", "Transferred"]
    assert history[1]["from_user"] == "Old Holder"
    assert history[1]["to_user"] == "Ana Test"


@pytest.mark.asyncio
async def test_device_history_unknown_row_404(client: AsyncClient, seeded: dict):
    resp = await client.get(f"{BASE}/devices/{uuid4()}/history")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_registry_resolution_survives_node_rename(client: AsyncClient, seeded: dict):
    node_id = seeded["equipments_node"].id
    renamed = await client.patch(f"/api/iso-docs/nodes/{node_id}", json={"title": "Renamed"})
    assert renamed.status_code == 200, renamed.text
    resp = await client.get(f"{BASE}/devices")
    assert resp.status_code == 200
    assert len(resp.json()) == 3


@pytest.mark.asyncio
async def test_devices_forbidden_for_non_editor_outside_visible_roots(
    db_session: AsyncSession, seeded: dict
):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user(REGULAR_TOKEN)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get(f"{BASE}/devices")
            history = await c.get(f"{BASE}/devices/{seeded['rows']['AAA111'].id}/history")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert resp.status_code == 403
    assert history.status_code == 403
