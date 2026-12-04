"""Accrual write MCP tools (admin only) — queue commands for human approval.

None of these touch frozen cells (closed periods): moving recognised revenue is a
data-repair operation reserved for the web UI. Elapsed months of the open period are
not frozen; when a command changes them its reply carries a warning to relay.
"""

from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from app.core.permissions import Action
from mcp_server.auth.permissions import mcp_requires
from mcp_server.tools._annotations import DESTRUCTIVE, WRITE
from mcp_server.tools._shared import enqueue_command
from mcp_server.tools.capacity import _parse_uuid

MAX_CELLS = 120
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def _parse_month(value: str, name: str) -> tuple[int, int]:
    match = _MONTH.match(value or "")
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise ToolError(f"Invalid {name}: {value!r}. Use YYYY-MM.")
    return int(match.group(1)), int(match.group(2))


def _parse_amount(value: float | str, name: str, *, positive: bool = False) -> str:
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ToolError(f"Invalid {name}: {value!r}.") from exc
    if amount < 0 or (positive and amount == 0) or not amount.is_finite():
        raise ToolError(f"{name} must be {'greater than' if positive else 'at least'} 0.")
    return str(amount.quantize(Decimal("0.0001")))


@mcp_requires(Action.ALL)
async def accrual_move_line(line_id: str, window_start: str, window_end: str) -> str:
    """Move an accrual line's recognition window (when its revenue is recognised).

    On execution, cells outside the new window are deleted and the line's value_eur is
    spread evenly over the new window's months (manual monthly overrides inside the
    window are kept). Fails if a frozen cell (closed period) would fall outside the new
    window. The window may differ from the project's tracker dates.

    Args:
        line_id: Line UUID.
        window_start: First month, YYYY-MM.
        window_end: Last month, YYYY-MM.

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    start = date(*_parse_month(window_start, "window_start"), 1)
    end_year, end_month = _parse_month(window_end, "window_end")
    end = date(end_year, end_month, calendar.monthrange(end_year, end_month)[1])
    if end < start:
        raise ToolError("window_end must be on or after window_start.")
    return await enqueue_command(
        "accrual",
        "move_line",
        target=line_id,
        payload={"window_start": start.isoformat(), "window_end": end.isoformat()},
    )


@mcp_requires(Action.ALL)
async def accrual_set_cells(line_id: str, amounts_eur: dict[str, float]) -> str:
    """Set an accrual line's EUR amount for specific months, all or nothing.

    Each month becomes a manual override (a later redistribution keeps it unless
    forced). Months not listed are untouched, so to move money between months set both
    the month it leaves and the month it lands in. Frozen months (closed periods) are
    rejected at execution and nothing is written.

    Args:
        line_id: Line UUID.
        amounts_eur: {"YYYY-MM": amount_in_eur}, up to 120 months. 0 empties a month.

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    if not amounts_eur:
        raise ToolError("amounts_eur is empty.")
    if len(amounts_eur) > MAX_CELLS:
        raise ToolError(f"At most {MAX_CELLS} months per call.")
    cells = {}
    for month, amount in sorted(amounts_eur.items()):
        _parse_month(month, "month")
        cells[month] = _parse_amount(amount, f"amount for {month}")
    return await enqueue_command("accrual", "set_cells", target=line_id, payload={"cells": cells})


@mcp_requires(Action.ALL)
async def accrual_redistribute_line(line_id: str, force: bool = False) -> str:
    """Spread an accrual line's value_eur evenly across the open months of its window.

    Frozen months keep their amounts and are subtracted from the pool. Manual overrides
    are kept (and subtracted) unless force=True, which overwrites them too.

    Args:
        line_id: Line UUID.
        force: Also overwrite manual monthly overrides.

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    return await enqueue_command(
        "accrual", "redistribute_line", target=line_id, payload={"force": force}
    )


@mcp_requires(Action.ALL)
async def accrual_update_line(
    line_id: str,
    name: str | None = None,
    value_eur: float | None = None,
    value_orig: float | None = None,
    rate: float | None = None,
    clear_rate: bool = False,
) -> str:
    """Correct an accrual line's name, value or FX rate. Only the fields given change.

    Setting rate (units of the line currency per 1 EUR) or clear_rate=True recomputes
    value_eur from value_orig and redistributes the open months. Changing value_eur
    alone does NOT move monthly cells: follow with accrual_redistribute_line or
    accrual_set_cells if the months must follow.

    Args:
        line_id: Line UUID.
        name: New line name.
        value_eur: New EUR value of the line.
        value_orig: New amount in the line's original currency.
        rate: FX override, greater than 0.
        clear_rate: Drop the FX override and use the period rate.

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    if rate is not None and clear_rate:
        raise ToolError("Pass either rate or clear_rate, not both.")
    payload: dict = {}
    if name is not None:
        if not name.strip() or len(name) > 255:
            raise ToolError("name must be 1-255 characters.")
        payload["name"] = name.strip()
    if value_eur is not None:
        payload["value_eur"] = _parse_amount(value_eur, "value_eur")
    if value_orig is not None:
        payload["value_orig"] = _parse_amount(value_orig, "value_orig")
    if rate is not None:
        payload["rate"] = _parse_amount(rate, "rate", positive=True)
    if clear_rate:
        payload["rate"] = None
    if not payload:
        raise ToolError("Nothing to update.")
    return await enqueue_command("accrual", "update_line", target=line_id, payload=payload)


@mcp_requires(Action.ALL)
async def accrual_link_project(line_id: str, project_id: str) -> str:
    """Link a tracker project to an accrual line (a line can have several projects).

    Args:
        line_id: Line UUID.
        project_id: Project UUID (from tracker_get_projects).

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    _parse_uuid(project_id, "project_id")
    return await enqueue_command(
        "accrual", "link_project", target=line_id, payload={"project_id": project_id}
    )


@mcp_requires(Action.ALL)
async def accrual_unlink_project(line_id: str, project_id: str) -> str:
    """Remove the link between a tracker project and an accrual line. Cells are kept.

    Args:
        line_id: Line UUID.
        project_id: Project UUID.

    Queued, NOT executed: present the returned summary (and explain any warnings, e.g.
    months already elapsed in the open period) to the user and call
    approve_command(command_id) only after they explicitly confirm.
    """
    _parse_uuid(line_id, "line_id")
    _parse_uuid(project_id, "project_id")
    return await enqueue_command(
        "accrual", "unlink_project", target=line_id, payload={"project_id": project_id}
    )


def register_accrual_write_tools(server: FastMCP) -> None:
    """Register the Accrual write tools on the given MCP server instance."""
    for tool in (
        accrual_move_line,
        accrual_set_cells,
        accrual_redistribute_line,
        accrual_update_line,
        accrual_link_project,
    ):
        server.tool(annotations=WRITE)(tool)
    server.tool(annotations=DESTRUCTIVE)(accrual_unlink_project)
