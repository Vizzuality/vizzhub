"""Ingestion of CycloneDX SBOMs uploaded by production deploys."""

import asyncio
import json
import re
import zlib
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
)
from app.modules.sbom.services import storage
from app.modules.sbom.services.cyclonedx import InvalidSbomError, ParsedBom, parse_cyclonedx
from app.modules.sbom.services.environments import classify_environment, normalize_environment
from app.modules.sbom.services.oidc import OidcClaims
from app.modules.sbom.services.repositories import RepositoryMismatchError, resolve_repository

logger = structlog.get_logger()

MAX_COMPRESSED_BYTES = 10 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_IMAGE_LENGTH = 512
MAX_COMPONENTS = 100_000
MAX_EXPECTED_COMPONENTS = 100
# 7 bound columns per component row; asyncpg caps a statement at 32767 params.
COMPONENT_BATCH_SIZE = 1000

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_COMPONENT = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_GZIP_WBITS = 16 + zlib.MAX_WBITS

_NAME_MAX = SbomComponentDB.__table__.c.name.type.length
_VERSION_MAX = SbomComponentDB.__table__.c.version.type.length
_TYPE_MAX = SbomComponentDB.__table__.c.type.type.length
_GENERATOR_MAX = SbomDocumentDB.__table__.c.generator.type.length
_ENVIRONMENT_MAX = SbomDocumentDB.__table__.c.environment.type.length
_SHA_MAX = SbomDocumentDB.__table__.c.commit_sha.type.length
_REF_MAX = SbomDocumentDB.__table__.c.ref.type.length


class IngestRejectedError(Exception):
    def __init__(self, status_code: int, reason: str) -> None:
        super().__init__(reason)
        self.status_code = status_code
        self.reason = reason


@dataclass(frozen=True)
class SbomHeaders:
    image: str
    digest: str
    component: str
    expected_components: list[str] | None = None


@dataclass(frozen=True)
class DeployTarget:
    """The deploy an SBOM describes, however the upload was authenticated."""

    repository_id: int
    repository: str
    commit_sha: str
    ref: str
    workflow_run_url: str
    environment: str
    fidelity: str
    event_id: UUID | None = None
    deployed_at: datetime | None = None


@dataclass(frozen=True)
class SbomBody:
    gz_bytes: bytes
    json_bytes: bytes


@dataclass(frozen=True)
class IngestOutcome:
    document_id: UUID
    duplicate: bool
    project_ids: list[UUID]


def check_environment(claims: OidcClaims) -> str:
    environment = normalize_environment(claims.environment) if claims.environment else None
    if environment is None or classify_environment(environment) is None:
        raise IngestRejectedError(403, "unsupported_environment")
    if len(environment) > _ENVIRONMENT_MAX:
        raise IngestRejectedError(400, "invalid_environment")
    if len(claims.sha) > _SHA_MAX or len(claims.ref) > _REF_MAX:
        raise IngestRejectedError(400, "invalid_claims")
    return environment


def action_target(claims: OidcClaims, environment: str) -> DeployTarget:
    return DeployTarget(
        repository_id=claims.repository_id,
        repository=claims.repository,
        commit_sha=claims.sha,
        ref=claims.ref,
        workflow_run_url=claims.workflow_run_url,
        environment=environment,
        fidelity="exact",
    )


def collector_target(
    claims: OidcClaims,
    event: SbomDeployEventDB,
    fidelity: str,
    repository_full_name: str | None = None,
) -> DeployTarget:
    """`repository_full_name` is the stored name; the event's is the name at webhook time."""
    return DeployTarget(
        repository_id=event.repository_id,
        repository=repository_full_name or event.repository_full_name,
        commit_sha=event.commit_sha,
        ref=f"deploy:{event.raw_environment}"[:_REF_MAX],
        workflow_run_url=claims.workflow_run_url,
        environment=event.environment,
        fidelity=fidelity,
        event_id=event.id,
        deployed_at=event.deployed_at,
    )


