"""Accrual read queries for MCP tools (admin only).

A line is the revenue-recognition unit: its window (``recognition_window``) says when
revenue is recognised and may legitimately differ from the tracker project's dates.
Only derived (team_budget) lines copy the project dates, so only they can be "out of sync".
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.accrual.public import (
    AccrualCellDB,
    AccrualLineDB,
    AccrualLineProjectDB,
    LineSource,
    build_grid,
    build_summary,
    data_quality_note,
    dates_diverged,
    get_current_period,
    line_health,
    window_month_gaps,
)

WINDOW_NOTE = (
    "Dates are months (YYYY-MM): cells are monthly, so days never matter. "
    "recognition_window is when revenue is recognised; it can differ from the tracker "
    "project's months by design. Only team_budget lines derive it from the project. "
    "Accrual periods are yearly and closed by hand: months before open_period_start are "
    "frozen; elapsed months of the open period count as recognized but can still change."
)
_ISSUE_STATUSES = ("warning", "critical")


def _ym(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def _month(value: date | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return _ym(value.year, value.month)


def _months_in(start: date, end: date) -> set[tuple[int, int]]:
    months: set[tuple[int, int]] = set()
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.add((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


async def _open_period_start(session: AsyncSession) -> str | None:
    period = await get_current_period(session)
    return _month(period.start_date) if period else None


def _effective_rate(line: dict) -> str | None:
    if not line["currency"] or line["currency"].upper() == "EUR":
        return "1"
    return line["rate"] if line["rate"] is not None else line["period_rate"]


def _matches_search(line: dict, needle: str) -> bool:
    haystack = [line["name"], line["excel_code"] or ""]
    for project in line["projects"]:
        haystack.extend([project["code"] or "", project["name"]])
    return any(needle in value.lower() for value in haystack)


async def get_grid(
    session: AsyncSession,
    year_from: int,
    year_to: int,
    search: str | None = None,
    issues_only: bool = False,
    project_id: UUID | None = None,
) -> dict:
    """Lines whose window overlaps the span, with their monthly EUR amounts in it."""
    grid = await build_grid(session, year_from=year_from, year_to=year_to)
    cells_by_line: dict[str, list[dict]] = defaultdict(list)
    for cell in grid["cells"]:
        cells_by_line[cell["line_id"]].append(cell)

    needle = search.strip().lower() if search else ""
    lines = []
    monthly_totals: dict[str, Decimal] = defaultdict(Decimal)
    for line in grid["lines"]:
        if issues_only and line["health"]["status"] not in _ISSUE_STATUSES:
            continue
        if needle and not _matches_search(line, needle):
            continue
        if project_id and str(project_id) not in {p["id"] for p in line["projects"]}:
            continue
        cells = cells_by_line.get(line["id"], [])
        for cell in cells:
            monthly_totals[_ym(cell["year"], cell["month"])] += Decimal(cell["amount"])
        lines.append({
            "line_id": line["id"],
            "code": line["excel_code"],
            "name": line["name"],
            "source": line["source"],
            "projects": [
                {"id": p["id"], "code": p["code"], "name": p["name"], "status": p["status"]}
                for p in line["projects"]
            ],
            "recognition_window": {
                "start": _month(line["window_start"]),
                "end": _month(line["window_end"]),
            },
            "value_eur": line["value_eur"],
            "value_orig": line["value_orig"],
            "currency": line["currency"],
            "effective_rate": _effective_rate(line),
            "rate_override": line["rate"],
            "health": line["health"],
            "data_quality_note": line["data_quality_note"],
            "derived_window_out_of_sync": line["dates_diverged"],
            "months_eur": {_ym(c["year"], c["month"]): c["amount"] for c in cells},
            "frozen_months": [_ym(c["year"], c["month"]) for c in cells if c["is_frozen"]],
        })
    return {
        "year_from": year_from,
        "year_to": year_to,
        "open_period_start": await _open_period_start(session),
        "line_count": len(lines),
        "monthly_totals_eur": {k: str(v) for k, v in sorted(monthly_totals.items())},
        "lines": lines,
        "note": WINDOW_NOTE + " health compares the sum of ALL the line's cells with value_eur.",
    }


async def _line_projects(session: AsyncSession, line_ids: list[UUID]) -> dict[UUID, list]:
    rows = (
        await session.execute(
            select(AccrualLineProjectDB.line_id, ProjectDB)
            .join(ProjectDB, ProjectDB.id == AccrualLineProjectDB.project_id)
            .where(AccrualLineProjectDB.line_id.in_(line_ids))
        )
    ).all()
    by_line: dict[UUID, list] = defaultdict(list)
    for line_id, project in rows:
        by_line[line_id].append((project, None))
    return by_line


async def get_line(session: AsyncSession, line_id: UUID) -> dict | None:
    """One line with every cell (all years) and its projects' tracker dates."""
    line = await session.get(AccrualLineDB, line_id)
    if line is None:
        return None
    projects = (await _line_projects(session, [line_id])).get(line_id, [])
    cells = (
        (
            await session.execute(
                select(AccrualCellDB)
                .where(AccrualCellDB.line_id == line_id)
                .order_by(AccrualCellDB.year, AccrualCellDB.month)
            )
        )
        .scalars()
        .all()
    )
    total = sum((Decimal(c.amount) for c in cells), Decimal("0"))
    window = (
        _months_in(line.window_start, line.window_end)
        if line.window_start and line.window_end
        else set()
    )
    return {
        "line_id": str(line.id),
        "code": line.excel_code,
        "name": line.name,
        "source": line.source,
        "value_eur": str(line.value_eur),
        "value_orig": str(line.value_orig) if line.value_orig is not None else None,
        "currency": line.currency,
        "rate_override": str(line.rate) if line.rate is not None else None,
        "recognition_window": {
            "start": _month(line.window_start),
            "end": _month(line.window_end),
        },
        "projects": [
            {
                "id": str(p.id),
                "code": p.code,
                "name": p.name,
                "status": p.status,
                "tracker_start_month": _month(p.start_date),
                "tracker_end_month": _month(p.end_date),
            }
            for p, _ in projects
        ],
        "sum_cells_eur": str(total),
        "health": line_health(line.value_eur, total),
        "data_quality_note": data_quality_note(line),
        "derived_window_out_of_sync": dates_diverged(line, projects),
        "open_period_start": await _open_period_start(session),
        "cells": [
            {
                "month": _ym(c.year, c.month),
                "amount_eur": str(c.amount),
                "is_frozen": c.is_frozen,
                "is_manual_override": c.is_manual_override,
                "source": c.source,
                "outside_window": (c.year, c.month) not in window,
            }
            for c in cells
        ],
        "note": WINDOW_NOTE + " Frozen cells sit in closed periods and cannot be changed.",
    }


