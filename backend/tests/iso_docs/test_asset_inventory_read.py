"""Asset inventory read API: device list and per-device movement history."""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from httpx._transports.asgi import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.models.user import UserDB
from app.main import app
from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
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


@pytest.mark.asyncio
async def test_people_lists_active_display_names_for_editor(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    db_session.add_all(
        [
            UserDB(
                email="gone.test@example.com", first_name="Gone", last_name="Test", active=False
            ),
            UserDB(email="legacy.test@example.com", name="Legacy Name", active=True),
            UserDB(email="bare.test@example.com", active=True),
        ]
    )
    await db_session.commit()
    resp = await client.get(f"{BASE}/people")
    assert resp.status_code == 200, resp.text
    people = resp.json()
    assert {"Ana Test", "Bea Test", "Legacy Name", "bare.test@example.com"} <= set(people)
    assert "Gone Test" not in people
    assert people == sorted(people, key=str.casefold)


@pytest.mark.asyncio
async def test_people_forbidden_for_non_editor(seeded: dict):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user(REGULAR_TOKEN)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get(f"{BASE}/people")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_device_history_sorts_on_parsed_dates(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    db_session.add(
        RegistryRowDB(
            node_id=seeded["movements_node"].id,
            row_index=5,
            # Epoch seconds: a raw-string sort would put it first, the parsed date is the latest.
            data={"date": 1767225600, "serial": "AAA111", "status": "Stored"},
        )
    )
    await db_session.commit()
    resp = await client.get(f"{BASE}/devices/{seeded['rows']['AAA111'].id}/history")
    assert resp.status_code == 200, resp.text
    assert [m["date"] for m in resp.json()] == ["2025-01-10", "2025-06-01", "2026-01-01"]


@pytest.mark.asyncio
async def test_ambiguous_registry_node_is_refused(
    client: AsyncClient, db_session: AsyncSession, seeded: dict
):
    db_session.add(
        IsoDocNodeDB(
            title="Equipments copy",
            slug="equipments-copy",
            type="registry",
            registry_type_id=seeded["equipments_node"].registry_type_id,
        )
    )
    await db_session.commit()
    resp = await client.get(f"{BASE}/devices")
    assert resp.status_code == 500
