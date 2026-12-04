"""Tests for the Accrual MCP read tools, command handler and summaries."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.program import ProgramDB
from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.modules.accrual.models.accrual_period import AccrualPeriodDB
from app.modules.accrual.public import (
    AccrualCellDB,
    AccrualLineDB,
    AccrualLineProjectDB,
    LineSource,
)
from mcp_server.data.base import McpUserContext, override_mcp_user, override_session
from mcp_server.handlers.accrual import execute
from mcp_server.server import create_mcp_server
from mcp_server.services.summary import generate_summary


async def _line(
    session: AsyncSession,
    *,
    name: str,
    source: LineSource = LineSource.EXCEL,
    value: str = "1200",
    window: tuple[date, date] | None = (date(2026, 1, 1), date(2026, 12, 31)),
    cells: dict[tuple[int, int], str] | None = None,
    projects: list[ProjectDB] | None = None,
    code: str | None = None,
) -> AccrualLineDB:
    line = AccrualLineDB(
        name=name,
        source=source.value,
        excel_code=code,
        value_eur=Decimal(value),
        window_start=window[0] if window else None,
        window_end=window[1] if window else None,
    )
    session.add(line)
    await session.flush()
    for project in projects or []:
        session.add(AccrualLineProjectDB(line_id=line.id, project_id=project.id))
    for (year, month), amount in (cells or {}).items():
        session.add(
            AccrualCellDB(
                line_id=line.id, year=year, month=month, amount=Decimal(amount), source="excel"
            )
        )
    await session.flush()
    return line


def _months(year: int, amount: str) -> dict[tuple[int, int], str]:
    return {(year, m): amount for m in range(1, 13)}


@pytest_asyncio.fixture
async def seed(db_session: AsyncSession) -> dict:
    program = ProgramDB(name="Mangroves")
    db_session.add(program)
    await db_session.flush()
    project = ProjectDB(
        name="Mangrove Watch",
        code="GMW.1",
        status="live",
        program_id=program.id,
        start_date=date(2025, 6, 1),
        end_date=date(2027, 3, 31),
    )
    db_session.add(project)
    await db_session.flush()
    excel = await _line(
        db_session,
        name="GMW contract",
        code="GMW.1.A",
        cells=_months(2026, "100"),
        projects=[project],
    )
    derived = await _line(
        db_session,
        name="GMW team budget",
        source=LineSource.TEAM_BUDGET,
        cells=_months(2026, "100"),
        projects=[project],
    )
    gap = await _line(db_session, name="Unscheduled", value="5000", cells={(2026, 1): "100"})
    await db_session.commit()
    return {"project": project, "excel": excel, "derived": derived, "gap": gap}


async def _call(db_session: AsyncSession, name: str, args: dict) -> dict:
    server = create_mcp_server()
    async with override_session(db_session):
        result = await server.call_tool(name, args)
    return json.loads(result[0][0].text)


@pytest.mark.asyncio
async def test_grid_filters_by_project_and_shows_months(db_session, seed) -> None:
    data = await _call(
        db_session,
        "accrual_get_grid",
        {"year_from": 2026, "year_to": 2026, "project_id": str(seed["project"].id)},
    )
    assert {line["name"] for line in data["lines"]} == {"GMW contract", "GMW team budget"}
    line = next(line for line in data["lines"] if line["name"] == "GMW contract")
    assert line["months_eur"]["2026-03"] == "100.00"
    assert line["effective_rate"] == "1"
    assert data["monthly_totals_eur"]["2026-01"] == "200.00"


@pytest.mark.asyncio
async def test_grid_search_matches_project_code(db_session, seed) -> None:
    data = await _call(
        db_session, "accrual_get_grid", {"year_from": 2026, "year_to": 2026, "search": "gmw.1"}
    )
    assert data["line_count"] == 2


@pytest.mark.asyncio
async def test_grid_rejects_wide_ranges(db_session, seed) -> None:
    with pytest.raises(ToolError, match="At most 5 years"):
        await _call(db_session, "accrual_get_grid", {"year_from": 2020, "year_to": 2030})


@pytest.mark.asyncio
async def test_get_line_shows_window_and_tracker_dates_side_by_side(db_session, seed) -> None:
    data = await _call(db_session, "accrual_get_line", {"line_id": str(seed["excel"].id)})
    assert data["recognition_window"] == {"start": "2026-01", "end": "2026-12"}
    project = data["projects"][0]
    assert (project["tracker_start_month"], project["tracker_end_month"]) == (
        "2025-06",
        "2027-03",
    )
    assert data["derived_window_out_of_sync"] is False
    assert len(data["cells"]) == 12
    assert data["sum_cells_eur"] == "1200.00"


@pytest.mark.asyncio
async def test_inconsistencies_only_flag_derived_window_divergence(db_session, seed) -> None:
    data = await _call(db_session, "accrual_find_inconsistencies", {"year": 2026})
    out_of_sync = [i["name"] for i in data["issues"]["derived_window_out_of_sync"]]
    # Both lines differ from the project's dates; only the derived one is an issue.
    assert out_of_sync == ["GMW team budget"]
    assert [i["name"] for i in data["issues"]["scheduling_gap"]] == ["Unscheduled"]
    assert "not be fully scheduled" in data["issues"]["scheduling_gap"][0]["detail"]
    assert {i["name"] for i in data["issues"]["unlinked_line"]} == {"Unscheduled"}


@pytest.mark.asyncio
async def test_inconsistencies_report_cells_outside_window(db_session, seed) -> None:
    db_session.add(
        AccrualCellDB(
            line_id=seed["excel"].id, year=2027, month=2, amount=Decimal("50"), source="manual"
        )
    )
    await db_session.commit()
    data = await _call(db_session, "accrual_find_inconsistencies", {})
    [issue] = data["issues"]["cells_outside_window"]
    assert issue["name"] == "GMW contract"
    assert "2027-02" in issue["detail"]


@pytest.mark.asyncio
async def test_tools_are_admin_only(db_session, seed) -> None:
    manager = McpUserContext(
        user_id="00000000-0000-0000-0000-000000000009",
        email="pm@example.com",
        roles=["manager"],
        permissions=["accrual:view", "accrual:manage"],
    )
    async with override_mcp_user(manager):
        with pytest.raises(ToolError, match="Permission denied"):
            await _call(db_session, "accrual_find_inconsistencies", {})


async def _cells(session: AsyncSession, line: AccrualLineDB) -> dict[str, Decimal]:
    rows = await session.execute(
        select(AccrualCellDB.year, AccrualCellDB.month, AccrualCellDB.amount).where(
            AccrualCellDB.line_id == line.id
        )
    )
    return {f"{y}-{m:02d}": a for y, m, a in rows.all()}


@pytest.mark.asyncio
async def test_move_line_moves_the_money(db_session, seed) -> None:
    line = seed["excel"]
    await execute(
        "move_line",
        str(line.id),
        {"window_start": "2026-07-01", "window_end": "2026-12-31"},
        seed["project"].id,
        db_session,
    )
    cells = await _cells(db_session, line)
    assert sorted(cells) == [f"2026-{m:02d}" for m in range(7, 13)]
    assert sum(cells.values()) == Decimal("1200.00")


@pytest.mark.asyncio
async def test_set_cells_is_all_or_nothing_with_frozen_month(db_session, seed) -> None:
    line = seed["excel"]
    frozen = (
        await db_session.execute(
            select(AccrualCellDB).where(
                AccrualCellDB.line_id == line.id, AccrualCellDB.month == 2
            )
        )
    ).scalar_one()
    frozen.is_frozen = True
    frozen.frozen_at = datetime.now(UTC)
    frozen.frozen_eur_amount = frozen.amount
    await db_session.commit()

    with pytest.raises(ValueError, match="frozen"):
        await execute(
            "set_cells",
            str(line.id),
            {"cells": {"2026-01": "0", "2026-02": "300"}},
            seed["project"].id,
            db_session,
        )
    cells = await _cells(db_session, line)
    assert cells["2026-01"] == Decimal("100.00")


@pytest.mark.asyncio
async def test_set_cells_moves_money_between_months(db_session, seed) -> None:
    line = seed["excel"]
    result = await execute(
        "set_cells",
        str(line.id),
        {"cells": {"2026-01": "0", "2026-02": "200"}},
        seed["project"].id,
        db_session,
    )
    assert result["months_set"] == 2
    cells = await _cells(db_session, line)
    assert (cells["2026-01"], cells["2026-02"]) == (Decimal("0.00"), Decimal("200.00"))


@pytest.mark.asyncio
async def test_unlink_then_link_project(db_session, seed) -> None:
    line, project = seed["excel"], seed["project"]
    payload = {"project_id": str(project.id)}
    await execute("unlink_project", str(line.id), payload, project.id, db_session)
    with pytest.raises(ValueError, match="not linked"):
        await execute("unlink_project", str(line.id), payload, project.id, db_session)
    await execute("link_project", str(line.id), payload, project.id, db_session)
    links = await db_session.scalar(
        select(AccrualLineProjectDB.project_id).where(AccrualLineProjectDB.line_id == line.id)
    )
    assert links == project.id


@pytest.mark.asyncio
async def test_update_line_changes_value(db_session, seed) -> None:
    line = seed["gap"]
    result = await execute(
        "update_line", str(line.id), {"value_eur": "100"}, seed["project"].id, db_session
    )
    assert Decimal(result["value_eur"]) == Decimal("100")


@pytest.mark.asyncio
async def test_summaries_show_before_and_after(db_session, seed) -> None:
    line = seed["excel"]
    move = await generate_summary(
        db_session,
        "accrual",
        "move_line",
        str(line.id),
        {"window_start": "2026-07-01", "window_end": "2026-12-31"},
    )
    assert "**GMW contract** (GMW.1.A)" in move
    assert "from 2026-01 → 2026-12 to 2026-07 → 2026-12" in move
    cells = await generate_summary(
        db_session, "accrual", "set_cells", str(line.id), {"cells": {"2026-03": "250"}}
    )
    assert "2026-03 €100.00 → €250.00" in cells


@pytest.mark.asyncio
async def test_out_of_sync_detail_counts_months(db_session, seed) -> None:
    data = await _call(db_session, "accrual_find_inconsistencies", {"year": 2026})
    [issue] = data["issues"]["derived_window_out_of_sync"]
    # Window 2026-01 → 2026-12 vs project 2025-06 → 2027-03.
    assert "2026-01 → 2026-12 vs project GMW.1 2025-06 → 2027-03" in issue["detail"]
    assert "starts 7 months later and ends 3 months earlier" in issue["detail"]


async def _open_period(session: AsyncSession, start: date) -> None:
    session.add(AccrualPeriodDB(start_date=start, status="open"))
    await session.commit()


async def _queue(db_session: AsyncSession, tool: str, args: dict) -> dict:
    """Call a write tool as a real admin user (the command queue stores requested_by)."""
    admin = UserDB(email="ceo@example.com", first_name="Ce", last_name="O", active=True)
    db_session.add(admin)
    await db_session.commit()
    ctx = McpUserContext(user_id=str(admin.id), email=admin.email, permissions=["*"])
    server = create_mcp_server()
    async with override_mcp_user(ctx), override_session(db_session):
        result = await server.call_tool(tool, args)
    return json.loads(result[0][0].text)


@pytest.mark.asyncio
async def test_set_cells_warns_about_elapsed_open_months(db_session, seed) -> None:
    today = date.today()
    await _open_period(db_session, date(today.year, 1, 1))
    elapsed = f"{today.year}-01"
    upcoming = f"{today.year + 1}-01"
    reply = await _queue(
        db_session,
        "accrual_set_cells",
        {"line_id": str(seed["gap"].id), "amounts_eur": {elapsed: 10, upcoming: 5}},
    )
    if today.month == 1:
        assert "warnings" not in reply
        return
    [warning] = reply["warnings"]
    assert elapsed in warning
    assert upcoming not in warning
    assert "Explain every warning" in reply["message"]
    assert "⚠ Changes months already elapsed" in reply["summary"]


@pytest.mark.asyncio
async def test_link_project_has_no_warning(db_session, seed) -> None:
    await _open_period(db_session, date(date.today().year, 1, 1))
    reply = await _queue(
        db_session,
        "accrual_link_project",
        {"line_id": str(seed["gap"].id), "project_id": str(seed["project"].id)},
    )
    assert reply["status"] == "queued"
    assert "warnings" not in reply
