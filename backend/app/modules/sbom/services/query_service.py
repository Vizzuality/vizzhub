"""Read queries over the SBOM inventory."""

import re
from uuid import UUID

import structlog
from sqlalchemy import Case, Select, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomPlatformServiceDB,
)
from app.modules.sbom.schemas import (
    ComponentOut,
    DocumentSummary,
    Page,
    SearchHit,
    SearchResult,
)
from app.modules.sbom.scope import sbom_project_scope
from app.modules.sbom.services.environments import (
    EnvironmentKind,
    classify_environment,
    environment_kind_clause,
)
from app.modules.sbom.services.versions import PackageQuery, matches, parse_query

MAX_PAGE_SIZE = 200
MIN_PREFIX_LENGTH = 2

logger = structlog.get_logger()


def _kind_of(document: SbomDocumentDB) -> EnvironmentKind:
    kind = classify_environment(document.environment)
    if kind is None:
        logger.warning(
            "sbom_environment_unclassified",
            document_id=str(document.id),
            environment=document.environment,
        )
        return "production"
    return kind


def _kind_order() -> Case[int]:
    return case(
        (environment_kind_clause(SbomDocumentDB.environment, "production"), 0),
        (environment_kind_clause(SbomDocumentDB.environment, "staging"), 1),
        else_=2,
    )


def _escape_like(value: str) -> str:
    return re.sub(r"([\\%_])", r"\\\1", value)


async def search_packages(
    db: AsyncSession,
    query: str,
    include_history: bool = False,
    include_staging: bool = False,
    limit: int = 200,
) -> SearchResult:
    """Find packages by name and optional version constraint.

    Production documents only unless `include_staging`, independent of `include_history`.
    `items` holds at most `limit` hits; `total` is the exact number of matches
    after the version filter and `truncated` is true when `total` exceeds `limit`.
    Raises ValueError on a malformed query or a prefix shorter than 2 characters.
    """
    parsed = parse_query(query)
    name = parsed.normalized_name
    prefix = parsed.op is None and name.endswith("*")
    stmt = (
        select(SbomComponentDB, SbomDocumentDB, ProjectDB, SbomDocumentProjectDB.is_current)
        .join(SbomDocumentDB, SbomDocumentDB.id == SbomComponentDB.document_id)
        .join(SbomDocumentProjectDB, SbomDocumentProjectDB.document_id == SbomDocumentDB.id)
        .join(ProjectDB, ProjectDB.id == SbomDocumentProjectDB.project_id)
    )
    if prefix:
        if len(name.rstrip("*")) < MIN_PREFIX_LENGTH:
            raise ValueError("Prefix search needs at least 2 characters before '*'")
        stmt = stmt.where(
            SbomComponentDB.normalized_name.startswith(
                _escape_like(name.rstrip("*")), autoescape=False, escape="\\"
            )
        )
    else:
        stmt = stmt.where(SbomComponentDB.normalized_name == name)
    kinds: list[EnvironmentKind] = ["production", "staging"] if include_staging else ["production"]
    stmt = stmt.where(or_(*(environment_kind_clause(SbomDocumentDB.environment, k) for k in kinds)))
    if not include_history:
        stmt = stmt.where(SbomDocumentProjectDB.is_current.is_(True), sbom_project_scope())
    stmt = stmt.order_by(
        ProjectDB.name, SbomDocumentDB.component, SbomDocumentDB.received_at.desc()
    )

    hits: list[SearchHit] = []
    for component, document, project, is_current in (await db.execute(stmt)).all():
        if not matches(component.version, parsed):
            continue
        hits.append(
            SearchHit(
                project_id=project.id,
                project_name=project.name,
                component=document.component,
                environment=document.environment,
                environment_kind=_kind_of(document),
                package=component.name,
                version=component.version,
                version_known=component.version is not None,
                type=component.type,
                purl=component.purl,
                commit_sha=document.commit_sha,
                image=document.image,
                digest=document.digest,
                received_at=document.received_at,
                is_current=is_current,
            )
        )
    hits.extend(await _platform_hits(db, parsed, name, prefix, include_history))
    hits.sort(key=lambda h: (h.project_name, h.component, -h.received_at.timestamp()))
    total = len(hits)
    items = hits[:limit]
    return SearchResult(items=items, total=total, truncated=total > len(items))


