"""Registries written only by their dedicated widget, never by the generic REST/MCP paths."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.registry_type import RegistryTypeDB

EQUIPMENTS_TYPE_SLUG = "asset-inventory-equipments"
MOVEMENTS_TYPE_SLUG = "asset-inventory-movements"
MANAGED_REGISTRY_TYPE_SLUGS: frozenset[str] = frozenset({EQUIPMENTS_TYPE_SLUG, MOVEMENTS_TYPE_SLUG})
ASSET_INVENTORY_WIDGET_KEY = "asset_inventory"
MANAGED_DETAIL = "This registry is managed from the Asset Inventory - Devices page"


def is_managed_type_slug(slug: str | None) -> bool:
    return slug in MANAGED_REGISTRY_TYPE_SLUGS


async def is_managed_node(db: AsyncSession, node: IsoDocNodeDB) -> bool:
    if node.widget_key == ASSET_INVENTORY_WIDGET_KEY:
        return True
    if node.registry_type_id is None:
        return False
    slug = await db.scalar(
        select(RegistryTypeDB.slug).where(RegistryTypeDB.id == node.registry_type_id)
    )
    return is_managed_type_slug(slug)


async def ensure_node_not_managed(db: AsyncSession, node: IsoDocNodeDB) -> None:
    if await is_managed_node(db, node):
        raise HTTPException(status_code=409, detail=MANAGED_DETAIL)


def ensure_type_not_managed(rt: RegistryTypeDB | None) -> None:
    if rt is not None and is_managed_type_slug(rt.slug):
        raise HTTPException(status_code=409, detail=MANAGED_DETAIL)
