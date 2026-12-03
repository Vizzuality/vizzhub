"""Public interface for the SBOM module.

Other modules should import from here, never from SBOM internals.
"""

from app.modules.sbom.schemas import (
    ComponentOut,
    CoverageRow,
    DocumentSummary,
    Page,
    PlatformServiceOut,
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

__all__ = [
    "ComponentOut",
    "CoverageRow",
    "DocumentSummary",
    "Page",
    "PlatformServiceOut",
    "SearchHit",
    "SearchResult",
    "cyclonedx_to_spdx",
    "get_coverage",
    "get_project_current",
    "get_project_history",
    "get_project_platform",
    "list_components",
    "sbom_project_scope",
    "search_packages",
]
