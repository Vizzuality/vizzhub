"""Propose security libraries that are deprecated or abandoned for the prohibited list."""

from datetime import datetime

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import SbomPolicyCandidateDB
from app.modules.sbom.policy.catalog import CatalogSourceError, load_catalog
from app.modules.sbom.policy.observed_packages import ObservedPackage, observed_packages
from app.modules.sbom.policy.package_signals import cached_meta, signals

logger = structlog.get_logger()


def _projects_json(package: ObservedPackage) -> list[dict[str, str]]:
    return [{"project_id": str(pid), "project_name": name} for pid, name in package.projects]


async def detect_candidates(
    db: AsyncSession, client: httpx.AsyncClient, now: datetime
) -> list[SbomPolicyCandidateDB]:
    """Return the candidates that became pending in this run; flushes, never commits."""
    catalog = await load_catalog(db)
    existing = {
        (row.ecosystem, row.name): row
        for row in (await db.execute(select(SbomPolicyCandidateDB))).scalars().all()
    }
    proposed: list[SbomPolicyCandidateDB] = []

    # Sequential on purpose: cached_meta writes its cache through this session, which is
    # not safe for concurrent use.
    for (ecosystem, name), package in (await observed_packages(db)).items():
        if (ecosystem, name) in catalog.prohibited:
            continue
        try:
            meta = await cached_meta(db, client, ecosystem, package.display_name, now)
        except CatalogSourceError:
            logger.warning("sbom_candidate_lookup_failed", ecosystem=ecosystem, name=name)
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
