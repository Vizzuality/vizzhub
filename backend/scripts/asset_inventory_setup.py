"""One-off setup for the asset inventory widget (idempotent, dry-run by default).

Run once in production right after the deploy:

    DATABASE_URL=... python asset_inventory_setup.py --editor-email <email> [--apply]

Self-contained on purpose (asyncpg only, no app imports). Dry-run executes the
same logic inside a transaction and rolls it back.
"""

import argparse
import asyncio
import datetime as dt
import json
import os
import sys
import unicodedata
from typing import Any

import asyncpg

EQUIPMENTS_SLUG = "asset-inventory-equipments"
MOVEMENTS_SLUG = "asset-inventory-movements"
WIDGET_KEY = "asset_inventory"
WIDGET_TITLE = "Asset Inventory - Devices"
WIDGET_SLUG = "asset-inventory-devices"
STORAGE_PLACEHOLDER = unicodedata.normalize("NFC", "almacén")
DEVICE_STATUSES = ["Active", "Stored", "Retired", "Sold", "Returned"]
MOVEMENT_STATUSES = ["Assigned", "Transferred", "Stored", "Retired", "Sold", "Returned"]
STATUS_COLUMN: dict[str, Any] = {
    "key": "status",
    "label": "Status",
    "type": "select",
    "required": True,
    "options": DEVICE_STATUSES,
}
EQUIPMENTS_DESCRIPTION = (
    "Inventory of company devices (laptops, phones, monitors and other equipment), one row "
    "per physical device. Tracks equipment name, description, model, serial number (unique, "
    "upper-cased), current holder (user, empty when not assigned), status (Active = with a "
    "person, Stored = in storage, Retired, Sold, Returned = returned to the provider), "
    "entry/return dates with their delivery/return documents, and the asset owner. Managed "
    "from the Asset Inventory - Devices widget; read-only everywhere else. ISO 27001 A.5.9 "
    "(inventory of information and other associated assets) and A.5.11 (return of assets)."
)
MOVEMENTS_DESCRIPTION = (
    "Chain of custody of company devices: one row per hand-over, linked to the device by "
    "serial number. Tracks the date, from user (empty for a first assignment or when the "
    "device comes from storage), to user, the supporting document and the movement status "
    "(Assigned = first hand-over or from storage, Transferred = person to person, Stored, "
    "Retired, Sold, Returned = returned to the provider). Written by the Asset Inventory - "
    "Devices widget on every transfer; read-only everywhere else. ISO 27001 A.5.9 (inventory "
    "of information and other associated assets) and A.5.11 (return of assets)."
)


def _set_column(schema: list[dict[str, Any]], key: str, **changes: Any) -> bool:
    for col in schema:
        if col.get("key") == key:
            before = dict(col)
            col.update(changes)
            return col != before
    return False


def _update_equipments_schema(schema: list[dict[str, Any]]) -> bool:
    changed = _set_column(schema, "user", required=False)
    for key in ("delivery_doc", "return_doc"):
        changed = _set_column(schema, key, type="attachment") or changed
    if not any(col.get("key") == "status" for col in schema):
        schema.append(dict(STATUS_COLUMN))
        changed = True
    return changed


def _update_movements_schema(schema: list[dict[str, Any]]) -> bool:
    changed = _set_column(schema, "from_user", required=False)
    changed = _set_column(schema, "document", type="attachment") or changed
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


def _is_storage_placeholder(holder: Any) -> bool:
    if not isinstance(holder, str):
        return False
    return unicodedata.normalize("NFC", holder).strip().casefold() == STORAGE_PLACEHOLDER


async def _check_type(conn: asyncpg.Connection, slug: str, description: str) -> bool:
    """Abort on a yearly registry (the widget ignores years); refresh the description."""
    row = await conn.fetchrow(
        "SELECT id, is_yearly, description FROM registry_types WHERE slug = $1", slug
    )
    if row is None:
        sys.exit(f"Registry type '{slug}' not found")
    if row["is_yearly"]:
        sys.exit(f"Registry type '{slug}' is yearly; the asset inventory needs is_yearly = false")
    if row["description"] == description:
        return False
    await conn.execute(
        "UPDATE registry_types SET description = $1, updated_at = now() WHERE id = $2",
        description,
        row["id"],
    )
    return True


