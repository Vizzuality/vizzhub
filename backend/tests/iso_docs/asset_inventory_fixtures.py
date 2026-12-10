"""Shared seed for asset inventory tests: registry types, nodes, rows, users."""

from typing import Any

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

DEVICE_STATUSES = ["Active", "Stored", "Retired", "Sold", "Returned"]
MOVEMENT_STATUSES = ["Assigned", "Transferred", "Stored", "Retired", "Sold", "Returned"]

EQUIPMENTS_SCHEMA: list[dict[str, Any]] = [
    {"key": "entry_date", "label": "Entry date", "type": "date"},
    {"key": "return_date", "label": "Return date", "type": "date"},
    {"key": "equipment_name", "label": "Equipment", "type": "string", "required": True},
    {"key": "description", "label": "Description", "type": "string"},
    {"key": "model", "label": "Model", "type": "string"},
    {"key": "serial_number", "label": "Serial number", "type": "string", "required": True},
    {"key": "user", "label": "User", "type": "user", "required": False},
    {"key": "delivery_doc", "label": "Delivery document", "type": "attachment"},
    {"key": "asset_owner", "label": "Asset owner", "type": "string"},
    {"key": "return_doc", "label": "Return document", "type": "attachment"},
    {
        "key": "status",
        "label": "Status",
        "type": "select",
        "required": True,
        "options": DEVICE_STATUSES,
    },
]

MOVEMENTS_SCHEMA: list[dict[str, Any]] = [
    {"key": "date", "label": "Date", "type": "date", "required": True},
    {"key": "from_user", "label": "From", "type": "user", "required": False},
    {"key": "to_user", "label": "To", "type": "user"},
    {"key": "serial", "label": "Serial", "type": "string", "required": True},
    {
        "key": "status",
        "label": "Status",
        "type": "select",
        "required": True,
        "options": MOVEMENT_STATUSES,
    },
    {"key": "document", "label": "Document", "type": "attachment"},
]


async def seed_asset_inventory(db_session: AsyncSession) -> dict[str, Any]:
    eq_type = RegistryTypeDB(slug=EQUIPMENTS_TYPE_SLUG, name="Equipments", schema=EQUIPMENTS_SCHEMA)
    mv_type = RegistryTypeDB(slug=MOVEMENTS_TYPE_SLUG, name="Movements", schema=MOVEMENTS_SCHEMA)
    db_session.add_all([eq_type, mv_type])
    await db_session.flush()

    equipments_node = IsoDocNodeDB(
        title="Equipments", slug="equipments", type="registry", registry_type_id=eq_type.id
    )
    movements_node = IsoDocNodeDB(
        title="Movements", slug="movements", type="registry", registry_type_id=mv_type.id
    )
    widget_node = IsoDocNodeDB(
        title="Asset Inventory - Devices",
        slug="asset-inventory-devices",
        type="widget",
        widget_key=ASSET_INVENTORY_WIDGET_KEY,
    )
    db_session.add_all([equipments_node, movements_node, widget_node])
    db_session.add_all(
        [
            UserDB(email="ana.test@example.com", first_name="Ana", last_name="Test", active=True),
            UserDB(email="bea.test@example.com", first_name="Bea", last_name="Test", active=True),
        ]
    )
    await db_session.flush()

    devices = [
        ("AAA111", "Laptop A", "Active", "Ana Test", "2025-01-10"),
        ("BBB222", "Laptop B", "Stored", None, None),
        ("CCC333", "Phone C", "Retired", None, None),
    ]
    rows: dict[str, RegistryRowDB] = {}
    for index, (serial, name, status, holder, entry_date) in enumerate(devices):
        data: dict[str, Any] = {
            "equipment_name": name,
            "serial_number": serial,
            "status": status,
        }
        if holder:
            data["user"] = holder
        if entry_date:
            data["entry_date"] = entry_date
        row = RegistryRowDB(node_id=equipments_node.id, row_index=index, data=data)
        db_session.add(row)
        rows[serial] = row

    movements = [
        {
            "date": "2025-06-01",
            "from_user": "Old Holder",
            "to_user": "Ana Test",
            "serial": "AAA111",
            "status": "Transferred",
        },
        {"date": "2025-01-10", "to_user": "Old Holder", "serial": "AAA111", "status": "Assigned"},
    ]
    for index, data in enumerate(movements):
        db_session.add(RegistryRowDB(node_id=movements_node.id, row_index=index, data=data))
    await db_session.commit()

    return {
        "equipments_node": equipments_node,
        "movements_node": movements_node,
        "widget_node": widget_node,
        "rows": rows,
    }
