"""The stored POL09 catalog (prohibited libraries, support windows) as an in-memory snapshot."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)


class CatalogSourceError(Exception):
    """An external catalog source could not be read."""


@dataclass(frozen=True)
class Catalog:
    # (ecosystem, normalized name) -> display name
    prohibited: dict[tuple[str, str], str] = field(default_factory=dict)
    # component -> release line -> end of support (None while the line is still supported)
    windows: dict[str, dict[str, date | None]] = field(default_factory=dict)


def catalog_from_rows(prohibited: list[dict[str, Any]], windows: list[dict[str, Any]]) -> Catalog:
    libraries = {(row["ecosystem"], row["name"]): row["display_name"] for row in prohibited}
    lines: dict[str, dict[str, date | None]] = {}
    for row in windows:
        lines.setdefault(row["component"], {})[row["line"]] = row["end_of_support"]
    return Catalog(prohibited=libraries, windows=lines)


async def load_catalog(db: AsyncSession) -> Catalog:
    libraries = (
        await db.execute(
            select(
                SbomPolicyProhibitedLibraryDB.ecosystem,
                SbomPolicyProhibitedLibraryDB.name,
                SbomPolicyProhibitedLibraryDB.display_name,
            ).where(SbomPolicyProhibitedLibraryDB.removed_at.is_(None))
        )
    ).all()
    windows = (
        await db.execute(
            select(
                SbomPolicySupportWindowDB.component,
                SbomPolicySupportWindowDB.line,
                SbomPolicySupportWindowDB.end_of_support,
            )
        )
    ).all()
    return catalog_from_rows(
        [{"ecosystem": e, "name": n, "display_name": d} for e, n, d in libraries],
        [{"component": c, "line": ln, "end_of_support": eos} for c, ln, eos in windows],
    )
