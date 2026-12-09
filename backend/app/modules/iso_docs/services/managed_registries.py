"""Registries written only by their dedicated widget, never by the generic REST/MCP paths."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import CTE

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


def descendant_ids_cte(node_id: UUID) -> CTE:
    """Recursive CTE over the ids of every descendant of ``node_id`` (not the node itself)."""
    base = select(IsoDocNodeDB.id).where(IsoDocNodeDB.parent_id == node_id)
    cte = base.cte(name="descendants", recursive=True)
    recursive = select(IsoDocNodeDB.id).where(IsoDocNodeDB.parent_id == cte.c.id)
    return cte.union_all(recursive)


def _managed_nodes_filter() -> Select[tuple[UUID]]:
    return (
        select(IsoDocNodeDB.id)
        .outerjoin(RegistryTypeDB, RegistryTypeDB.id == IsoDocNodeDB.registry_type_id)
        .where(
            or_(
                IsoDocNodeDB.widget_key == ASSET_INVENTORY_WIDGET_KEY,
                RegistryTypeDB.slug.in_(MANAGED_REGISTRY_TYPE_SLUGS),
            )
        )
    )


async def ensure_no_managed_descendant(db: AsyncSession, node_id: UUID) -> None:
    """Deleting an ancestor cascades to its subtree, so a managed descendant blocks it."""
    descendants = descendant_ids_cte(node_id)
    found = await db.scalar(
        select(exists(_managed_nodes_filter().where(IsoDocNodeDB.id.in_(select(descendants.c.id)))))
    )
    if found:
        raise HTTPException(status_code=409, detail=MANAGED_DETAIL)


async def ensure_not_duplicate_managed(
    db: AsyncSession, registry_type_id: UUID | None, widget_key: str | None
) -> None:
    """Each managed registry type and the widget key back exactly one node."""
    if widget_key == ASSET_INVENTORY_WIDGET_KEY:
        taken = await db.scalar(
            select(exists().where(IsoDocNodeDB.widget_key == ASSET_INVENTORY_WIDGET_KEY))
        )
        if taken:
            raise HTTPException(status_code=409, detail=MANAGED_DETAIL)
    if registry_type_id is None:
        return
    slug = await db.scalar(select(RegistryTypeDB.slug).where(RegistryTypeDB.id == registry_type_id))
    if not is_managed_type_slug(slug):
        return
    taken = await db.scalar(
        select(exists().where(IsoDocNodeDB.registry_type_id == registry_type_id))
    )
    if taken:
        raise HTTPException(status_code=409, detail=MANAGED_DETAIL)
