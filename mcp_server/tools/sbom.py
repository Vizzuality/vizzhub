"""SBOM MCP tools — registered on the FastMCP server."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.core.permissions import Action
from mcp_server.auth.permissions import mcp_requires
from mcp_server.data import sbom as sbom_data
from mcp_server.data.base import get_read_session
from mcp_server.tools._annotations import READ_ONLY
from mcp_server.tools._shared import to_json


def _empty_project(project_id: str) -> str:
    return to_json(
        {"project_id": project_id, "url": None, "documents": [], "platform_services": []}
    )


@mcp_requires(Action.SBOM_VIEW)
async def sbom_search(
    package: str, include_history: bool = False, include_staging: bool = False
) -> str:
    """Find which projects ship a software package, optionally in a version range.

    Answers "which projects run package X?" and "who is affected by a vulnerable
    version?". Returns JSON `{items, total, truncated}`. Each item has project_id,
    project_name, component, environment, environment_kind (production or staging),
    package, version, type, purl, commit_sha, image, digest, received_at, is_current,
    `fidelity` (exact: uploaded by the deploy itself; rebuilt or approximated: rebuilt
    by the central collector, so versions may differ slightly from what is deployed),
    `source` ("image" or "platform") and the project SBOM page `url`. Platform items are
    manually declared services (databases, queues) with component "platform"; if
    `version_known` is false their version is unknown and they match any version
    constraint, so verify them by hand. If `truncated` is true the list is INCOMPLETE:
    `total` is the real match count, so narrow the query. A bad query returns `{error}`
    with the reason; fix the query and retry.

    The default search covers the current SBOMs of LIVE projects, production
    environments only. Finished projects (their delivery SBOM) appear only with
    include_history=true, which also searches superseded SBOMs, or through
    sbom_get_project for a known project.

    Args:
        package: Package name with an optional version constraint, same syntax
            as the UI: `openssl`, `openssl < 3.0.15`, `lodash >= 4.17.0`,
            `lodash@4.17.21` (exact version), a purl such as
            `pkg:npm/lodash@4.17.21` (qualifiers ignored), or a prefix `log4j*`
            (at least 2 characters before the `*`). Names are case-insensitive.
        include_history: Include superseded SBOMs (is_current=false).
        include_staging: Also include staging environments (default false).
    """
    async with get_read_session() as session:
        result = await sbom_data.search(
            session, package, include_history, include_staging
        )
    return to_json(result)


@mcp_requires(Action.SBOM_VIEW)
async def sbom_get_project(
    project_id: str,
    component: str | None = None,
    page: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=200)] = 100,
) -> str:
    """Get a project's current SBOMs with their package lists.

    Returns JSON `{project_id, url, documents, platform_services}`. Each document is
    one deployed component (e.g. api, frontend) with environment, environment_kind,
    image, digest, commit_sha, ref, generator, received_at, component_count,
    counts_by_type, licenses, is_current, `fidelity` (exact, rebuilt or approximated)
    and `components` = `{items, total, page,
    page_size}` (items: name, version, type, purl, licenses). "Current" means the
    live SBOM per component and environment; production documents come first, then
    staging. `platform_services` lists manually declared services (id, name, version,
    provider, notes) that no SBOM covers. An unknown or invalid project_id returns
    empty lists. If `components.total` exceeds page_size, request further pages; the
    list is otherwise incomplete.

    Args:
        project_id: Project UUID (from tracker_get_projects).
        component: Case-insensitive substring filter on package name.
        page: Components page, 1-based, applied to every document.
        page_size: Components per page (default 100, max 200).
    """
    try:
        pid = UUID(project_id)
    except ValueError:
        return _empty_project(project_id)
    async with get_read_session() as session:
        result = await sbom_data.get_project(session, pid, component, page, page_size)
    return to_json(result)


@mcp_requires(Action.SBOM_VIEW)
async def sbom_get_history(
    project_id: str,
    limit: Annotated[int, Field(ge=1, le=200)] = 20,
) -> str:
    """Get a project's SBOM history, newest first, without package lists.

    Returns JSON `{project_id, url, documents}` of document summaries (same
    fields as sbom_get_project minus `components`); is_current marks the live
    production SBOM. Use it to see when packages changed, then sbom_search
    with include_history=true to locate a version. An unknown or invalid
    project_id returns an empty `documents` list.

    Args:
        project_id: Project UUID (from tracker_get_projects).
        limit: Max documents (default 20, max 200).
    """
    try:
        pid = UUID(project_id)
    except ValueError:
        return _empty_project(project_id)
    async with get_read_session() as session:
        result = await sbom_data.get_history(session, pid, limit)
    return to_json(result)


def register_sbom_tools(server: FastMCP) -> None:
    """Register all SBOM tools on the given MCP server instance."""
    server.tool(annotations=READ_ONLY)(sbom_search)
    server.tool(annotations=READ_ONLY)(sbom_get_project)
    server.tool(annotations=READ_ONLY)(sbom_get_history)