def _overlaps_year(line: AccrualLineDB, year: int) -> bool:
    if line.window_start is None or line.window_end is None:
        return True
    return line.window_start <= date(year, 12, 31) and line.window_end >= date(year, 1, 1)


def _gap_detail(line: AccrualLineDB, health: dict, total: Decimal) -> str:
    direction = "under" if total < Decimal(line.value_eur) else "over"
    detail = (
        f"cells sum €{total:,.2f} vs value €{Decimal(line.value_eur):,.2f} "
        f"({direction} by {health['diff_pct']}%)"
    )
    if line.source == LineSource.EXCEL.value:
        detail += "; Excel forecast — may simply not be fully scheduled yet"
    return detail


def _shift(months: int, edge: str) -> str | None:
    if months == 0:
        return None
    unit = "month" if abs(months) == 1 else "months"
    return f"{edge}s {abs(months)} {unit} {'later' if months > 0 else 'earlier'}"


def _out_of_sync_detail(line: AccrualLineDB, project: ProjectDB) -> str:
    window = f"{_month(line.window_start)} → {_month(line.window_end)}"
    tracker = f"{_month(project.start_date)} → {_month(project.end_date)}"
    detail = f"team_budget window {window} vs project {project.code or project.name} {tracker}"
    gaps = window_month_gaps(line, project)
    if gaps is None:
        return detail
    shifts = [s for s in (_shift(gaps[0], "start"), _shift(gaps[1], "end")) if s]
    return f"{detail}: the line {' and '.join(shifts)} than the project"


def _line_issues(
    line: AccrualLineDB, projects: list, cells: list[AccrualCellDB]
) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    total = sum((Decimal(c.amount) for c in cells), Decimal("0"))
    health = line_health(line.value_eur, total)
    if health["status"] in _ISSUE_STATUSES:
        issues.append(("scheduling_gap", _gap_detail(line, health, total)))
    if dates_diverged(line, projects):
        issues.append(("derived_window_out_of_sync", _out_of_sync_detail(line, projects[0][0])))
    if not projects:
        issues.append(("unlinked_line", "not linked to any project"))
    if line.window_start is None or line.window_end is None:
        issues.append(("undated_line", "no recognition window; invisible in the grid"))
    else:
        window = _months_in(line.window_start, line.window_end)
        outside = sorted(_ym(c.year, c.month) for c in cells if (c.year, c.month) not in window)
        if outside:
            issues.append((
                "cells_outside_window",
                f"{len(outside)} cell(s) outside the window, still counted in totals: "
                + ", ".join(outside[:12]),
            ))
    note = data_quality_note(line)
    if note:
        issues.append(("data_quality_note", note))
    return issues


async def find_inconsistencies(session: AsyncSession, year: int | None = None) -> dict:
    """Every line problem worth reviewing, grouped by kind."""
    lines = list((await session.execute(select(AccrualLineDB))).scalars().all())
    if year is not None:
        lines = [line for line in lines if _overlaps_year(line, year)]
    line_ids = [line.id for line in lines]
    projects_by_line = await _line_projects(session, line_ids) if line_ids else {}
    cells_by_line: dict[UUID, list[AccrualCellDB]] = defaultdict(list)
    if line_ids:
        cells = (
            await session.execute(select(AccrualCellDB).where(AccrualCellDB.line_id.in_(line_ids)))
        ).scalars()
        for cell in cells:
            cells_by_line[cell.line_id].append(cell)

    grouped: dict[str, list[dict]] = defaultdict(list)
    for line in lines:
        for kind, detail in _line_issues(
            line, projects_by_line.get(line.id, []), cells_by_line.get(line.id, [])
        ):
            grouped[kind].append({
                "line_id": str(line.id),
                "code": line.excel_code,
                "name": line.name,
                "source": line.source,
                "detail": detail,
            })
    return {
        "year": year,
        "lines_checked": len(lines),
        "counts": {kind: len(items) for kind, items in grouped.items()},
        "issues": dict(grouped),
        "note": (
            WINDOW_NOTE + " A recognition window that differs from tracker dates is NOT an "
            "issue on excel/manual lines and is not reported."
        ),
    }


async def get_summary(session: AsyncSession, year: int) -> dict:
    summary = await build_summary(session, year=year, today=date.today())
    return {**summary.model_dump(), "open_period_start": await _open_period_start(session)}
