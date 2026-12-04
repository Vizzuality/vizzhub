"""HTTP endpoints for accrual cells (line-keyed) and the grid view."""

from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.api.deps import DBSession
from app.core.auth import TokenData
from app.core.permissions.actions import Action
from app.core.permissions.dependencies import assert_permission, require_permission
from app.modules.accrual.models.accrual_cell import AccrualCellDB
from app.modules.accrual.models.accrual_line import AccrualLineDB
from app.modules.accrual.schemas.accrual_cell import (
    BulkCellsRequest,
    CellUpdate,
    LineCellUpsert,
    RedistributeRequest,
)
from app.modules.accrual.services import cell_service, grid_service
from app.modules.accrual.services.grid_service import MAX_GRID_YEAR_SPAN, serialize_cell

logger = structlog.get_logger()
router = APIRouter()

AccrualViewer = Annotated[TokenData, Depends(require_permission(Action.ACCRUAL_VIEW))]
AccrualManager = Annotated[TokenData, Depends(require_permission(Action.ACCRUAL_MANAGE))]


def _parse_user_id(token: TokenData) -> UUID | None:
    return UUID(token.user_id) if token.user_id else None


_LINE_NOT_FOUND = "Line not found"


@router.get(
    "/grid",
    responses={400: {"description": "invalid year range (year_to < year_from or span too large)"}},
)
async def get_grid(
    db: DBSession,
    _: AccrualViewer,
    year_from: int,
    year_to: int,
    status: str | None = None,
    currency: str | None = None,
    project_manager_id: UUID | None = None,
    source: str | None = None,
) -> dict:
    """Accrual grid: rows are **lines** (the revenue-recognition unit), not projects.

    Each line carries its linked projects as tags (0..N), its editable window, its
    value, and a health badge (Σcells vs value_eur, same-currency so no FX noise).
    Cells are keyed by ``line_id``.

    Filtering:
    - ``year_from`` / ``year_to``: keep lines whose window overlaps the span.
    - ``status`` / ``project_manager_id``: match on any LINKED project; unlinked
      lines are excluded when either is set.
    - ``currency``: match the line's own currency (Excel lines); lines without a
      currency are excluded when it is set.
    - ``source``: ``excel`` | ``team_budget`` | ``manual``.

    ``bounds`` (min/max window year over the status+pm+source-filtered set) and
    ``available_currencies`` drive the toolbar.
    """
    if year_to < year_from:
        raise HTTPException(status_code=400, detail="year_to must be >= year_from")
    if year_to - year_from > MAX_GRID_YEAR_SPAN:
        raise HTTPException(
            status_code=400,
            detail=f"year span must not exceed {MAX_GRID_YEAR_SPAN} years",
        )

    return await grid_service.build_grid(
        db,
        year_from=year_from,
        year_to=year_to,
        status=status,
        currency=currency,
        project_manager_id=project_manager_id,
        source=source,
    )


@router.patch(
    "/cells/{cell_id}",
    responses={
        404: {"description": "Cell not found"},
        409: {"description": "Cell is frozen"},
    },
)
async def patch_cell(
    cell_id: UUID,
    payload: CellUpdate,
    db: DBSession,
    user: AccrualManager,
) -> dict:
    """Set an existing cell to an explicit amount, marking it a manual override."""
    cell = await db.get(AccrualCellDB, cell_id)
    if cell is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cell not found")
    if cell.line_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cell is not attached to a line"
        )
    try:
        await cell_service.set_cell_amount_by_line(
            db,
            line_id=cell.line_id,
            year=cell.year,
            month=cell.month,
            amount=payload.amount,
            user_id=_parse_user_id(user),
        )
    except cell_service.CellFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.refresh(cell)
    return serialize_cell(cell)


@router.put(
    "/lines/{line_id}/cells",
    responses={
        404: {"description": _LINE_NOT_FOUND},
        409: {"description": "Cell is frozen"},
    },
)
async def upsert_line_cell(
    line_id: UUID,
    payload: LineCellUpsert,
    db: DBSession,
    user: AccrualManager,
) -> dict:
    """Create or update a cell on a line at (year, month) — the inline-edit path.

    Keyed by ``line_id`` so it works for multi-project and unlinked lines.
    Editing a previously-empty month creates the cell.
    """
    line = await db.get(AccrualLineDB, line_id)
    if line is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_LINE_NOT_FOUND)
    try:
        cell = await cell_service.set_cell_amount_by_line(
            db,
            line_id=line_id,
            year=payload.year,
            month=payload.month,
            amount=payload.amount,
            user_id=_parse_user_id(user),
        )
    except cell_service.CellFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return serialize_cell(cell)


@router.post(
    "/lines/{line_id}/redistribute",
    responses={
        403: {"description": "include_frozen requires accrual:period_manage"},
        404: {"description": _LINE_NOT_FOUND},
    },
)
async def redistribute_line(
    line_id: UUID,
    payload: RedistributeRequest,
    db: DBSession,
    user: AccrualManager,
) -> dict:
    """Spread the line's value_eur uniformly across its window's months.

    Covers the whole window (``full_range``) in both modes: the default skips
    frozen cells (reserving their amount), so historical non-frozen months are
    filled too — not just the open period. ``include_frozen`` additionally
    rewrites recognised (frozen) cells and is gated on period_manage.
    """
    line = await db.get(AccrualLineDB, line_id)
    if line is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_LINE_NOT_FOUND)
    if payload.include_frozen:
        assert_permission(user, Action.ACCRUAL_PERIOD_MANAGE)
        cells_updated = await cell_service.redistribute_for_line(
            db, line_id=line_id, force=True, full_range=True, include_frozen=True
        )
    else:
        cells_updated = await cell_service.redistribute_for_line(
            db, line_id=line_id, force=payload.force, full_range=True
        )
    logger.info(
        "accrual_redistribute_line_endpoint",
        line_id=str(line_id),
        cells_updated=cells_updated,
        force=payload.force,
        include_frozen=payload.include_frozen,
        user_id=user.user_id,
    )
    return {"cells_updated": cells_updated}


@router.delete(
    "/cells/{cell_id}/override",
    responses={
        404: {"description": "Cell not found"},
        409: {"description": "Cell is frozen"},
    },
)
async def delete_override(
    cell_id: UUID,
    db: DBSession,
    user: AccrualManager,
) -> dict:
    """Clear a manual override and redistribute the freed budget across remaining months."""
    cell = await db.get(AccrualCellDB, cell_id)
    if cell is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cell not found")
    if cell.line_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cell is not attached to a line"
        )
    try:
        await cell_service.clear_override_by_line(
            db,
            line_id=cell.line_id,
            year=cell.year,
            month=cell.month,
        )
    except cell_service.CellFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.refresh(cell)
    logger.info(
        "accrual_override_cleared",
        cell_id=str(cell.id),
        line_id=str(cell.line_id),
        user_id=user.user_id,
    )
    return serialize_cell(cell)


@router.post(
    "/cells/bulk",
    responses={409: {"description": "Bulk write hit a frozen cell — entire batch reverted"}},
)
async def bulk_cells(
    payload: BulkCellsRequest,
    db: DBSession,
    user: AccrualManager,
) -> dict:
    """Apply many cell overrides atomically. A frozen cell aborts the whole batch."""
    try:
        results = await cell_service.bulk_set_cells_by_line(
            db,
            updates=[u.model_dump() for u in payload.updates],
            user_id=_parse_user_id(user),
        )
    except cell_service.CellFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    logger.info(
        "accrual_bulk_cells_endpoint",
        count=len(results),
        user_id=user.user_id,
    )
    return {"updated": len(results)}
