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

    if seen:
        stmt = insert(SbomPolicyObservedPackageDB).values(
            [
                {
                    "project_id": project_id,
                    "ecosystem": ecosystem,
                    "name": name,
                    "display_name": display_name,
                    "last_seen_at": now,
                }
                for (ecosystem, name), display_name in seen.items()
            ]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["project_id", "ecosystem", "name"],
                set_={"display_name": stmt.excluded.display_name, "last_seen_at": now},
            )
        )
    stale = delete(SbomPolicyObservedPackageDB).where(
        SbomPolicyObservedPackageDB.project_id == project_id
    )
    if seen:
        stale = stale.where(
            tuple_(SbomPolicyObservedPackageDB.ecosystem, SbomPolicyObservedPackageDB.name).not_in(
                list(seen)
            )
        )
    await db.execute(stale)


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
