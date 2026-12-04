"""Per-repository mapping of GitHub deployment environment names to SBOM environment kinds."""

import re
from typing import Any

import structlog
from sqlalchemy import case, func, literal_column
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.environment_name import SbomEnvironmentNameDB
from app.modules.sbom.services.environments import (
    EnvironmentKind,
    classify_environment,
    normalize_environment,
)

logger = structlog.get_logger()

GITHUB_ACTIONS_LOGIN = "github-actions[bot]"
FLIGHTCONTROL_SERVICE_TYPES = frozenset({"web", "web-private", "worker", "scheduler"})
FLIGHTCONTROL_UNCHANGED = "NO_CHANGE"
_COMPONENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def effective_environment(raw_name: str, creator: str) -> str:
    """Name the default rule classifies.

    Only GitHub Actions deploys can upload an SBOM, and their environment matches the OIDC
    claim case-insensitively; other integrations (Vercel "Production", Railway) stay exact.
    """
    if creator.lower() == GITHUB_ACTIONS_LOGIN:
        return normalize_environment(raw_name)
    return raw_name


def resolve_target(
    row: SbomEnvironmentNameDB, raw_name: str, creator: str
) -> EnvironmentKind | None:
    """Explicit mapping wins (`ignored` -> None); unmapped names fall back to the default rule."""
    if row.target == "ignored":
        return None
    if row.target in ("production", "staging"):
        return row.target  # type: ignore[return-value]
    return classify_environment(effective_environment(raw_name, creator))


async def record_environment_name(
    db: AsyncSession, repository_id: int, full_name: str, name: str, deployment_id: int
) -> SbomEnvironmentNameDB:
    """Upsert the (repository, name) row; one deployment counts once however many statuses it sends."""
    inserted = pg_insert(SbomEnvironmentNameDB).values(
        repository_id=repository_id,
        repository_full_name=full_name,
        name=name,
        deploy_count=1,
        last_deployment_id=deployment_id,
    )
    table = SbomEnvironmentNameDB.__table__
    stmt = inserted.on_conflict_do_update(
        constraint="uq_sbom_environment_names_repo_name",
        set_={
            "repository_full_name": full_name,
            "last_seen_at": func.now(),
            "deploy_count": case(
                (
                    table.c.last_deployment_id.is_distinct_from(deployment_id),
                    table.c.deploy_count + 1,
                ),
                else_=table.c.deploy_count,
            ),
            "last_deployment_id": deployment_id,
        },
    ).returning(SbomEnvironmentNameDB, literal_column("(xmax = 0)").label("created"))
    result = (await db.execute(stmt.execution_options(populate_existing=True))).one()
    row: SbomEnvironmentNameDB = result[0]
    if result.created:
        logger.info(
            "sbom_environment_seen",
            repository=full_name,
            repository_id=repository_id,
            name=name,
        )
    return row


def flightcontrol_services(payload: dict[str, Any]) -> list[str] | None:
    """Services a Flightcontrol deploy redeployed; None when the payload has another shape.

    Named by `serviceName`: `serviceGivenId` carries a random mixed-case suffix
    (`api-6jwYRx`) that is no valid component name. Names that still aren't valid are skipped.
    """
    deployment = payload.get("deployment")
    outer = deployment.get("payload") if isinstance(deployment, dict) else None
    inner = outer.get("deployment") if isinstance(outer, dict) else None
    deployments = inner.get("serviceDeployments") if isinstance(inner, dict) else None
    if not isinstance(deployments, list):
        return None
    names: list[str] = []
    for item in deployments:
        if (
            not isinstance(item, dict)
            or item.get("type") not in FLIGHTCONTROL_SERVICE_TYPES
            or item.get("status") == FLIGHTCONTROL_UNCHANGED
        ):
            continue
        name = item.get("serviceName") or item.get("serviceGivenId")
        if isinstance(name, str) and _COMPONENT_NAME.fullmatch(name) and name not in names:
            names.append(name)
    return names
