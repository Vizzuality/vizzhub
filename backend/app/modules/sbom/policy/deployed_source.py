"""Observations from the current production SBOM documents of a project."""

import re
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models import SbomComponentDB, SbomDocumentDB, SbomDocumentProjectDB
from app.modules.sbom.policy.evaluate import BASE_SYSTEMS, Observation
from app.modules.sbom.services.environments import environment_kind_clause

PACKAGE_TYPES = frozenset({"pypi", "npm", "deb", "apk"})
RUNTIME_COMPONENTS = frozenset({"node", "python"})
_DISTRO = re.compile(r"^([a-z]+)[-_ ](.+)$")


def _purl_type(purl: str | None) -> str | None:
    if not purl or not purl.startswith("pkg:"):
        return None
    return purl[4:].split("/", 1)[0].split("?", 1)[0].lower() or None


def _distro(purl: str | None) -> tuple[str, str] | None:
    if not purl or "?" not in purl:
        return None
    query = urlsplit(purl.split("#", 1)[0]).query
    for key, value in parse_qsl(query):
        if key != "distro":
            continue
        match = _DISTRO.match(value)
        if match and match.group(1).lower() in BASE_SYSTEMS:
            return match.group(1).lower(), match.group(2)
    return None


def _runtime_name(component: SbomComponentDB) -> str | None:
    name = component.name.lower()
    if name not in RUNTIME_COMPONENTS:
        return None
    if component.type in {"binary", "generic"} or _purl_type(component.purl) == "generic":
        return name
    return None


async def deployed_observations(db: AsyncSession, project_id: UUID) -> list[Observation]:
    rows = await db.execute(
        select(SbomDocumentDB.id, SbomDocumentDB.component, SbomComponentDB)
        .join(SbomDocumentProjectDB, SbomDocumentProjectDB.document_id == SbomDocumentDB.id)
        .join(SbomComponentDB, SbomComponentDB.document_id == SbomDocumentDB.id)
        .where(
            SbomDocumentProjectDB.project_id == project_id,
            SbomDocumentProjectDB.is_current.is_(True),
            environment_kind_clause(SbomDocumentDB.environment, "production"),
        )
        .order_by(SbomDocumentDB.component, SbomDocumentDB.id, SbomComponentDB.id)
    )
    observations: list[Observation] = []
    distro_seen: set[object] = set()
    for document_id, location, component in rows.all():
        purl_type = _purl_type(component.purl)
        if purl_type in PACKAGE_TYPES:
            observations.append(
                Observation(
                    "package", purl_type, component.name, component.version, location, "deployed"
                )
            )
        if document_id not in distro_seen and (distro := _distro(component.purl)):
            distro_seen.add(document_id)
            observations.append(
                Observation("runtime", distro[0], distro[0], distro[1], location, "deployed")
            )
        if runtime := _runtime_name(component):
            observations.append(
                Observation("runtime", runtime, runtime, component.version, location, "deployed")
            )
    return observations
