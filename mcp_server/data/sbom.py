"""SBOM data access — package search, current project SBOMs and history."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.public import (
    DocumentSummary,
    get_project_current,
    get_project_history,
    get_project_platform,
    list_components,
    search_packages,
)

BASE_URL = "https://hub.vizzuality.com"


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
    documents = []
    for summary in await get_project_current(session, project_id):
        components = await list_components(
            session, summary.id, search=component, page=page, page_size=page_size
        )
        documents.append({**_document(summary), "components": components.model_dump(mode="json")})
    platform = await get_project_platform(session, project_id)
    return {
        "project_id": str(project_id),
        "url": project_url(project_id),
        "documents": documents,
        "platform_services": [p.model_dump(mode="json") for p in platform],
    }


async def get_history(session: AsyncSession, project_id: UUID, limit: int) -> dict:
    """Document summaries for a project, newest first, without component lists."""
    documents = await get_project_history(session, project_id, limit=limit)
    return {
        "project_id": str(project_id),
        "url": project_url(project_id),
        "documents": [_document(d) for d in documents],
    }