async def _backfill_devices(conn: asyncpg.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row_id, data in await _registry_rows(conn, EQUIPMENTS_SLUG):
        if data.get("status"):
            continue
        holder = data.get("user")
        if _is_storage_placeholder(holder):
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


def _blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def _bad_date(value: Any, required: bool) -> bool:
    if value is None or value == "":
        return required
    if not isinstance(value, str):
        return True
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return True
    return False


def _equipment_problems(data: dict[str, Any]) -> list[str]:
    problems = [
        f"missing {key}" for key in ("equipment_name", "serial_number") if _blank(data.get(key))
    ]
    problems += [
        f"{key} not an ISO date ({data[key]!r})"
        for key in ("entry_date", "return_date")
        if _bad_date(data.get(key), required=False)
    ]
    if data.get("status") not in DEVICE_STATUSES:
        problems.append(f"status {data.get('status')!r} not allowed")
    return problems


def _movement_problems(data: dict[str, Any]) -> list[str]:
    problems = []
    if _bad_date(data.get("date"), required=True):
        problems.append(f"date missing or not an ISO date ({data.get('date')!r})")
    if _blank(data.get("serial")):
        problems.append("missing serial")
    if data.get("status") not in MOVEMENT_STATUSES:
        problems.append(f"status {data.get('status')!r} not allowed")
    return problems


def _label(row_id: Any, data: dict[str, Any], serial_key: str) -> str:
    return f"row {row_id} serial={data.get(serial_key)!r} name={data.get('equipment_name')!r}"


async def _validation_report(conn: asyncpg.Connection) -> dict[str, Any]:
    """Rows the widget will skip (they fail validation) or that need a human decision."""
    issues: list[str] = []
    counts = {
        "invalid_equipments": 0,
        "invalid_movements": 0,
        "duplicate_serials": 0,
        "active_without_holder": 0,
    }
    by_serial: dict[str, list[tuple[Any, dict[str, Any]]]] = {}
    for row_id, data in await _registry_rows(conn, EQUIPMENTS_SLUG):
        if problems := _equipment_problems(data):
            counts["invalid_equipments"] += 1
            issues.append(
                f"equipment {_label(row_id, data, 'serial_number')}: {'; '.join(problems)}"
            )
        if data.get("status") == "Active" and _blank(data.get("user")):
            counts["active_without_holder"] += 1
            issues.append(
                f"equipment {_label(row_id, data, 'serial_number')}: Active with no holder"
            )
        serial = data.get("serial_number")
        if isinstance(serial, str) and serial.strip():
            by_serial.setdefault(serial.strip().upper(), []).append((row_id, data))
    for serial, rows in by_serial.items():
        if len(rows) > 1:
            counts["duplicate_serials"] += 1
            labels = ", ".join(f"row {rid} name={d.get('equipment_name')!r}" for rid, d in rows)
            issues.append(f"serial {serial!r} used by {len(rows)} equipment rows: {labels}")
    for row_id, data in await _registry_rows(conn, MOVEMENTS_SLUG):
        if problems := _movement_problems(data):
            counts["invalid_movements"] += 1
            issues.append(f"movement {_label(row_id, data, 'serial')}: {'; '.join(problems)}")
    return {"counts": counts, "issues": issues}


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
        descriptions_updated = int(await _check_type(conn, EQUIPMENTS_SLUG, EQUIPMENTS_DESCRIPTION))
        descriptions_updated += int(await _check_type(conn, MOVEMENTS_SLUG, MOVEMENTS_DESCRIPTION))
        schemas_updated = int(
            await _update_schema(conn, EQUIPMENTS_SLUG, _update_equipments_schema)
        )
        schemas_updated += int(await _update_schema(conn, MOVEMENTS_SLUG, _update_movements_schema))
        result: dict[str, Any] = {
            "descriptions_updated": descriptions_updated,
            "schemas_updated": schemas_updated,
            "devices_backfilled": await _backfill_devices(conn),
            "serials_normalized": {
                "equipments": await _normalize_serials(conn, EQUIPMENTS_SLUG, "serial_number"),
                "movements": await _normalize_serials(conn, MOVEMENTS_SLUG, "serial"),
            },
            "widget_created": await _create_widget(conn, editor_email),
        }
        report = await _validation_report(conn)
        result["validation"] = report["counts"]
        result["validation_issues"] = report["issues"]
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
    print(f"  descriptions updated: {result['descriptions_updated']}")
    print(f"  schemas updated:      {result['schemas_updated']}")
    backfilled = result["devices_backfilled"]
    print(f"  devices backfilled:   {sum(backfilled.values())} {backfilled}")
    print(f"  serials normalized:   {result['serials_normalized']}")
    print(f"  widget created:       {result['widget_created']}")
    print(f"  validation:           {result['validation']}")
    if result["validation_issues"]:
        print("Rows the widget will skip or that need a decision (fix them in the registries):")
        for issue in result["validation_issues"]:
            print(f"  - {issue}")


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
