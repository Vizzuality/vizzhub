"""Catalog writes (candidates, prohibited libraries, support windows) and their change log."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyCatalogChangeDB,
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.endoflife import ENDOFLIFE_PRODUCTS
from app.modules.sbom.policy.rules import is_valid_line, line_key
from app.modules.sbom.policy.window_refresh import windows_refreshed_by_component
from app.modules.sbom.schemas import (
    CatalogChange,
    PolicyCandidate,
    PolicyCatalog,
    ProhibitedLibrary,
    SupportWindow,
    WindowComponentFreshness,
)
from app.modules.sbom.services.cyclonedx import normalize_name

logger = structlog.get_logger()

WINDOWS_STALE_AFTER = timedelta(days=7)


class CatalogNotFoundError(Exception):
    pass


class CatalogConflictError(Exception):
    pass


class UnknownComponentError(Exception):
    pass


class InvalidLineError(Exception):
    pass


def _log_change(db: AsyncSession, actor_id: UUID, action: str, subject: str, detail: str) -> None:
    db.add(
        SbomPolicyCatalogChangeDB(
            at=datetime.now(UTC), actor_id=actor_id, action=action, subject=subject, detail=detail
        )
    )
    logger.info(f"sbom_catalog_{action}", user_id=str(actor_id), subject=subject)


def _window_sort_key(
    window: SbomPolicySupportWindowDB,
) -> tuple[str, bool, tuple[int, ...], str]:
    """Component, then numeric line order; lines that are not dotted integers go last."""
    key = line_key(window.line)
    return window.component, key is None, key or (), window.line


async def _active_library(
    db: AsyncSession, ecosystem: str, normalized: str
) -> SbomPolicyProhibitedLibraryDB | None:
    return await db.scalar(
        select(SbomPolicyProhibitedLibraryDB).where(
            SbomPolicyProhibitedLibraryDB.ecosystem == ecosystem,
            SbomPolicyProhibitedLibraryDB.name == normalized,
            SbomPolicyProhibitedLibraryDB.removed_at.is_(None),
        )
    )


async def get_catalog(db: AsyncSession, now: datetime) -> PolicyCatalog:
    adder = aliased(UserDB)
    rows = (
        await db.execute(
            select(SbomPolicyProhibitedLibraryDB, user_display_name_expr(adder))
            .outerjoin(adder, adder.id == SbomPolicyProhibitedLibraryDB.added_by_id)
            .where(SbomPolicyProhibitedLibraryDB.removed_at.is_(None))
            .order_by(SbomPolicyProhibitedLibraryDB.ecosystem, SbomPolicyProhibitedLibraryDB.name)
        )
    ).all()
    prohibited = [
        ProhibitedLibrary(
            id=lib.id,
            ecosystem=lib.ecosystem,
            name=lib.display_name,
            replacement=lib.replacement,
            reason=lib.reason,
            origin=lib.origin,
            added_at=lib.added_at,
            added_by_name=adder_name if lib.added_by_id else None,
        )
        for lib, adder_name in rows
    ]
    windows = sorted(
        (await db.execute(select(SbomPolicySupportWindowDB))).scalars().all(),
        key=_window_sort_key,
    )
    freshness = [
        WindowComponentFreshness(
            component=component,
            refreshed_at=at,
            stale=at is None or now - at > WINDOWS_STALE_AFTER,
        )
        for component, at in sorted((await windows_refreshed_by_component(db)).items())
    ]
    dates = [f.refreshed_at for f in freshness]
    return PolicyCatalog(
        prohibited=prohibited,
        windows=[
            SupportWindow(
                component=w.component, line=w.line, end_of_support=w.end_of_support, source=w.source
            )
            for w in windows
        ],
        window_components=freshness,
        windows_refreshed_at=None if None in dates else min(d for d in dates if d is not None),
        windows_stale=any(f.stale for f in freshness),
    )


async def list_candidates(db: AsyncSession, status: str) -> list[PolicyCandidate]:
    decider = aliased(UserDB)
    query = select(SbomPolicyCandidateDB, user_display_name_expr(decider)).outerjoin(
        decider, decider.id == SbomPolicyCandidateDB.decided_by_id
    )
    if status != "all":
        query = query.where(SbomPolicyCandidateDB.status == status)
    rows = (
        await db.execute(
            query.order_by(SbomPolicyCandidateDB.first_seen_at.desc(), SbomPolicyCandidateDB.name)
        )
    ).all()
    return [
        PolicyCandidate(
            id=c.id,
            ecosystem=c.ecosystem,
            name=c.display_name,
            signals=c.signals,
            evidence=c.evidence,
            projects=c.projects,
            status=c.status,
            first_seen_at=c.first_seen_at,
            decided_at=c.decided_at,
            decided_by_name=decider_name if c.decided_by_id else None,
            note=c.note,
        )
        for c, decider_name in rows
    ]


async def list_history(db: AsyncSession, limit: int) -> list[CatalogChange]:
    actor = aliased(UserDB)
    rows = (
        await db.execute(
            select(SbomPolicyCatalogChangeDB, user_display_name_expr(actor))
            .outerjoin(actor, actor.id == SbomPolicyCatalogChangeDB.actor_id)
            .order_by(SbomPolicyCatalogChangeDB.at.desc())
            .limit(limit)
        )
    ).all()
    return [
        CatalogChange(
            at=c.at,
            actor_name=actor_name if c.actor_id else None,
            action=c.action,
            subject=c.subject,
            detail=c.detail,
        )
        for c, actor_name in rows
    ]


async def _pending_candidate(db: AsyncSession, candidate_id: UUID) -> SbomPolicyCandidateDB:
    candidate = await db.get(SbomPolicyCandidateDB, candidate_id)
    if candidate is None:
        raise CatalogNotFoundError
    if candidate.status != "pending":
        raise CatalogConflictError
    return candidate


def _signal_reason(candidate: SbomPolicyCandidateDB) -> str:
    details = [str(s.get("detail", "")) for s in candidate.signals if isinstance(s, dict)]
    return "; ".join(d for d in details if d) or "Proposed by the candidate scan"


def _approval_detail(candidate: SbomPolicyCandidateDB, replacement: str, note: str | None) -> str:
    kinds = [str(s["kind"]) for s in candidate.signals if isinstance(s, dict) and s.get("kind")]
    detail = (
        f"Approved candidate (signals: {', '.join(kinds) or 'none'}). Replacement: {replacement}"
    )
    return f"{detail}. Note: {note}" if note else detail


async def approve_candidate(
    db: AsyncSession, candidate_id: UUID, actor_id: UUID, replacement: str, note: str | None
) -> bool:
    """Approve a candidate; returns True when it was already prohibited."""
    candidate = await _pending_candidate(db, candidate_id)
    now = datetime.now(UTC)
    normalized = normalize_name(candidate.display_name)
    already = await _active_library(db, candidate.ecosystem, normalized) is not None
    if not already:
        db.add(
            SbomPolicyProhibitedLibraryDB(
                ecosystem=candidate.ecosystem,
                name=normalized,
                display_name=candidate.display_name,
                replacement=replacement,
                reason=note or _signal_reason(candidate),
                origin="candidate",
                added_by_id=actor_id,
                added_at=now,
            )
        )
        _log_change(
            db,
            actor_id,
            "library_added",
            f"{candidate.ecosystem}:{candidate.display_name}",
            _approval_detail(candidate, replacement, note),
        )
    candidate.status = "approved"
    candidate.decided_by_id = actor_id
    candidate.decided_at = now
    candidate.note = note
    await db.flush()
    logger.info(
        "sbom_catalog_candidate_approved",
        user_id=str(actor_id),
        subject=f"{candidate.ecosystem}:{candidate.display_name}",
        already_prohibited=already,
    )
    return already


async def dismiss_candidate(
    db: AsyncSession, candidate_id: UUID, actor_id: UUID, note: str
) -> None:
    candidate = await _pending_candidate(db, candidate_id)
    candidate.status = "dismissed"
    candidate.decided_by_id = actor_id
    candidate.decided_at = datetime.now(UTC)
    candidate.note = note
    _log_change(
        db,
        actor_id,
        "candidate_dismissed",
        f"{candidate.ecosystem}:{candidate.display_name}",
        note,
    )
    await db.flush()


async def add_library(
    db: AsyncSession, actor_id: UUID, ecosystem: str, name: str, replacement: str, reason: str
) -> UUID:
    normalized = normalize_name(name)
    if await _active_library(db, ecosystem, normalized) is not None:
        raise CatalogConflictError
    library = SbomPolicyProhibitedLibraryDB(
        ecosystem=ecosystem,
        name=normalized,
        display_name=name,
        replacement=replacement,
        reason=reason,
        origin="manual",
        added_by_id=actor_id,
        added_at=datetime.now(UTC),
    )
    db.add(library)
    _log_change(
        db,
        actor_id,
        "library_added",
        f"{ecosystem}:{name}",
        f"Reason: {reason}. Replacement: {replacement}",
    )
    await db.flush()
    return library.id


async def remove_library(db: AsyncSession, library_id: UUID, actor_id: UUID, reason: str) -> None:
    library = await db.get(SbomPolicyProhibitedLibraryDB, library_id)
    if library is None or library.removed_at is not None:
        raise CatalogNotFoundError
    library.removed_at = datetime.now(UTC)
    _log_change(
        db, actor_id, "library_removed", f"{library.ecosystem}:{library.display_name}", reason
    )
    await db.flush()


async def set_manual_window(
    db: AsyncSession,
    actor_id: UUID,
    component: str,
    line: str,
    end_of_support: date | None,
    reason: str,
) -> SupportWindow:
    if component not in ENDOFLIFE_PRODUCTS:
        raise UnknownComponentError
    if not is_valid_line(component, line):
        raise InvalidLineError
    now = datetime.now(UTC)
    row = await db.scalar(
        select(SbomPolicySupportWindowDB).where(
            SbomPolicySupportWindowDB.component == component,
            SbomPolicySupportWindowDB.line == line,
        )
    )
    if row is None:
        row = SbomPolicySupportWindowDB(component=component, line=line)
        db.add(row)
    row.end_of_support = end_of_support
    row.source = "manual"
    row.refreshed_at = now
    label = end_of_support.isoformat() if end_of_support else "still supported"
    _log_change(db, actor_id, "window_manual", f"{component} {line}", f"{label}: {reason}")
    await db.flush()
    return SupportWindow(
        component=component, line=line, end_of_support=end_of_support, source="manual"
    )
