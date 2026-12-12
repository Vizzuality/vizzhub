"""SBOM data access — package search, current project SBOMs and history."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.public import (
    DocumentSummary,
    catalog_service,
    get_project_history,
    list_findings,
    project_sbom_snapshot,
    search_packages,
)

BASE_URL = "https://hub.vizzuality.com"
COMPLIANCE_URL = f"{BASE_URL}/sbom/compliance"


def project_url(project_id: UUID) -> str:
    return f"{BASE_URL}/projects/{project_id}/sbom"


def _document(summary: DocumentSummary) -> dict:
    return summary.model_dump(mode="json")


async def search(
    session: AsyncSession, package: str, include_history: bool, include_staging: bool = False
) -> dict:
    """Search hits (with project URL) plus total/truncated; `error` on a bad query."""
    try:
        result = await search_packages(
            session, package, include_history=include_history, include_staging=include_staging
        )
    except ValueError as exc:
        return {"error": str(exc)}
    items = [
        {**hit.model_dump(mode="json"), "url": project_url(hit.project_id)}
        for hit in result.items
    ]
    return {"items": items, "total": result.total, "truncated": result.truncated}


async def get_project(
    session: AsyncSession,
    project_id: UUID,
    component: str | None,
    page: int,
    page_size: int,
) -> dict:
    """Current documents (each with one page of components) and manual platform services."""
    snapshot = await project_sbom_snapshot(session, project_id, component, page, page_size)
    return {
        "project_id": snapshot["project_id"],
        "url": project_url(project_id),
        "documents": snapshot["documents"],
        "platform_services": snapshot["platform_services"],
    }


async def get_history(session: AsyncSession, project_id: UUID, limit: int) -> dict:
    """Document summaries for a project, newest first, without component lists."""
    documents = await get_project_history(session, project_id, limit=limit)
    return {
        "project_id": str(project_id),
        "url": project_url(project_id),
        "documents": [_document(d) for d in documents],
    }


# Policy reads never carry people's names: the sbom_ prefix is open to service identities,
# and who approved or removed a rule is not needed to apply it. `origin` says whether a
# person or the automatic refresh made a change.


async def list_candidates(session: AsyncSession, status: str) -> dict:
    candidates = await catalog_service.list_candidates(session, status)
    items = [
        candidate.model_dump(mode="json", exclude={"decided_by_name"})
        for candidate in candidates
    ]
    return {"items": items, "total": len(items), "url": f"{COMPLIANCE_URL}/candidates"}


async def get_rules(
    session: AsyncSession, query: str | None, ecosystem: str | None, include_older: bool
) -> dict:
    now = datetime.now(UTC)
    catalog = await catalog_service.get_catalog(session, now)
    needle = (query or "").strip().lower()
    libraries = [
        library.model_dump(mode="json", exclude={"added_by_name"})
        for library in catalog.prohibited
        if (ecosystem is None or library.ecosystem == ecosystem)
        and (not needle or needle in library.name.lower())
    ]
    today = now.date()
    windows = [
        window.model_dump(mode="json")
        for window in catalog.windows
        if include_older or catalog_service.is_current_line(window, today)
    ]
    return {
        "prohibited": libraries,
        "windows": windows,
        "older_lines_hidden": len(catalog.windows) - len(windows),
        "window_components": [c.model_dump(mode="json") for c in catalog.window_components],
        "url": f"{COMPLIANCE_URL}/rules",
    }


async def get_findings(
    session: AsyncSession,
    status: str | None,
    rule: str | None,
    project_id: UUID | None,
    limit: int,
) -> dict:
    findings = await list_findings(
        session, datetime.now(UTC), status=status, rule=rule, project_id=project_id
    )
    items = [
        {**finding.model_dump(mode="json"), "url": project_url(finding.project_id)}
        for finding in findings[:limit]
    ]
    return {
        "items": items,
        "total": len(findings),
        "truncated": len(findings) > limit,
        "url": COMPLIANCE_URL,
    }


async def get_catalog_history(
    session: AsyncSession,
    page: int,
    page_size: int,
    kind: str | None,
    origin: str | None,
    query: str | None,
) -> dict:
    result = await catalog_service.list_history(
        session, page_size, (page - 1) * page_size, kind=kind, origin=origin, q=query
    )
    items = [change.model_dump(mode="json", exclude={"actor_name"}) for change in result.items]
    return {
        "items": items,
        "total": result.total,
        "page": page,
        "page_size": page_size,
        "url": f"{COMPLIANCE_URL}/history",
    }
