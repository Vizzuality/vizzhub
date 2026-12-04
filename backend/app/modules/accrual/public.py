"""Public interface for the accrual module.

Other modules (and the MCP server) should import from here, never from accrual internals.
"""

from app.modules.accrual.models.accrual_cell import AccrualCellDB
from app.modules.accrual.models.accrual_line import AccrualLineDB, LineSource
from app.modules.accrual.models.accrual_line_project import AccrualLineProjectDB
from app.modules.accrual.services.budget_derivation import (
    convert_original_budget,
    drop_project_derived_line,
    upsert_derived_line,
)
from app.modules.accrual.services.cell_service import (
    CellError,
    CellFrozenError,
    bulk_set_cells_by_line,
    redistribute_for_line,
)
from app.modules.accrual.services.dashboard_service import build_summary
from app.modules.accrual.services.grid_service import (
    MAX_GRID_YEAR_SPAN,
    build_grid,
    data_quality_note,
    dates_diverged,
    line_health,
    window_month_gaps,
)
from app.modules.accrual.services.line_service import (
    apply_line_update,
    link_project,
    unlink_project,
)
from app.modules.accrual.services.period_service import get_current_period

__all__ = [
    "MAX_GRID_YEAR_SPAN",
    "AccrualCellDB",
    "AccrualLineDB",
    "AccrualLineProjectDB",
    "CellError",
    "CellFrozenError",
    "LineSource",
    "apply_line_update",
    "build_grid",
    "build_summary",
    "bulk_set_cells_by_line",
    "convert_original_budget",
    "data_quality_note",
    "dates_diverged",
    "drop_project_derived_line",
    "get_current_period",
    "line_health",
    "link_project",
    "redistribute_for_line",
    "unlink_project",
    "upsert_derived_line",
    "window_month_gaps",
]
