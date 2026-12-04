"""Accrual MCP read tools (admin only): revenue recognition by line and month."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from app.core.permissions import Action
from mcp_server.auth.permissions import mcp_requires
from mcp_server.data import accrual as accrual_data
from mcp_server.data.base import get_read_session
from mcp_server.tools._annotations import READ_ONLY
from mcp_server.tools._shared import to_json
from mcp_server.tools.capacity import _parse_uuid

MAX_YEAR_SPAN = 5


def _check_years(year_from: int, year_to: int) -> None:
    if year_to < year_from:
        raise ToolError("year_to must be >= year_from.")
    if year_to - year_from >= MAX_YEAR_SPAN:
        raise ToolError(f"At most {MAX_YEAR_SPAN} years per call; split the range.")


@mcp_requires(Action.ALL)
async def accrual_get_grid(
    year_from: int,
    year_to: int,
    search: str | None = None,
    issues_only: bool = False,
    project_id: str | None = None,
) -> str:
    """Accrual grid: revenue-recognition lines with their monthly EUR amounts. Admin only.

    A line is the unit of revenue recognition (usually one contract or budget line),
    linked to 0..N tracker projects. Returns the lines whose recognition window overlaps
    the years, each with: line_id, code, name, source (excel | team_budget | manual),
    projects (id, code, name, status), recognition_window, value_eur, value_orig,
    currency, effective_rate, health (Σ all cells vs value_eur: ok | warning >5% |
    critical >20% | no_data), months_eur ({"YYYY-MM": amount}) and frozen_months.
    Also monthly_totals_eur and open_period_start. All dates are months (YYYY-MM).

    Accrual periods are yearly and closed by hand: months before open_period_start are
    frozen. Elapsed months of the open period count as recognized in the dashboard but
    are NOT frozen, so write tools can still change them.

    The recognition window can differ from the tracker project's dates by design; for
    project data (budget, dates, invoices) use the tracker_* tools with the project ids.

    Args:
        year_from: First year.
        year_to: Last year (at most 5 years per call).
        search: Case-insensitive match on line code/name or linked project code/name.
        issues_only: Only lines whose health is warning or critical.
        project_id: Only lines linked to this project UUID.
    """
    _check_years(year_from, year_to)
    pid = _parse_uuid(project_id, "project_id")
    async with get_read_session() as session:
        return to_json(
            await accrual_data.get_grid(session, year_from, year_to, search, issues_only, pid)
        )


@mcp_requires(Action.ALL)
async def accrual_get_line(line_id: str) -> str:
    """One accrual line in full: every monthly cell across all years. Admin only.

    Returns the line's value, currency, rate override, recognition_window, linked
    projects with their tracker_start_month / tracker_end_month (shown side by side; they
    do not have to match the window), sum_cells_eur, health, and cells with month,
    amount_eur, is_frozen (closed period, immutable), is_manual_override, source and
    outside_window (a cell outside the window is still counted in totals).

    Args:
        line_id: Line UUID (from accrual_get_grid or accrual_find_inconsistencies).
    """
    uid = _parse_uuid(line_id, "line_id")
    async with get_read_session() as session:
        line = await accrual_data.get_line(session, uid)
    if line is None:
        raise ToolError(f"Accrual line {line_id} not found.")
    return to_json(line)


@mcp_requires(Action.ALL)
async def accrual_find_inconsistencies(year: int | None = None) -> str:
    """Accrual lines worth reviewing, grouped by kind. Admin only.

    Kinds:
    - scheduling_gap: Σ cells differs from value_eur by more than 5%. On excel lines
      this is often a forecast not fully scheduled yet rather than an error.
    - derived_window_out_of_sync: a team_budget line (derived from one project) whose
      window no longer covers the same months as the project (compared by month; the
      detail says how many months each edge is off).
    - unlinked_line: no project linked.
    - undated_line: no recognition window (invisible in the grid).
    - cells_outside_window: cells outside the window, still counted in every total.
    - data_quality_note: provenance warning (e.g. original amount cleared).

    A window that differs from tracker dates on excel/manual lines is by design and is
    never reported. Cross-check with tracker_* tools before proposing a fix.

    Args:
        year: Only lines whose window overlaps this year (undated lines always included).
    """
    async with get_read_session() as session:
        return to_json(await accrual_data.find_inconsistencies(session, year))


@mcp_requires(Action.ALL)
async def accrual_get_summary(year: int) -> str:
    """Accrual dashboard for a year: KPIs and recognised vs forecast by month. Admin only.

    Returns kpis (recognized_ytd_eur, full_year_eur, recognized_quarter_eur,
    contracted_total_eur, backlog_eur, plan_recognized_pct, yoy_pct...), months (amount
    and status recognized | forecast, plus the prior-year amount) and open_period_start.
    "recognized" means elapsed (or in a closed period), not frozen: only months before
    open_period_start are frozen.

    Args:
        year: Calendar year.
    """
    async with get_read_session() as session:
        return to_json(await accrual_data.get_summary(session, year))


def register_accrual_tools(server: FastMCP) -> None:
    """Register the Accrual read tools on the given MCP server instance."""
    for tool in (
        accrual_get_grid,
        accrual_get_line,
        accrual_find_inconsistencies,
        accrual_get_summary,
    ):
        server.tool(annotations=READ_ONLY)(tool)
