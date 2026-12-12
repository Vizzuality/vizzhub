"""SBOM MCP tools — registered on the FastMCP server."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.core.permissions import Action
from mcp_server.auth.permissions import mcp_requires
from mcp_server.data import sbom as sbom_data
from mcp_server.data.base import get_read_session
from mcp_server.tools._annotations import READ_ONLY, WRITE
from mcp_server.tools._shared import enqueue_command, to_json

APPROVAL_CRITERION = (
    "Approve a candidate only if ALL four hold: (1) the library is unacceptable in ANY "
    "project and ANY use (the list is global and the SBOM cannot see how a library is "
    "used); (2) there is a real risk: deprecated for security, broken algorithms, "
    "unpatched vulnerabilities, or abandoned AND critical (a small finished library is "
    "not a risk); (3) a clear replacement exists; (4) projects can act on it (it is not "
    "only a transitive dependency of a healthy package). Otherwise dismiss it with a "
    "short note."
)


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


@mcp_requires(Action.SBOM_VIEW)
async def sbom_list_candidates(
    status: Literal["pending", "approved", "dismissed", "all"] = "pending",
) -> str:
    """List prohibited-library candidates proposed by the daily scan (policy POL09).

    The scan flags packages used by live projects that look like a security risk
    (security-related and deprecated or unmaintained). A candidate becomes a prohibited
    library only when an admin approves it. Returns JSON `{items, total, url}`; each
    item has id, ecosystem (npm or pypi), name, signals (kind, detail, url), evidence,
    projects that use it, status, first_seen_at, decided_at and note.

    Approval criterion: <criterion>

    Args:
        status: pending (default), approved, dismissed or all.
    """
    async with get_read_session() as session:
        result = await sbom_data.list_candidates(session, status)
    return to_json(result)


@mcp_requires(Action.SBOM_VIEW)
async def sbom_get_rules(
    query: Annotated[str | None, Field(max_length=100)] = None,
    ecosystem: Literal["npm", "pypi"] | None = None,
    include_older: bool = False,
) -> str:
    """Get the SBOM policy rules: prohibited libraries and runtime support windows.

    Returns JSON `{prohibited, windows, older_lines_hidden, window_components, url}`.
    `prohibited` items: id, ecosystem, name, replacement, reason, origin (seed, manual
    or candidate), added_at. `windows` items: component (node, python, debian, ubuntu,
    alpine), line, end_of_support (null = still supported), source and `in_use` (a live
    project still runs that line). By default `windows` holds only current lines: still
    supported, ended within the last year, or in use; `older_lines_hidden` counts the
    rest (include_older=true returns them). `window_components` gives the last refresh
    per component and whether it is stale.

    Args:
        query: Case-insensitive substring filter on the library name.
        ecosystem: Only libraries of this ecosystem.
        include_older: Also return support lines that ended over a year ago and are unused.
    """
    async with get_read_session() as session:
        result = await sbom_data.get_rules(session, query, ecosystem, include_older)
    return to_json(result)


@mcp_requires(Action.SBOM_VIEW)
async def sbom_list_findings(
    status: Literal["upcoming", "open", "overdue", "excepted", "resolved"] | None = None,
    rule: Literal["prohibited_library", "unsupported_runtime", "unsupported_base_system"]
    | None = None,
    project_id: str | None = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 200,
) -> str:
    """List SBOM policy findings: live projects that break a rule, with their deadlines.

    Returns JSON `{items, total, truncated, url}`. Each item has id, project_id,
    project_name, rule, subject (library or component), detected_version, locations,
    source (deployed: the production SBOM; repository: the GitHub repository), status,
    first_detected_at, deadline_at, days_left (negative once overdue), exception_id and
    the project SBOM `url`. Without `status`, every unresolved finding is returned;
    resolved ones only with status=resolved. If `truncated` is true, narrow the query.

    Args:
        status: upcoming, open, overdue, excepted or resolved.
        rule: prohibited_library, unsupported_runtime or unsupported_base_system.
        project_id: Project UUID (from tracker_get_projects).
        limit: Max findings returned (default 200, max 500).
    """
    pid = None
    if project_id:
        try:
            pid = UUID(project_id)
        except ValueError:
            return to_json({"error": f"Invalid project_id: {project_id}"})
    async with get_read_session() as session:
        result = await sbom_data.get_findings(session, status, rule, pid, limit)
    return to_json(result)


@mcp_requires(Action.SBOM_VIEW)
async def sbom_get_rules_history(
    kind: Literal["libraries", "candidates", "windows"] | None = None,
    origin: Literal["people", "refresh"] | None = None,
    query: Annotated[str | None, Field(max_length=100)] = None,
    page: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=200)] = 50,
) -> str:
    """Get the change log of the SBOM policy rules, newest first.

    Returns JSON `{items, total, page, page_size, url}`. Each item has at, origin
    (people: a change someone made; refresh: the automatic daily refresh), action
    (library_added, library_removed, candidate_dismissed, window_added, window_changed,
    window_manual), subject and detail. Request further pages while
    page * page_size < total.

    Args:
        kind: libraries, candidates or windows (support windows).
        origin: people or refresh.
        query: Case-insensitive substring filter on the subject (e.g. a library name).
        page: 1-based page.
        page_size: Changes per page (default 50, max 200).
    """
    async with get_read_session() as session:
        result = await sbom_data.get_catalog_history(
            session, page, page_size, kind, origin, query
        )
    return to_json(result)


@mcp_requires(Action.ALL)
async def sbom_approve_candidate(
    candidate_id: str, replacement: str, note: str | None = None
) -> str:
    """Approve a pending candidate: it becomes a prohibited library for every project.

    This does NOT execute immediately. The command is queued for human approval. Use
    approve_command() with the returned command_id once the user confirms.

    <criterion> Check the candidate against this criterion and tell the user how it
    meets each point before queueing.

    Args:
        candidate_id: Candidate UUID (from sbom_list_candidates).
        replacement: What projects should use instead (shown to every project).
        note: Why it is prohibited; defaults to the scan signals.

    Returns JSON with status, command_id, summary, and approval instructions.
    """
    payload: dict = {"replacement": replacement}
    if note is not None:
        payload["note"] = note
    return await enqueue_command("sbom", "approve_candidate", target=candidate_id, payload=payload)


@mcp_requires(Action.ALL)
async def sbom_dismiss_candidate(candidate_id: str, note: str) -> str:
    """Dismiss a pending candidate: it is not prohibited and the scan stops proposing it.

    This does NOT execute immediately. The command is queued for human approval. Use
    approve_command() with the returned command_id once the user confirms.

    Args:
        candidate_id: Candidate UUID (from sbom_list_candidates).
        note: Short reason, e.g. which approval criterion it fails.

    Returns JSON with status, command_id, summary, and approval instructions.
    """
    return await enqueue_command(
        "sbom", "dismiss_candidate", target=candidate_id, payload={"note": note}
    )


@mcp_requires(Action.ALL)
async def sbom_add_prohibited(
    ecosystem: Literal["npm", "pypi"], name: str, replacement: str, reason: str
) -> str:
    """Add a library to the prohibited list by hand, for every project.

    This does NOT execute immediately. The command is queued for human approval. Use
    approve_command() with the returned command_id once the user confirms. The same
    approval criterion as for candidates applies (see sbom_approve_candidate).

    Args:
        ecosystem: npm or pypi.
        name: Package name as published.
        replacement: What projects should use instead.
        reason: Why it is prohibited.

    Returns JSON with status, command_id, summary, and approval instructions.
    """
    return await enqueue_command(
        "sbom",
        "add_prohibited",
        target=None,
        payload={"ecosystem": ecosystem, "name": name, "replacement": replacement, "reason": reason},
    )


@mcp_requires(Action.ALL)
async def sbom_remove_prohibited(library_id: str, reason: str) -> str:
    """Remove a library from the prohibited list; its open findings resolve on the next check.

    This does NOT execute immediately. The command is queued for human approval. Use
    approve_command() with the returned command_id once the user confirms.

    Args:
        library_id: Prohibited library UUID (from sbom_get_rules).
        reason: Why it is no longer prohibited.

    Returns JSON with status, command_id, summary, and approval instructions.
    """
    return await enqueue_command(
        "sbom", "remove_prohibited", target=library_id, payload={"reason": reason}
    )


# One wording of the criterion for every tool that applies it.
for _tool in (sbom_list_candidates, sbom_approve_candidate):
    _tool.__doc__ = (_tool.__doc__ or "").replace("<criterion>", APPROVAL_CRITERION)


def register_sbom_tools(server: FastMCP) -> None:
    """Register all SBOM tools on the given MCP server instance."""
    server.tool(annotations=READ_ONLY)(sbom_search)
    server.tool(annotations=READ_ONLY)(sbom_get_project)
    server.tool(annotations=READ_ONLY)(sbom_get_history)
    server.tool(annotations=READ_ONLY)(sbom_list_candidates)
    server.tool(annotations=READ_ONLY)(sbom_get_rules)
    server.tool(annotations=READ_ONLY)(sbom_list_findings)
    server.tool(annotations=READ_ONLY)(sbom_get_rules_history)
    server.tool(annotations=WRITE)(sbom_approve_candidate)
    server.tool(annotations=WRITE)(sbom_dismiss_candidate)
    server.tool(annotations=WRITE)(sbom_add_prohibited)
    server.tool(annotations=WRITE)(sbom_remove_prohibited)