def parse_headers(headers: Mapping[str, str]) -> SbomHeaders:
    if headers.get("content-encoding", "").strip().lower() != "gzip":
        raise IngestRejectedError(400, "unsupported_encoding")
    image = headers.get("x-sbom-image", "").strip()
    if not image or len(image) > MAX_IMAGE_LENGTH or not image.isprintable():
        raise IngestRejectedError(400, "invalid_image")
    digest = headers.get("x-sbom-digest", "")
    if not _DIGEST.fullmatch(digest):
        raise IngestRejectedError(400, "invalid_digest")
    component = headers.get("x-sbom-component", "")
    if not _COMPONENT.fullmatch(component):
        raise IngestRejectedError(400, "invalid_component")
    return SbomHeaders(
        image=image,
        digest=digest,
        component=component,
        expected_components=_parse_expected(headers.get("x-sbom-expected-components")),
    )


def _parse_expected(value: str | None) -> list[str] | None:
    """Comma-separated components the run meant to upload; absent for older actions."""
    if value is None or not value.strip():
        return None
    names = sorted({name.strip() for name in value.split(",") if name.strip()})
    if len(names) > MAX_EXPECTED_COMPONENTS or not all(_COMPONENT.fullmatch(n) for n in names):
        raise IngestRejectedError(400, "invalid_expected_components")
    return names


