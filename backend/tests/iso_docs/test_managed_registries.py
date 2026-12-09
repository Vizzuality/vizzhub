"""Managed asset-inventory registries reject generic REST writes."""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from app.modules.iso_docs.models.registry_type import RegistryTypeDB
from app.modules.iso_docs.services.managed_registries import (
    EQUIPMENTS_TYPE_SLUG,
    MANAGED_DETAIL,
)

SCHEMA = [{"key": "serial_number", "label": "Serial", "type": "string", "required": True}]


async def _make_registry(
    db: AsyncSession, slug: str, title: str
) -> tuple[RegistryTypeDB, IsoDocNodeDB, RegistryRowDB]:
    rt = RegistryTypeDB(slug=slug, name=title, schema=SCHEMA)
    db.add(rt)
    await db.flush()
    node = IsoDocNodeDB(title=title, slug=slug, type="registry", registry_type_id=rt.id)
    db.add(node)
    await db.flush()
    row = RegistryRowDB(node_id=node.id, row_index=0, data={"serial_number": "SN-1"})
    db.add(row)
    await db.flush()
    return rt, node, row


@pytest_asyncio.fixture
async def managed_setup(db_session: AsyncSession) -> dict:
    rt, node, row = await _make_registry(db_session, EQUIPMENTS_TYPE_SLUG, "Equipments")
    plain_rt, plain_node, plain_row = await _make_registry(db_session, "plain-reg", "Plain")
    await db_session.commit()
    return {
        "type_id": str(rt.id),
        "node_id": str(node.id),
        "row_id": str(row.id),
        "plain_type_id": str(plain_rt.id),
        "plain_node_id": str(plain_node.id),
    }


def _assert_managed(resp) -> None:
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == MANAGED_DETAIL


@pytest.mark.asyncio
async def test_create_row_on_managed_registry_returns_409(client: AsyncClient, managed_setup: dict):
    resp = await client.post(
        f"/api/iso-docs/registries/{managed_setup['node_id']}/rows",
        json={"data": {"serial_number": "SN-2"}},
    )
    _assert_managed(resp)


@pytest.mark.asyncio
async def test_update_and_delete_row_on_managed_registry_return_409(
    client: AsyncClient, managed_setup: dict
):
    url = f"/api/iso-docs/registries/{managed_setup['node_id']}/rows/{managed_setup['row_id']}"
    _assert_managed(await client.patch(url, json={"data": {"serial_number": "X"}}))
    _assert_managed(await client.delete(url))


@pytest.mark.asyncio
async def test_reorder_import_copy_year_on_managed_registry_return_409(
    client: AsyncClient, managed_setup: dict
):
    base = f"/api/iso-docs/registries/{managed_setup['node_id']}"
    _assert_managed(await client.put(f"{base}/rows/reorder", json={"row_ids": []}))
    _assert_managed(
        await client.post(
            f"{base}/import",
            files={"file": ("t.csv", b"serial_number\nSN-9\n", "text/csv")},
        )
    )
    _assert_managed(
        await client.post(f"{base}/copy-year", params={"source_year": 2024, "target_year": 2025})
    )


@pytest.mark.asyncio
async def test_attachment_upload_on_managed_row_returns_409(
    client: AsyncClient, managed_setup: dict
):
    resp = await client.post(
        f"/api/iso-docs/registries/{managed_setup['node_id']}"
        f"/rows/{managed_setup['row_id']}/attachments",
        files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")},
    )
    _assert_managed(resp)


@pytest.mark.asyncio
async def test_update_and_delete_managed_registry_type_return_409(
    client: AsyncClient, managed_setup: dict
):
    url = f"/api/iso-docs/registry-types/{managed_setup['type_id']}"
    _assert_managed(await client.patch(url, json={"description": "x"}))
    _assert_managed(await client.delete(url))


@pytest.mark.asyncio
async def test_move_and_delete_managed_node_return_409(client: AsyncClient, managed_setup: dict):
    group = await client.post("/api/iso-docs/nodes", json={"title": "G", "type": "group"})
    url = f"/api/iso-docs/nodes/{managed_setup['node_id']}"
    _assert_managed(await client.patch(url, json={"parent_id": group.json()["id"]}))
    _assert_managed(await client.delete(url))


@pytest.mark.asyncio
async def test_rename_managed_node_title_is_allowed(client: AsyncClient, managed_setup: dict):
    resp = await client.patch(
        f"/api/iso-docs/nodes/{managed_setup['node_id']}", json={"title": "Renamed"}
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Renamed"


@pytest.mark.asyncio
async def test_unmanaged_registry_writes_still_work(client: AsyncClient, managed_setup: dict):
    resp = await client.post(
        f"/api/iso-docs/registries/{managed_setup['plain_node_id']}/rows",
        json={"data": {"serial_number": "SN-2"}},
    )
    assert resp.status_code == 201, resp.text


@pytest.mark.asyncio
async def test_registry_type_response_exposes_managed_flag(
    client: AsyncClient, managed_setup: dict
):
    managed = await client.get(f"/api/iso-docs/registry-types/{managed_setup['type_id']}")
    plain = await client.get(f"/api/iso-docs/registry-types/{managed_setup['plain_type_id']}")
    assert managed.json()["managed"] is True
    assert plain.json()["managed"] is False


@pytest.mark.asyncio
async def test_list_rows_and_export_on_managed_registry_work(
    client: AsyncClient, managed_setup: dict
):
    base = f"/api/iso-docs/registries/{managed_setup['node_id']}"
    assert (await client.get(f"{base}/rows")).status_code == 200
    assert (await client.get(f"{base}/export", params={"format": "csv"})).status_code == 200


@pytest.mark.asyncio
async def test_reparent_managed_node_via_reorder_returns_409(
    client: AsyncClient, managed_setup: dict
):
    group = await client.post("/api/iso-docs/nodes", json={"title": "G", "type": "group"})
    resp = await client.put(
        "/api/iso-docs/nodes/reorder",
        json={
            "items": [
                {"id": managed_setup["node_id"], "parent_id": group.json()["id"], "position": 0}
            ]
        },
    )
    _assert_managed(resp)
    tree = await client.get("/api/iso-docs/tree")
    assert managed_setup["node_id"] in [n["id"] for n in tree.json()]


@pytest.mark.asyncio
async def test_reorder_managed_node_within_same_parent_is_allowed(
    client: AsyncClient, managed_setup: dict
):
    resp = await client.put(
        "/api/iso-docs/nodes/reorder",
        json={"items": [{"id": managed_setup["node_id"], "parent_id": None, "position": 5}]},
    )
    assert resp.status_code == 200, resp.text
