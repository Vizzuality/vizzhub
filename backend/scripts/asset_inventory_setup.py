"""One-off setup for the asset inventory widget (idempotent, dry-run by default).

Run once in production right after the deploy:

    DATABASE_URL=... python asset_inventory_setup.py --editor-email <email> [--apply]

Self-contained on purpose (asyncpg only, no app imports). Dry-run executes the
same logic inside a transaction and rolls it back.
"""

import argparse
import asyncio
import json
import os
import sys
from typing import Any

import asyncpg

EQUIPMENTS_SLUG = "asset-inventory-equipments"
MOVEMENTS_SLUG = "asset-inventory-movements"
WIDGET_KEY = "asset_inventory"
WIDGET_TITLE = "Asset Inventory - Devices"
WIDGET_SLUG = "asset-inventory-devices"
STORAGE_PLACEHOLDER = "almacén"
STATUS_COLUMN: dict[str, Any] = {
    "key": "status",
    "label": "Status",
    "type": "select",
    "required": True,
    "options": ["Active", "Stored", "Retired", "Sold", "Returned"],
}


def _set_column(schema: list[dict[str, Any]], key: str, **changes: Any) -> bool:
    for col in schema:
        if col.get("key") == key:
            before = dict(col)
            col.update(changes)
            return col != before
    return False


def _update_equipments_schema(schema: list[dict[str, Any]]) -> bool:
    changed = _set_column(schema, "user", required=False)
    if not any(col.get("key") == "status" for col in schema):
        schema.append(dict(STATUS_COLUMN))
        changed = True
    return changed


def _update_movements_schema(schema: list[dict[str, Any]]) -> bool:
    changed = _set_column(schema, "from_user", required=False)
    for col in schema:
        if col.get("key") == "status" and "Assigned" not in col.get("options", []):
            col["options"] = ["Assigned", *col.get("options", [])]
            changed = True
    return changed


async def _update_schema(conn: asyncpg.Connection, slug: str, update: Any) -> bool:
    row = await conn.fetchrow("SELECT id, schema FROM registry_types WHERE slug = $1", slug)
    if row is None:
        sys.exit(f"Registry type '{slug}' not found")
    schema = json.loads(row["schema"])
    if not update(schema):
        return False
    await conn.execute(
        "UPDATE registry_types SET schema = CAST($1 AS jsonb), updated_at = now() WHERE id = $2",
        json.dumps(schema),
        row["id"],
    )
    return True


async def _registry_rows(conn: asyncpg.Connection, slug: str) -> list[tuple[Any, dict[str, Any]]]:
    rows = await conn.fetch(
        "SELECT r.id, r.data FROM registry_rows r "
        "JOIN iso_doc_nodes n ON n.id = r.node_id "
        "JOIN registry_types t ON t.id = n.registry_type_id "
        "WHERE t.slug = $1 AND n.type = 'registry' ORDER BY r.row_index",
        slug,
    )
    return [(r["id"], json.loads(r["data"])) for r in rows]


async def _write_row(conn: asyncpg.Connection, row_id: Any, data: dict[str, Any]) -> None:
    await conn.execute(
        "UPDATE registry_rows SET data = CAST($1 AS jsonb), updated_at = now() WHERE id = $2",
        json.dumps(data),
        row_id,
    )


async def _backfill_devices(conn: asyncpg.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row_id, data in await _registry_rows(conn, EQUIPMENTS_SLUG):
        if data.get("status"):
            continue
        holder = data.get("user")
        if isinstance(holder, str) and holder.strip().casefold() == STORAGE_PLACEHOLDER:
            data.pop("user")
            status = "Stored"
        else:
            status = "Active"
        data["status"] = status
        await _write_row(conn, row_id, data)
        counts[status] = counts.get(status, 0) + 1
    return counts


async def _normalize_serials(conn: asyncpg.Connection, slug: str, key: str) -> int:
    changed = 0
    for row_id, data in await _registry_rows(conn, slug):
        value = data.get(key)
        if not isinstance(value, str):
            continue
        normalized = value.strip().upper()
        if normalized != value:
            data[key] = normalized
            await _write_row(conn, row_id, data)
            changed += 1
    return changed


async def _create_widget(conn: asyncpg.Connection, editor_email: str) -> bool:
    if await conn.fetchval("SELECT 1 FROM iso_doc_nodes WHERE widget_key = $1", WIDGET_KEY):
        return False
    editor_id = await conn.fetchval("SELECT id FROM users WHERE email = $1", editor_email)
    if editor_id is None:
        sys.exit(f"No user with email '{editor_email}'")
    equipments = await conn.fetchrow(
        "SELECT n.parent_id FROM iso_doc_nodes n "
        "JOIN registry_types t ON t.id = n.registry_type_id "
        "WHERE t.slug = $1 AND n.type = 'registry'",
        EQUIPMENTS_SLUG,
    )
    if equipments is None:
        sys.exit("Equipments registry node not found")
    parent_id = equipments["parent_id"]
    await conn.execute(
        "UPDATE iso_doc_nodes SET position = position + 1 WHERE parent_id IS NOT DISTINCT FROM $1",
        parent_id,
    )
    await conn.execute(
        "INSERT INTO iso_doc_nodes "
        "(id, title, slug, type, parent_id, position, widget_key, "
        "created_by_id, updated_by_id) "
        "VALUES (gen_random_uuid(), $1, $2, 'widget', $3, 0, $4, $5, $5)",
        WIDGET_TITLE,
        WIDGET_SLUG,
        parent_id,
        WIDGET_KEY,
        editor_id,
    )
    return True


async def apply_setup(conn: asyncpg.Connection, editor_email: str, apply: bool) -> dict[str, Any]:
    """Run the setup in one transaction; roll it back unless ``apply`` is set."""
    transaction = conn.transaction()
    await transaction.start()
    try:
        schemas_updated = int(
            await _update_schema(conn, EQUIPMENTS_SLUG, _update_equipments_schema)
        )
        schemas_updated += int(await _update_schema(conn, MOVEMENTS_SLUG, _update_movements_schema))
        result: dict[str, Any] = {
            "schemas_updated": schemas_updated,
            "devices_backfilled": await _backfill_devices(conn),
            "serials_normalized": {
                "equipments": await _normalize_serials(conn, EQUIPMENTS_SLUG, "serial_number"),
                "movements": await _normalize_serials(conn, MOVEMENTS_SLUG, "serial"),
            },
            "widget_created": await _create_widget(conn, editor_email),
        }
    except BaseException:
        await transaction.rollback()
        raise
    if apply:
        await transaction.commit()
    else:
        await transaction.rollback()
    return result


def _print_summary(result: dict[str, Any], apply: bool) -> None:
    print("APPLIED" if apply else "DRY RUN (rolled back)")
    print(f"  schemas updated:    {result['schemas_updated']}")
    backfilled = result["devices_backfilled"]
    print(f"  devices backfilled: {sum(backfilled.values())} {backfilled}")
    print(f"  serials normalized: {result['serials_normalized']}")
    print(f"  widget created:     {result['widget_created']}")


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--editor-email", required=True)
    parser.add_argument("--apply", action="store_true", help="commit (default: dry-run)")
    args = parser.parse_args()
    url = os.environ["DATABASE_URL"].replace("+asyncpg", "")
    conn = await asyncpg.connect(url)
    try:
        result = await apply_setup(conn, args.editor_email, args.apply)
    finally:
        await conn.close()
    _print_summary(result, args.apply)


if __name__ == "__main__":
    asyncio.run(_main())