def check_content_length(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        length = int(value)
    except ValueError:
        raise IngestRejectedError(400, "invalid_content_length") from None
    if length < 0:
        raise IngestRejectedError(400, "invalid_content_length")
    if length > MAX_COMPRESSED_BYTES:
        raise IngestRejectedError(413, "body_too_large")
    return length


def _inflate(decompressor: Any, data: bytes, out: bytearray) -> None:
    if decompressor.eof:
        if data:
            # Trailing bytes or a second gzip member: what we parse must be
            # exactly what we store.
            raise IngestRejectedError(400, "invalid_gzip")
        return
    try:
        while data:
            budget = MAX_DECOMPRESSED_BYTES - len(out) + 1
            out += decompressor.decompress(data, budget)
            if len(out) > MAX_DECOMPRESSED_BYTES:
                raise IngestRejectedError(413, "decompressed_too_large")
            data = decompressor.unconsumed_tail
            if decompressor.eof and decompressor.unused_data:
                raise IngestRejectedError(400, "invalid_gzip")
    except zlib.error:
        raise IngestRejectedError(400, "invalid_gzip") from None


async def read_gzip_body(chunks: AsyncIterator[bytes], content_length: str | None) -> SbomBody:
    """Read and inflate the body incrementally, never holding more than the limits."""
    check_content_length(content_length)
    compressed = bytearray()
    inflated = bytearray()
    decompressor = zlib.decompressobj(_GZIP_WBITS)
    async for chunk in chunks:
        if not chunk:
            continue
        compressed += chunk
        if len(compressed) > MAX_COMPRESSED_BYTES:
            raise IngestRejectedError(413, "body_too_large")
        _inflate(decompressor, chunk, inflated)
    if not decompressor.eof:
        raise IngestRejectedError(400, "invalid_gzip")
    return SbomBody(gz_bytes=bytes(compressed), json_bytes=bytes(inflated))


def _parse_body_sync(body: SbomBody) -> ParsedBom:
    try:
        data = json.loads(body.json_bytes)
    except (ValueError, RecursionError):
        raise IngestRejectedError(400, "invalid_json") from None
    try:
        parsed = parse_cyclonedx(data)
    except InvalidSbomError:
        raise IngestRejectedError(400, "invalid_cyclonedx") from None
    if len(parsed.components) > MAX_COMPONENTS:
        raise IngestRejectedError(413, "too_many_components")
    return parsed


async def parse_body(body: SbomBody) -> ParsedBom:
    # Up to 32 MB of JSON: parse off the event loop.
    return await asyncio.to_thread(_parse_body_sync, body)


async def _existing_document_id(
    db: AsyncSession, target: DeployTarget, headers: SbomHeaders
) -> UUID | None:
    return (
        await db.execute(
            select(SbomDocumentDB.id).where(
                SbomDocumentDB.repository_id == target.repository_id,
                SbomDocumentDB.digest == headers.digest,
                SbomDocumentDB.commit_sha == target.commit_sha,
                SbomDocumentDB.component == headers.component,
                SbomDocumentDB.environment == target.environment,
            )
        )
    ).scalar_one_or_none()


async def _insert_components(db: AsyncSession, document_id: UUID, parsed: ParsedBom) -> None:
    rows = [
        {
            "document_id": document_id,
            "name": c.name[:_NAME_MAX],
            "normalized_name": c.normalized_name[:_NAME_MAX],
            "version": c.version[:_VERSION_MAX] if c.version else None,
            "type": c.type[:_TYPE_MAX],
            "purl": c.purl,
            "licenses": c.licenses,
        }
        for c in parsed.components
    ]
    for start in range(0, len(rows), COMPONENT_BATCH_SIZE):
        await db.execute(insert(SbomComponentDB), rows[start : start + COMPONENT_BATCH_SIZE])


async def _mark_current(
    db: AsyncSession, document_id: UUID, project_id: UUID, component: str, environment: str
) -> None:
    same_slot = select(SbomDocumentDB.id).where(
        SbomDocumentDB.component == component,
        SbomDocumentDB.environment == environment,
        SbomDocumentDB.id != document_id,
    )
    await db.execute(
        update(SbomDocumentProjectDB)
        .where(
            SbomDocumentProjectDB.project_id == project_id,
            SbomDocumentProjectDB.is_current.is_(True),
            SbomDocumentProjectDB.document_id.in_(same_slot),
        )
        .values(is_current=False)
    )
    await db.execute(
        pg_insert(SbomDocumentProjectDB)
        .values(document_id=document_id, project_id=project_id, is_current=True)
        .on_conflict_do_update(
            index_elements=["document_id", "project_id"], set_={"is_current": True}
        )
    )


async def _superseded(
    db: AsyncSession, document_id: UUID, project_id: UUID, target: DeployTarget, component: str
) -> bool:
    """True when the slot's current document belongs to a later deploy of the same repo.

    A late collector upload for an older deploy must not displace a newer deploy's SBOM.
    """
    if target.deployed_at is None:
        return False
    newer_event = (
        select(SbomDeployEventDB.id)
        .where(
            SbomDeployEventDB.repository_id == target.repository_id,
            SbomDeployEventDB.environment == target.environment,
            SbomDeployEventDB.commit_sha == SbomDocumentDB.commit_sha,
            SbomDeployEventDB.deployed_at > target.deployed_at,
        )
        .exists()
    )
    found = await db.execute(
        select(SbomDocumentDB.id)
        .join(SbomDocumentProjectDB, SbomDocumentProjectDB.document_id == SbomDocumentDB.id)
        .where(
            SbomDocumentProjectDB.project_id == project_id,
            SbomDocumentProjectDB.is_current.is_(True),
            SbomDocumentDB.component == component,
            SbomDocumentDB.environment == target.environment,
            SbomDocumentDB.id != document_id,
            newer_event,
        )
        .limit(1)
    )
    return found.first() is not None


async def _link_project(
    db: AsyncSession, document_id: UUID, project_id: UUID, component: str, target: DeployTarget
) -> bool:
    """Link the document to the project; make it current unless a newer deploy holds the slot."""
    if not await _superseded(db, document_id, project_id, target, component):
        await _mark_current(db, document_id, project_id, component, target.environment)
        return True
    await db.execute(
        pg_insert(SbomDocumentProjectDB)
        .values(document_id=document_id, project_id=project_id, is_current=False)
        .on_conflict_do_nothing(index_elements=["document_id", "project_id"])
    )
    logger.info(
        "sbom_current_superseded",
        document_id=str(document_id),
        event_id=str(target.event_id) if target.event_id else None,
        component=component,
        environment=target.environment,
    )
    return False


async def _duplicate(
    db: AsyncSession,
    document_id: UUID,
    project_ids: list[UUID],
    headers: SbomHeaders,
    target: DeployTarget,
) -> IngestOutcome:
    """Re-run of a known deploy: make it current again where it no longer is.

    A rollback to an earlier build re-sends that build's SBOM; it must become
    current again. A retry of the latest deploy changes nothing.
    """
    links = dict(
        (
            await db.execute(
                select(SbomDocumentProjectDB.project_id, SbomDocumentProjectDB.is_current).where(
                    SbomDocumentProjectDB.document_id == document_id
                )
            )
        )
        .tuples()
        .all()
    )
    restored = [
        pid
        for pid in project_ids
        if links.get(pid) is not True
        and await _link_project(db, document_id, pid, headers.component, target)
    ]
    if restored:
        logger.info(
            "sbom_received",
            duplicate=True,
            document_id=str(document_id),
            component=headers.component,
            environment=target.environment,
            digest=headers.digest,
            fidelity=target.fidelity,
            event_id=str(target.event_id) if target.event_id else None,
            restored_project_ids=[str(p) for p in restored],
        )
    return IngestOutcome(
        document_id=document_id,
        duplicate=True,
        project_ids=sorted(set(links) | set(project_ids)),
    )


async def ingest(
    db: AsyncSession,
    target: DeployTarget,
    headers: SbomHeaders,
    body: SbomBody,
    parsed: ParsedBom,
) -> IngestOutcome:
    try:
        resolved = await resolve_repository(db, target.repository_id, target.repository)
    except RepositoryMismatchError:
        raise IngestRejectedError(409, "repository_mismatch") from None
    if not resolved.projects:
        raise IngestRejectedError(404, "unknown_repository")

    project_ids = sorted(p.id for p in resolved.projects)
    existing_id = await _existing_document_id(db, target, headers)
    if existing_id is not None:
        return await _duplicate(db, existing_id, project_ids, headers, target)

    document_id = uuid4()
    storage_key = storage.sbom_storage_key(target.repository_id, document_id)
    await asyncio.to_thread(storage.put_sbom, storage_key, body.gz_bytes)

    inserted = await db.execute(
        pg_insert(SbomDocumentDB)
        .values(
            id=document_id,
            repository_id=target.repository_id,
            component=headers.component,
            environment=target.environment,
            image=headers.image,
            digest=headers.digest,
            commit_sha=target.commit_sha,
            ref=target.ref,
            workflow_run_url=target.workflow_run_url,
            generator=parsed.generator[:_GENERATOR_MAX] if parsed.generator else None,
            spec_version=parsed.spec_version,
            storage_key=storage_key,
            size_bytes=len(body.json_bytes),
            component_count=len(parsed.components),
            counts_by_type=parsed.counts_by_type,
            licenses=parsed.licenses,
            expected_components=headers.expected_components,
            fidelity=target.fidelity,
        )
        .on_conflict_do_nothing(constraint="uq_sbom_documents_deploy")
        .returning(SbomDocumentDB.id)
    )
    if inserted.scalar_one_or_none() is None:
        # A concurrent upload of the same deploy won the race.
        raced_id = await _existing_document_id(db, target, headers)
        if raced_id is None:
            raise RuntimeError("sbom_document conflict without a matching row")
        return await _duplicate(db, raced_id, project_ids, headers, target)

    await _insert_components(db, document_id, parsed)
    for project_id in project_ids:
        await _link_project(db, document_id, project_id, headers.component, target)
    await db.flush()

    logger.info(
        "sbom_received",
        repository=target.repository,
        repository_id=target.repository_id,
        component=headers.component,
        environment=target.environment,
        digest=headers.digest,
        commit_sha=target.commit_sha,
        fidelity=target.fidelity,
        event_id=str(target.event_id) if target.event_id else None,
        component_count=len(parsed.components),
        project_ids=[str(p) for p in project_ids],
    )
    return IngestOutcome(document_id=document_id, duplicate=False, project_ids=project_ids)
