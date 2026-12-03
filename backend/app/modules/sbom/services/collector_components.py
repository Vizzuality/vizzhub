"""Which components a collector-mode deploy should carry an SBOM for."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models import SbomCollectorComponentDB, SbomDeployEventDB
from app.modules.sbom.services.repositories import find_projects_for_repo


async def configured_components(
    db: AsyncSession, event: SbomDeployEventDB
) -> dict[str, SbomCollectorComponentDB]:
    projects = await find_projects_for_repo(db, event.repository_id, event.repository_full_name)
    if not projects:
        return {}
    rows = await db.execute(
        select(SbomCollectorComponentDB)
        .where(SbomCollectorComponentDB.project_id.in_([p.id for p in projects]))
        .order_by(SbomCollectorComponentDB.name, SbomCollectorComponentDB.created_at)
    )
    configured: dict[str, SbomCollectorComponentDB] = {}
    for row in rows.scalars():
        configured.setdefault(row.name, row)
    return configured


def wanted_components(
    event: SbomDeployEventDB, configured: dict[str, SbomCollectorComponentDB]
) -> list[str]:
    """Components a collector-mode deploy should carry an SBOM for."""
    return list(event.expected_components or sorted(configured))
