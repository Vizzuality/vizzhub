"""XLSX export of the accrual grid (/api/accrual/grid/export)."""

import structlog
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.api.deps import DBSession
from app.core.services.export_helpers import XLSX_MEDIA_TYPE, save_to_bytes
from app.modules.accrual.api.cells import AccrualViewer, get_grid
from app.modules.accrual.schemas.accrual_cell import GridExportRequest
from app.modules.accrual.services.grid_export import build_grid_workbook

logger = structlog.get_logger()
router = APIRouter()


@router.post(
    "/grid/export",
    responses={400: {"description": "invalid year range (year_to < year_from or span too large)"}},
)
async def export_grid(
    payload: GridExportRequest,
    db: DBSession,
    user: AccrualViewer,
) -> StreamingResponse:
    """The grid as XLSX. The client sends the visible line ids in display order so the
    file matches the screen; the server re-reads the data so values stay authoritative."""
    grid = await get_grid(db, user, year_from=payload.year_from, year_to=payload.year_to)
    line_ids = [str(line_id) for line_id in payload.line_ids]
    workbook = build_grid_workbook(grid, line_ids)
    logger.info(
        "accrual_grid_exported",
        user_id=user.user_id,
        year_from=payload.year_from,
        year_to=payload.year_to,
        line_count=len(line_ids),
    )
    filename = f"accrual_grid_{payload.year_from}-{payload.year_to}.xlsx"
    return StreamingResponse(
        save_to_bytes(workbook),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
