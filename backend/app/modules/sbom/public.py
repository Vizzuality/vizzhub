"""Public interface for the SBOM module.

Other modules should import from here, never from SBOM internals.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyProhibitedLibraryDB,
)
from app.modules.sbom.policy import catalog_service
from app.modules.sbom.policy.read_service import list_findings
from app.modules.sbom.schemas import (
    CandidateApproval,
    CandidateDismissal,
    ComponentOut,
    CoverageRow,
    DocumentSummary,
    Page,
    PlatformServiceOut,
    ProhibitedLibraryCreate,
    ProhibitedLibraryRemoval,
    SearchHit,
    SearchResult,
)
from app.modules.sbom.scope import sbom_project_scope
from app.modules.sbom.services.coverage_service import get_coverage
from app.modules.sbom.services.platform_service import get_project_platform
from app.modules.sbom.services.query_service import (
    get_project_current,
    get_project_history,
    list_components,
    search_packages,
)
from app.modules.sbom.services.spdx import cyclonedx_to_spdx


async def project_sbom_snapshot(
    session: AsyncSession,
    project_id: UUID,
    component: str | None,
    page: int,
    page_size: int,
) -> dict:
    """Current documents (each with one page of components) and manual platform services."""
    documents = []
    for summary in await get_project_current(session, project_id):
        components = await list_components(
            session, summary.id, search=component, page=page, page_size=page_size
        )
        documents.append(
            {**summary.model_dump(mode="json"), "components": components.model_dump(mode="json")}
        )
    platform = await get_project_platform(session, project_id)
    return {
        "project_id": str(project_id),
        "documents": documents,
        "platform_services": [p.model_dump(mode="json") for p in platform],
    }


__all__ = [
    "CandidateApproval",
    "CandidateDismissal",
    "ComponentOut",
    "CoverageRow",
    "DocumentSummary",
    "Page",
    "PlatformServiceOut",
    "ProhibitedLibraryCreate",
    "ProhibitedLibraryRemoval",
    "SbomPolicyCandidateDB",
    "SbomPolicyProhibitedLibraryDB",
    "SearchHit",
    "SearchResult",
    "catalog_service",
    "cyclonedx_to_spdx",
    "get_coverage",
    "get_project_current",
    "get_project_history",
    "get_project_platform",
    "list_components",
    "list_findings",
    "project_sbom_snapshot",
    "sbom_project_scope",
    "search_packages",
]
