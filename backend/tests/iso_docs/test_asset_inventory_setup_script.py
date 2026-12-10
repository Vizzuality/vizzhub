"""One-off production setup script for the asset inventory widget."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.user import UserDB
from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from app.modules.iso_docs.models.registry_type import RegistryTypeDB
from app.modules.iso_docs.services.managed_registries import (
    ASSET_INVENTORY_WIDGET_KEY,
    EQUIPMENTS_TYPE_SLUG,
    MOVEMENTS_TYPE_SLUG,
)
from tests.conftest import TEST_DATABASE_URL
from tests.iso_docs.asset_inventory_fixtures import EQUIPMENTS_SCHEMA, MOVEMENTS_SCHEMA

SCRIPT_PATH = Path(__file__).parents[2] / "scripts" / "asset_inventory_setup.py"
EDITOR_EMAIL = "editor.test@example.com"
CLEAN_VALIDATION = {
    "invalid_equipments": 0,
    "invalid_movements": 0,
    "duplicate_serials": 0,
    "active_without_holder": 0,
}


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location("asset_inventory_setup", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Document columns were typed links before they became uploads.
_DOC_KEYS = {"delivery_doc", "return_doc", "document"}


def _as_typed_link(col: dict[str, Any]) -> dict[str, Any]:
    return {**col, "type": "string"} if col["key"] in _DOC_KEYS else col


OLD_EQUIPMENTS_SCHEMA = [
    _as_typed_link({k: v for k, v in col.items() if k != "options"})
    | ({"required": True} if col["key"] == "user" else {})
    for col in EQUIPMENTS_SCHEMA
    if col["key"] != "status"
]
OLD_MOVEMENTS_SCHEMA = [
    {**col, "required": True}
    if col["key"] == "from_user"
    else {**col, "options": [o for o in col["options"] if o != "Assigned"]}
    if col["key"] == "status"
    else _as_typed_link(col)
    for col in MOVEMENTS_SCHEMA
]


async def _seed_old_state(db: AsyncSession) -> None:
    eq_type = RegistryTypeDB(
        slug=EQUIPMENTS_TYPE_SLUG, name="Equipments", schema=OLD_EQUIPMENTS_SCHEMA
    )
    mv_type = RegistryTypeDB(
        slug=MOVEMENTS_TYPE_SLUG, name="Movements", schema=OLD_MOVEMENTS_SCHEMA
    )
    parent = IsoDocNodeDB(title="Asset Inventory", slug="asset-inventory", type="group")
    db.add_all([eq_type, mv_type, parent])
    db.add(UserDB(email=EDITOR_EMAIL, first_name="Edi", last_name="Tor", active=True))
    await db.flush()
    eq_node = IsoDocNodeDB(
        title="Equipments",
        slug="equipments",
        type="registry",
        registry_type_id=eq_type.id,
        parent_id=parent.id,
        position=0,
    )
    mv_node = IsoDocNodeDB(
        title="Movements",
        slug="movements",
        type="registry",
        registry_type_id=mv_type.id,
        parent_id=parent.id,
        position=1,
    )
    db.add_all([eq_node, mv_node])
    await db.flush()
    equipments = [
        {"equipment_name": "Stock laptop", "serial_number": " abc1 ", "user": " Almace\u0301n "},
        {"equipment_name": "Held laptop", "serial_number": "DEF2", "user": "Ana Test"},
        {"equipment_name": "Done", "serial_number": "GHI3", "user": "Bea", "status": "Sold"},
    ]
    for index, data in enumerate(equipments):
        db.add(RegistryRowDB(node_id=eq_node.id, row_index=index, data=data))
    db.add(
        RegistryRowDB(
            node_id=mv_node.id,
            row_index=0,
            data={"date": "2025-01-01", "serial": "abc1", "status": "Stored"},
        )
    )
    await db.commit()


async def _snapshot(conn: asyncpg.Connection) -> dict[str, Any]:
    types = await conn.fetch("SELECT slug, schema FROM registry_types ORDER BY slug")
    rows = await conn.fetch("SELECT data FROM registry_rows ORDER BY data->>'equipment_name'")
    nodes = await conn.fetch("SELECT slug, position FROM iso_doc_nodes ORDER BY slug")
    return {
        "types": [(r["slug"], json.loads(r["schema"])) for r in types],
        "rows": [json.loads(r["data"]) for r in rows],
        "nodes": [(r["slug"], r["position"]) for r in nodes],
    }


@pytest_asyncio.fixture
async def conn(db_session: AsyncSession):
    await _seed_old_state(db_session)
    connection = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
    yield connection
    await connection.close()


@pytest.mark.asyncio
async def test_dry_run_writes_nothing(conn: asyncpg.Connection) -> None:
    script = _load_script()
    before = await _snapshot(conn)
    result = await script.apply_setup(conn, EDITOR_EMAIL, apply=False)
    assert result["widget_created"] is True
    assert result["devices_backfilled"] == {"Stored": 1, "Active": 1}
    assert await _snapshot(conn) == before


@pytest.mark.asyncio
async def test_setup_backfills_and_is_idempotent(conn: asyncpg.Connection) -> None:
    script = _load_script()
    result = await script.apply_setup(conn, EDITOR_EMAIL, apply=True)
    assert result["descriptions_updated"] == 2
    assert result["schemas_updated"] == 2
    assert result["validation"] == CLEAN_VALIDATION
    assert result["devices_backfilled"] == {"Stored": 1, "Active": 1}
    assert result["serials_normalized"] == {"equipments": 1, "movements": 1}
    assert result["widget_created"] is True

    state = await _snapshot(conn)
    types = dict(state["types"])
    assert types[EQUIPMENTS_TYPE_SLUG] == EQUIPMENTS_SCHEMA
    assert types[MOVEMENTS_TYPE_SLUG] == MOVEMENTS_SCHEMA
    by_name = {r["equipment_name"]: r for r in state["rows"] if "equipment_name" in r}
    assert by_name["Stock laptop"]["status"] == "Stored"
    assert "user" not in by_name["Stock laptop"]
    assert by_name["Stock laptop"]["serial_number"] == "ABC1"
    assert by_name["Held laptop"]["status"] == "Active"
    assert by_name["Held laptop"]["user"] == "Ana Test"
    assert by_name["Done"]["status"] == "Sold"
    assert any(r.get("serial") == "ABC1" for r in state["rows"])

    widget = await conn.fetchrow(
        "SELECT title, type, position, parent_id, created_by_id, updated_by_id "
        "FROM iso_doc_nodes WHERE widget_key = $1",
        ASSET_INVENTORY_WIDGET_KEY,
    )
    assert widget["title"] == "Asset Inventory - Devices"
    assert widget["type"] == "widget"
    assert widget["position"] == 0
    assert widget["created_by_id"] == widget["updated_by_id"] is not None
    assert dict(state["nodes"]) == {
        "asset-inventory": 0,
        "asset-inventory-devices": 0,
        "equipments": 1,
        "movements": 2,
    }

    second = await script.apply_setup(conn, EDITOR_EMAIL, apply=True)
    assert second == {
        "descriptions_updated": 0,
        "schemas_updated": 0,
        "devices_backfilled": {},
        "serials_normalized": {"equipments": 0, "movements": 0},
        "widget_created": False,
        "validation": CLEAN_VALIDATION,
        "validation_issues": [],
    }
    assert await _snapshot(conn) == state


@pytest.mark.asyncio
async def test_unknown_editor_aborts_without_writes(conn: asyncpg.Connection) -> None:
    script = _load_script()
    before = await _snapshot(conn)
    with pytest.raises(SystemExit):
        await script.apply_setup(conn, "nobody@example.com", apply=True)
    assert await _snapshot(conn) == before


async def _add_row(conn: asyncpg.Connection, slug: str, index: int, data: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO registry_rows (id, node_id, row_index, data, created_at, updated_at) "
        "SELECT gen_random_uuid(), n.id, $2, CAST($3 AS jsonb), now(), now() "
        "FROM iso_doc_nodes n JOIN registry_types t ON t.id = n.registry_type_id "
        "WHERE t.slug = $1",
        slug,
        index,
        json.dumps(data),
    )


@pytest.mark.asyncio
async def test_validation_report_lists_rows_the_widget_would_skip(
    conn: asyncpg.Connection,
) -> None:
    script = _load_script()
    await _add_row(conn, EQUIPMENTS_TYPE_SLUG, 10, {"serial_number": "NONAME1", "status": "Stored"})
    await _add_row(
        conn,
        EQUIPMENTS_TYPE_SLUG,
        11,
        {"equipment_name": "Bad date", "serial_number": "BAD9", "entry_date": "10/01/2025"},
    )
    await _add_row(
        conn,
        EQUIPMENTS_TYPE_SLUG,
        12,
        {"equipment_name": "Weird", "serial_number": "W1", "status": "Lost", "user": "X"},
    )
    await _add_row(
        conn, EQUIPMENTS_TYPE_SLUG, 13, {"equipment_name": "Dup", "serial_number": "def2 "}
    )
    await _add_row(conn, MOVEMENTS_TYPE_SLUG, 10, {"serial": "W1", "status": "Assigned"})
    await _add_row(conn, MOVEMENTS_TYPE_SLUG, 11, {"date": "2025-02-30", "status": "Lent"})

    result = await script.apply_setup(conn, EDITOR_EMAIL, apply=False)

    assert result["validation"] == {
        "invalid_equipments": 3,
        "invalid_movements": 2,
        "duplicate_serials": 1,
        # "Bad date" and "Dup" have no user and are backfilled to Active.
        "active_without_holder": 2,
    }
    issues = "\n".join(result["validation_issues"])
    assert "serial='NONAME1'" in issues and "missing equipment_name" in issues
    assert "entry_date not an ISO date ('10/01/2025')" in issues
    assert "status 'Lost' not allowed" in issues
    assert "serial 'DEF2' used by 2 equipment rows" in issues
    assert "name='Bad date'" in issues and "Active with no holder" in issues
    assert "date missing or not an ISO date (None)" in issues
    assert "missing serial" in issues and "status 'Lent' not allowed" in issues


@pytest.mark.asyncio
async def test_yearly_registry_type_aborts_without_writes(conn: asyncpg.Connection) -> None:
    script = _load_script()
    await conn.execute(
        "UPDATE registry_types SET is_yearly = true WHERE slug = $1", MOVEMENTS_TYPE_SLUG
    )
    before = await _snapshot(conn)
    with pytest.raises(SystemExit, match="is yearly"):
        await script.apply_setup(conn, EDITOR_EMAIL, apply=True)
    assert await _snapshot(conn) == before


@pytest.mark.asyncio
async def test_descriptions_are_semantic_and_reference_iso_clauses(
    conn: asyncpg.Connection,
) -> None:
    script = _load_script()
    await script.apply_setup(conn, EDITOR_EMAIL, apply=True)
    rows = await conn.fetch("SELECT slug, description FROM registry_types")
    descriptions = {r["slug"]: r["description"] for r in rows}
    for slug in (EQUIPMENTS_TYPE_SLUG, MOVEMENTS_TYPE_SLUG):
        text = descriptions[slug]
        assert "A.5.9" in text and "A.5.11" in text
        assert "Asset Inventory - Devices" in text and "read-only" in text
    assert "Stored" in descriptions[EQUIPMENTS_TYPE_SLUG]
    assert "Transferred" in descriptions[MOVEMENTS_TYPE_SLUG]