async def _platform_hits(
    db: AsyncSession, parsed: PackageQuery, name: str, prefix: bool, include_history: bool
) -> list[SearchHit]:
    stmt = select(SbomPlatformServiceDB, ProjectDB).join(
        ProjectDB, ProjectDB.id == SbomPlatformServiceDB.project_id
    )
    if prefix:
        stmt = stmt.where(
            SbomPlatformServiceDB.normalized_name.startswith(
                _escape_like(name.rstrip("*")), autoescape=False, escape="\\"
            )
        )
    else:
        stmt = stmt.where(SbomPlatformServiceDB.normalized_name == name)
    if not include_history:
        stmt = stmt.where(sbom_project_scope())
    return [
        SearchHit(
            source="platform",
            project_id=project.id,
            project_name=project.name,
            component="platform",
            environment="production",
            environment_kind="production",
            package=service.name,
            version=service.version,
            version_known=service.version is not None,
            type="platform",
            purl=None,
            commit_sha="",
            image=service.provider or "",
            digest="",
            received_at=service.updated_at,
            is_current=True,
        )
        for service, project in (await db.execute(stmt)).all()
        if service.version is None or matches(service.version, parsed)
    ]


def _summary(document: SbomDocumentDB, is_current: bool) -> DocumentSummary:
    return DocumentSummary(
        id=document.id,
        component=document.component,
        environment=document.environment,
        environment_kind=_kind_of(document),
        image=document.image,
        digest=document.digest,
        commit_sha=document.commit_sha,
        ref=document.ref,
        workflow_run_url=document.workflow_run_url,
        generator=document.generator,
        received_at=document.received_at,
        component_count=document.component_count,
        counts_by_type=document.counts_by_type,
        licenses=document.licenses,
        is_current=is_current,
    )


def _project_documents(project_id: UUID) -> Select[tuple[SbomDocumentDB, bool]]:
    return (
        select(SbomDocumentDB, SbomDocumentProjectDB.is_current)
        .join(SbomDocumentProjectDB, SbomDocumentProjectDB.document_id == SbomDocumentDB.id)
        .where(SbomDocumentProjectDB.project_id == project_id)
    )


async def get_project_current(db: AsyncSession, project_id: UUID) -> list[DocumentSummary]:
    stmt = _project_documents(project_id).where(SbomDocumentProjectDB.is_current.is_(True))
    stmt = stmt.order_by(_kind_order(), SbomDocumentDB.component, SbomDocumentDB.environment)
    return [_summary(doc, cur) for doc, cur in (await db.execute(stmt)).all()]


async def get_project_history(
    db: AsyncSession, project_id: UUID, limit: int = 50
) -> list[DocumentSummary]:
    stmt = _project_documents(project_id).order_by(SbomDocumentDB.received_at.desc()).limit(limit)
    return [_summary(doc, cur) for doc, cur in (await db.execute(stmt)).all()]


async def list_components(
    db: AsyncSession,
    document_id: UUID,
    search: str | None = None,
    type: str | None = None,  # noqa: A002
    license: str | None = None,  # noqa: A002
    page: int = 1,
    page_size: int = 50,
) -> Page[ComponentOut]:
    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    conditions = [SbomComponentDB.document_id == document_id]
    if search:
        conditions.append(
            SbomComponentDB.name.icontains(_escape_like(search), autoescape=False, escape="\\")
        )
    if type:
        conditions.append(SbomComponentDB.type == type)
    if license:
        conditions.append(SbomComponentDB.licenses.contains([license]))
    total = (
        await db.execute(select(func.count()).select_from(SbomComponentDB).where(*conditions))
    ).scalar_one()
    rows = await db.execute(
        select(SbomComponentDB)
        .where(*conditions)
        .order_by(SbomComponentDB.normalized_name, SbomComponentDB.version, SbomComponentDB.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [
        ComponentOut(name=c.name, version=c.version, type=c.type, purl=c.purl, licenses=c.licenses)
        for c in rows.scalars()
    ]
    return Page[ComponentOut](items=items, total=total, page=page, page_size=page_size)
