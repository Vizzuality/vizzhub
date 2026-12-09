"""Refresh the stored support windows from endoflife.date."""

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime

import httpx
import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCatalogChangeDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog import CatalogSourceError
from app.modules.sbom.policy.endoflife import ENDOFLIFE_PRODUCTS, fetch_cycles

logger = structlog.get_logger()

SOURCE = "endoflife.date"
MAX_CONCURRENT_REQUESTS = 8


@dataclass
class WindowRefreshResult:
    added: int = 0
    changed: int = 0
    failed_components: list[str] = field(default_factory=list)


def _label(value: date | None) -> str:
    return value.isoformat() if value else "still supported"


async def _fetch_component(
    client: httpx.AsyncClient, semaphore: asyncio.Semaphore, product: str
) -> list[tuple[str, date | None]]:
    async with semaphore:
        cycles = await fetch_cycles(client, product)
    if not cycles:
        raise CatalogSourceError(f"endoflife.date yielded no usable cycles for {product}")
    return cycles


async def refresh_support_windows(
    db: AsyncSession, client: httpx.AsyncClient, now: datetime
) -> WindowRefreshResult:
    result = WindowRefreshResult()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    components = list(ENDOFLIFE_PRODUCTS)
    fetched = await asyncio.gather(
        *(_fetch_component(client, semaphore, ENDOFLIFE_PRODUCTS[c]) for c in components),
        return_exceptions=True,
    )

    for component, outcome in zip(components, fetched, strict=True):
        if isinstance(outcome, CatalogSourceError):
            cause = outcome.__cause__ or outcome
            logger.warning(
                "sbom_catalog_refresh_failed",
                component=component,
                error_type=type(cause).__name__,
            )
            result.failed_components.append(component)
            continue
        if isinstance(outcome, BaseException):
            raise outcome

        existing = {
            row.line: row
            for row in (
                await db.execute(
                    select(SbomPolicySupportWindowDB).where(
                        SbomPolicySupportWindowDB.component == component
                    )
                )
            ).scalars()
        }
        for line, eol in outcome:
            row = existing.get(line)
            subject = f"{component} {line}"
            if row is None:
                db.add(
                    SbomPolicySupportWindowDB(
                        component=component,
                        line=line,
                        end_of_support=eol,
                        source=SOURCE,
                        refreshed_at=now,
                    )
                )
                db.add(
                    SbomPolicyCatalogChangeDB(
                        at=now,
                        actor_id=None,
                        action="window_added",
                        subject=subject,
                        detail=_label(eol),
                    )
                )
                result.added += 1
            elif row.source != "manual":
                if row.end_of_support != eol:
                    db.add(
                        SbomPolicyCatalogChangeDB(
                            at=now,
                            actor_id=None,
                            action="window_changed",
                            subject=subject,
                            detail=f"{_label(row.end_of_support)} → {_label(eol)}",
                        )
                    )
                    result.changed += 1
                row.end_of_support = eol
                row.source = SOURCE
                row.refreshed_at = now

    await db.flush()
    logger.info(
        "sbom_catalog_windows_refreshed",
        added=result.added,
        changed=result.changed,
        failed=result.failed_components,
    )
    return result


async def windows_refreshed_by_component(db: AsyncSession) -> dict[str, datetime | None]:
    """Latest endoflife.date refresh per component; None for components never refreshed."""
    rows = await db.execute(
        select(
            SbomPolicySupportWindowDB.component, func.max(SbomPolicySupportWindowDB.refreshed_at)
        )
        .where(SbomPolicySupportWindowDB.source == SOURCE)
        .group_by(SbomPolicySupportWindowDB.component)
    )
    refreshed: dict[str, datetime | None] = dict.fromkeys(ENDOFLIFE_PRODUCTS)
    for component, at in rows.all():
        if component in refreshed:
            refreshed[component] = at
    return refreshed
