"""Propose security libraries that are deprecated or abandoned for the prohibited list."""

import asyncio
from datetime import datetime

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import SbomPolicyCandidateDB
from app.modules.sbom.policy.catalog import CatalogSourceError, load_catalog
from app.modules.sbom.policy.observed_packages import ObservedPackage, observed_packages
from app.modules.sbom.policy.package_signals import (
    PackageMeta,
    fetch_meta,
    read_cached_meta,
    signals,
    write_cached_meta,
)

logger = structlog.get_logger()

MAX_CONCURRENT_LOOKUPS = 8
CACHE_COMMIT_BATCH = 200


def _projects_json(package: ObservedPackage) -> list[dict[str, str]]:
    return [{"project_id": str(pid), "project_name": name} for pid, name in package.projects]


async def _resolve_metas(
    db: AsyncSession,
    client: httpx.AsyncClient,
    packages: dict[tuple[str, str], ObservedPackage],
    now: datetime,
) -> dict[tuple[str, str], PackageMeta]:
    """Cache hits come from the DB, misses are fetched concurrently and cached.

    The cache is keyed by normalized name; lookups use the display name. Cache writes are
    committed every `CACHE_COMMIT_BATCH` packages so a job timeout keeps what was fetched.
    The session is only touched sequentially; concurrency is limited to the HTTP fetches.
    """
    metas: dict[tuple[str, str], PackageMeta] = {}
    misses: list[tuple[str, str]] = []
    for key in packages:
        cached = await read_cached_meta(db, key[0], key[1], now)
        if cached is None:
            misses.append(key)
        else:
            metas[key] = cached

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_LOOKUPS)

    async def fetch(key: tuple[str, str]) -> PackageMeta | None:
        async with semaphore:
            try:
                return await fetch_meta(client, key[0], packages[key].display_name)
            except CatalogSourceError:
                logger.warning("sbom_candidate_lookup_failed", ecosystem=key[0], name=key[1])
                return None

    for start in range(0, len(misses), CACHE_COMMIT_BATCH):
        batch = misses[start : start + CACHE_COMMIT_BATCH]
        fetched = await asyncio.gather(*(fetch(key) for key in batch))
        for key, meta in zip(batch, fetched, strict=True):
            if meta is None:
                continue
            await write_cached_meta(db, key[0], key[1], meta, now)
            metas[key] = meta
        await db.commit()
    return metas


async def detect_candidates(
    db: AsyncSession, client: httpx.AsyncClient, now: datetime
) -> list[SbomPolicyCandidateDB]:
    """Return the candidates that became pending in this run.

    Commits only the package-metadata cache (in batches, see `_resolve_metas`); candidate
    rows are flushed and left for the caller to commit.
    """
    catalog = await load_catalog(db)
    packages = {
        key: package
        for key, package in (await observed_packages(db)).items()
        if key not in catalog.prohibited
    }
    metas = await _resolve_metas(db, client, packages, now)
    existing = {
        (row.ecosystem, row.name): row
        for row in (await db.execute(select(SbomPolicyCandidateDB))).scalars().all()
    }
    proposed: list[SbomPolicyCandidateDB] = []
    for (ecosystem, name), package in packages.items():
        meta = metas.get((ecosystem, name))
        if meta is None:
            continue
        found = signals(meta, now, ecosystem=ecosystem, name=package.display_name)
        if not found or not meta.evidence:
            continue

        row = existing.get((ecosystem, name))
        if row is None:
            row = SbomPolicyCandidateDB(
                ecosystem=ecosystem,
                name=name,
                display_name=package.display_name,
                signals=found,
                evidence=list(meta.evidence),
                projects=_projects_json(package),
                status="pending",
                first_seen_at=now,
                last_seen_at=now,
            )
            db.add(row)
        elif row.status == "pending":
            row.signals = found
            row.evidence = list(meta.evidence)
            row.projects = _projects_json(package)
            row.last_seen_at = now
            continue
        elif row.status == "dismissed":
            known = {s.get("kind") for s in row.signals}
            if all(s["kind"] in known for s in found):
                continue
            row.status = "pending"
            row.decided_by_id = None
            row.decided_at = None
            row.note = None
            row.signals = found
            row.evidence = list(meta.evidence)
            row.projects = _projects_json(package)
            row.last_seen_at = now
        else:
            continue
        proposed.append(row)
        logger.info("sbom_candidate_proposed", ecosystem=ecosystem, name=name)

    await db.flush()
    return proposed
