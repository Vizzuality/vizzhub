"""SBOM inventory read API: search, project view, coverage and downloads."""

import asyncio
import gzip
import io
import json
import re
import zipfile
from collections.abc import Sequence
from typing import Annotated, Any, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.core.api.deps import DBSession
from app.core.auth import TokenData
from app.core.models.project import ProjectDB
from app.core.permissions import Action, require_permission
from app.modules.sbom.models import SbomDocumentDB, SbomDocumentProjectDB
from app.modules.sbom.schemas import (
    ComponentOut,
    CoverageRow,
    DocumentSummary,
    Page,
    SearchResult,
)
from app.modules.sbom.services import coverage_service, query_service, storage
from app.modules.sbom.services.environments import environment_kind_clause
from app.modules.sbom.services.spdx import cyclonedx_to_spdx

logger = structlog.get_logger()

router = APIRouter()

ViewUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_VIEW))]
ExportUser = Annotated[TokenData, Depends(require_permission(Action.SBOM_EXPORT))]
DownloadFormat = Literal["cyclonedx", "spdx"]

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_ERR_403 = {"description": "Missing permission"}
_ERR_502 = {"description": "Stored SBOM unavailable"}


def _bad_gateway() -> HTTPException:
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stored SBOM unavailable")


def _safe(part: str) -> str:
    return _UNSAFE.sub("-", part).strip("-") or "x"


def _suffix(fmt: DownloadFormat) -> str:
    return "cdx" if fmt == "cyclonedx" else "spdx"


def _filename(project_code: str | None, document: SbomDocumentDB, fmt: DownloadFormat) -> str:
    parts = [
        _safe(project_code or "project"),
        _safe(document.component),
        _safe(document.environment),
        _safe(document.commit_sha[:7]),
    ]
    return f"{'-'.join(parts)}.{_suffix(fmt)}.json"


class _StorageUnavailableError(Exception):
    pass


def _render(document: SbomDocumentDB, fmt: DownloadFormat) -> bytes:
    try:
        raw = gzip.decompress(storage.get_sbom(document.storage_key))
    except Exception as exc:
        logger.error("sbom_storage_unavailable", document_id=str(document.id), error=str(exc))
        raise _StorageUnavailableError from None
    if fmt == "cyclonedx":
        return raw
    bom: dict[str, Any] = json.loads(raw)
    spdx = cyclonedx_to_spdx(
        bom,
        document_name=f"{document.component}-{document.environment}-{document.commit_sha[:7]}",
        namespace=f"https://hub.vizzuality.com/api/sbom/documents/{document.id}",
    )
    return json.dumps(spdx).encode()


@router.get("/search", responses={400: {"description": "Invalid package query"}, 403: _ERR_403})
async def search(
    db: DBSession,
    _user: ViewUser,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    include_history: bool = False,
    include_staging: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> SearchResult:
    try:
        return await query_service.search_packages(db, q, include_history, include_staging, limit)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@router.get("/coverage", responses={403: _ERR_403})
async def coverage(db: DBSession, _user: ViewUser) -> list[CoverageRow]:
    return await coverage_service.get_coverage(db)


@router.get("/projects/{project_id}", responses={403: _ERR_403})
async def project_current(
    project_id: UUID, db: DBSession, _user: ViewUser
) -> list[DocumentSummary]:
    return await query_service.get_project_current(db, project_id)


@router.get("/projects/{project_id}/history", responses={403: _ERR_403})
async def project_history(
    project_id: UUID,
    db: DBSession,
    _user: ViewUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DocumentSummary]:
    return await query_service.get_project_history(db, project_id, limit)


@router.get(
    "/documents/{document_id}/components",
    responses={403: _ERR_403, 404: {"description": "Document not found"}},
)
async def document_components(
    document_id: UUID,
    db: DBSession,
    _user: ViewUser,
    search: str | None = None,
    type: str | None = None,  # noqa: A002
    license: str | None = None,  # noqa: A002
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=query_service.MAX_PAGE_SIZE)] = 50,
) -> Page[ComponentOut]:
    if await db.get(SbomDocumentDB, document_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return await query_service.list_components(
        db, document_id, search, type, license, page, page_size
    )


@router.get(
    "/documents/{document_id}/download",
    response_class=Response,
    responses={403: _ERR_403, 404: {"description": "Document not found"}, 502: _ERR_502},
)
async def download_document(
    document_id: UUID,
    db: DBSession,
    user: ExportUser,
    format: DownloadFormat = "cyclonedx",  # noqa: A002
) -> Response:
    document = await db.get(SbomDocumentDB, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    code = (
        await db.execute(
            select(ProjectDB.code)
            .join(SbomDocumentProjectDB, SbomDocumentProjectDB.project_id == ProjectDB.id)
            .where(SbomDocumentProjectDB.document_id == document_id)
            .order_by(SbomDocumentProjectDB.is_current.desc(), ProjectDB.name)
            .limit(1)
        )
    ).scalar_one_or_none()
    try:
        content = await asyncio.to_thread(_render, document, format)
    except _StorageUnavailableError:
        raise _bad_gateway() from None
    logger.info(
        "sbom_downloaded", document_id=str(document_id), format=format, user_id=user.user_id
    )
    return Response(
        content=content,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{_filename(code, document, format)}"'
        },
    )


def _build_zip(
    project_code: str | None, documents: Sequence[SbomDocumentDB], fmt: DownloadFormat
) -> bytes:
    buffer = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for document in documents:
            name = _filename(project_code, document, fmt)
            if name in used:
                name = name.replace(".json", f"-{str(document.id)[:8]}.json")
            used.add(name)
            archive.writestr(name, _render(document, fmt))
    return buffer.getvalue()


@router.get(
    "/projects/{project_id}/download",
    response_class=Response,
    responses={403: _ERR_403, 404: {"description": "Project not found"}, 502: _ERR_502},
)
async def download_project(
    project_id: UUID,
    db: DBSession,
    user: ExportUser,
    format: DownloadFormat = "cyclonedx",  # noqa: A002
) -> Response:
    project = await db.get(ProjectDB, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    documents = (
        (
            await db.execute(
                select(SbomDocumentDB)
                .join(SbomDocumentProjectDB, SbomDocumentProjectDB.document_id == SbomDocumentDB.id)
                .where(
                    SbomDocumentProjectDB.project_id == project_id,
                    SbomDocumentProjectDB.is_current.is_(True),
                    environment_kind_clause(SbomDocumentDB.environment, "production"),
                )
                .order_by(SbomDocumentDB.component, SbomDocumentDB.environment)
            )
        )
        .scalars()
        .all()
    )
    try:
        # Fetching, converting and deflating every document is CPU and I/O bound.
        content = await asyncio.to_thread(_build_zip, project.code, documents, format)
    except _StorageUnavailableError:
        raise _bad_gateway() from None
    logger.info(
        "sbom_project_downloaded",
        project_id=str(project_id),
        format=format,
        documents=len(documents),
        user_id=user.user_id,
    )
    zip_name = f"{_safe(project.code or project.name)}-sbom-{_suffix(format)}.zip"
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )
