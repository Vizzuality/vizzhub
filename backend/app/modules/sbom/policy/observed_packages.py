"""Packages the daily POL09 check has seen per project; input for candidate detection."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models.policy_catalog import SbomPolicyObservedPackageDB
from app.modules.sbom.policy.evaluate import Observation
from app.modules.sbom.scope import sbom_project_scope
from app.modules.sbom.services.cyclonedx import normalize_name

TRACKED_ECOSYSTEMS = frozenset({"npm", "pypi"})
CHUNK_SIZE = 1000


@dataclass(frozen=True)
class ObservedPackage:
    display_name: str
    projects: list[tuple[UUID, str]]


async def record_observed_packages(
    db: AsyncSession, project_id: UUID, observations: list[Observation], now: datetime
) -> None:
    """Upsert what this run saw and drop the project's packages it no longer sees."""
    seen: dict[tuple[str, str], str] = {}
    for obs in observations:
        if obs.kind != "package" or obs.ecosystem_or_component not in TRACKED_ECOSYSTEMS:
            continue
        key = (obs.ecosystem_or_component, normalize_name(obs.name))
        seen[key] = min(obs.name, seen.get(key, obs.name))

    # Chunked: asyncpg caps a statement at 32,767 bind parameters.
    items = list(seen.items())
    for start in range(0, len(items), CHUNK_SIZE):
        stmt = insert(SbomPolicyObservedPackageDB).values(
            [
                {
                    "project_id": project_id,
                    "ecosystem": ecosystem,
                    "name": name,
                    "display_name": display_name,
                    "last_seen_at": now,
                }
                for (ecosystem, name), display_name in items[start : start + CHUNK_SIZE]
            ]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["project_id", "ecosystem", "name"],
                set_={"display_name": stmt.excluded.display_name, "last_seen_at": now},
            )
        )
    existing = await db.execute(
        select(SbomPolicyObservedPackageDB.ecosystem, SbomPolicyObservedPackageDB.name).where(
            SbomPolicyObservedPackageDB.project_id == project_id
        )
    )
    stale = [(eco, name) for eco, name in existing.all() if (eco, name) not in seen]
    for start in range(0, len(stale), CHUNK_SIZE):
        await db.execute(
            delete(SbomPolicyObservedPackageDB).where(
                SbomPolicyObservedPackageDB.project_id == project_id,
                tuple_(SbomPolicyObservedPackageDB.ecosystem, SbomPolicyObservedPackageDB.name).in_(
                    stale[start : start + CHUNK_SIZE]
                ),
            )
        )


async def observed_packages(db: AsyncSession) -> dict[tuple[str, str], ObservedPackage]:
    rows = await db.execute(
        select(
            SbomPolicyObservedPackageDB.ecosystem,
            SbomPolicyObservedPackageDB.name,
            SbomPolicyObservedPackageDB.display_name,
            ProjectDB.id,
            ProjectDB.name,
        )
        .join(ProjectDB, ProjectDB.id == SbomPolicyObservedPackageDB.project_id)
        .where(sbom_project_scope())
        .order_by(ProjectDB.name, ProjectDB.id)
    )
    projects: dict[tuple[str, str], list[tuple[UUID, str]]] = {}
    displays: dict[tuple[str, str], str] = {}
    for ecosystem, name, display_name, project_id, project_name in rows.all():
        key = (ecosystem, name)
        projects.setdefault(key, []).append((project_id, project_name))
        displays[key] = min(display_name, displays.get(key, display_name))
    return {key: ObservedPackage(displays[key], plist) for key, plist in projects.items()}
