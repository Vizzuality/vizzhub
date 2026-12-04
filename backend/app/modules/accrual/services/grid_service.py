"""Accrual grid read model: lines with their projects, health and cells for a year span.

Line health compares Σcells with ``value_eur`` in EUR. For Excel lines the cells are the
CEO's monthly forecast, so a gap means "not fully scheduled" rather than an error. A
line's window is its revenue-recognition window: it may legitimately differ from the
tracker project's dates, and only derived (team_budget) lines are expected to match.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.core.services.exchange_rate_service import currency_to_code
from app.core.sql_helpers import user_display_name_expr
from app.modules.accrual.models.accrual_cell import AccrualCellDB
from app.modules.accrual.models.accrual_line import AccrualLineDB, LineSource
from app.modules.accrual.models.accrual_line_project import AccrualLineProjectDB
from app.modules.accrual.services import period_service

# Health thresholds (diff_pct).
_HEALTH_WARNING_THRESHOLD = Decimal("5")
_HEALTH_CRITICAL_THRESHOLD = Decimal("20")

# Upper bound on the grid's year span — caps the user-controlled range() so a
# request like year_from=0&year_to=999999 can't build a giant months list (DoS).
MAX_GRID_YEAR_SPAN = 50


def _diff_eur_pct(
    budget: Decimal | None, sum_cells: Decimal
) -> tuple[Decimal | None, Decimal | None]:
    if budget is None or budget == 0:
        return None, None
    diff_eur = (sum_cells - budget).quantize(Decimal("0.01"))
    diff_pct = (abs(diff_eur) / budget * Decimal("100")).quantize(Decimal("0.01"))
    return diff_eur, diff_pct


def serialize_cell(cell: AccrualCellDB) -> dict:
    """Cells are EUR-only, so ``amount`` IS the EUR figure. Frozen cells expose
    ``frozen_eur_amount`` as the immutable snapshot captured at period close."""
    return {
        "id": str(cell.id),
        "line_id": str(cell.line_id),
        "year": cell.year,
        "month": cell.month,
        "amount": str(cell.amount),
        "is_manual_override": cell.is_manual_override,
        "is_frozen": cell.is_frozen,
        "frozen_at": cell.frozen_at.isoformat() if cell.frozen_at else None,
        "frozen_eur_amount": (
            str(cell.frozen_eur_amount) if cell.frozen_eur_amount is not None else None
        ),
        "eur_amount": str(cell.amount),
        "source": cell.source,
        "updated_at": cell.updated_at.isoformat(),
    }


def line_health(value_eur: Decimal | None, sum_cells: Decimal) -> dict:
    """A line's health = how close its scheduled cells are to its declared value.

    For Excel lines the cells are the CEO's verbatim monthly forecast and
    ``value_eur`` is the contract/total — a gap is a real "not fully scheduled"
    signal, not an error. Compared in the SAME currency (both EUR, same source),
    so there is no FX contamination.
    """
    diff_eur, diff_pct = _diff_eur_pct(value_eur, sum_cells)
    if value_eur is None or value_eur == 0:
        status_str = "no_data"
    elif diff_pct is not None and diff_pct > _HEALTH_CRITICAL_THRESHOLD:
        status_str = "critical"
    elif diff_pct is not None and diff_pct > _HEALTH_WARNING_THRESHOLD:
        status_str = "warning"
    else:
        status_str = "ok"
    return {
        "status": status_str,
        "diff_eur": str(diff_eur) if diff_eur is not None else None,
        "diff_pct": float(diff_pct) if diff_pct is not None else None,
    }


def data_quality_note(line: AccrualLineDB) -> str | None:
    """Flag a foreign-currency Excel line missing its original amount.

    A non-EUR Excel line should carry the original-currency amount it was billed
    in. When it does not, the source mis-recorded the amount/rate (e.g. a USD
    rate on a GBP contract) and the provenance was cleared. The EUR figure stays
    authoritative — this note explains the blank original column.
    """
    if (
        line.source == LineSource.EXCEL
        and line.currency not in (None, "EUR")
        and line.value_orig is None
    ):
        return (
            "Original amount unreliable: the source recorded a wrong currency or "
            "rate, so it was cleared. The EUR figure is authoritative."
        )
    return None


def serialize_line_project(project: ProjectDB, pm_name: str | None) -> dict:
    return {
        "id": str(project.id),
        "code": project.code,
        "name": project.name,
        "status": project.status,
        "project_manager_id": (
            str(project.project_manager_id) if project.project_manager_id else None
        ),
        "project_manager_name": pm_name,
    }


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def window_month_gaps(line: AccrualLineDB, project: ProjectDB) -> tuple[int, int] | None:
    """(start, end) offsets in whole months of the line's window vs the project's dates;
    positive = the line starts/ends later. Cells are monthly, so days never matter.
    None when either side is undated."""
    dates = (line.window_start, line.window_end, project.start_date, project.end_date)
    if any(d is None for d in dates):
        return None
    return (
        _month_index(line.window_start) - _month_index(project.start_date),
        _month_index(line.window_end) - _month_index(project.end_date),
    )


def dates_diverged(line: AccrualLineDB, projects: list[tuple[ProjectDB, str | None]]) -> bool:
    """True when a single-project DERIVED (team_budget) line's window no longer covers
    the same months as the project's contract dates (R6). Only team_budget lines derive
    from project dates; Excel lines set their window from the Excel month span (so a
    difference there is by design, not a divergence) and unlinked / multi-project
    lines have no single contract to compare against. Compared by month: cells are
    monthly, so 2030-09-01 vs 2030-09-30 is the same window."""
    if line.source != LineSource.TEAM_BUDGET.value or len(projects) != 1:
        return False
    project = projects[0][0]
    gaps = window_month_gaps(line, project)
    if gaps is None:
        return line.window_start != project.start_date or line.window_end != project.end_date
    return gaps != (0, 0)


async def _period_rates_for_lines(
    db: AsyncSession, lines: list[AccrualLineDB]
) -> dict[UUID, str | None]:
    """line_id -> resolved period rate string (or None). Resolves once per distinct
    (currency-code, window-start month) so the grid does not issue N lookups."""
    cache: dict[tuple[str, int, int], Decimal | None] = {}
    out: dict[UUID, str | None] = {}
    for line in lines:
        if not line.currency or line.window_start is None:
            out[line.id] = None
            continue
        code = currency_to_code(line.currency)
        if code == "EUR":
            out[line.id] = None
            continue
        key = (code, line.window_start.year, line.window_start.month)
        if key not in cache:
            cache[key] = await period_service.resolve_rate(db, code=code, as_of=line.window_start)
        resolved = cache[key]
        out[line.id] = str(resolved) if resolved is not None else None
    return out


def _serialize_grid_line(
    line: AccrualLineDB,
    projects: list[tuple[ProjectDB, str | None]],
    *,
    sum_cells: Decimal,
    period_rate: str | None,
) -> dict:
    return {
        "id": str(line.id),
        "name": line.name,
        "source": line.source,
        "excel_code": line.excel_code,
        "value_eur": str(line.value_eur),
        "value_orig": str(line.value_orig) if line.value_orig is not None else None,
        "currency": line.currency,
        "rate": str(line.rate) if line.rate is not None else None,
        "period_rate": period_rate,
        "window_start": line.window_start.isoformat() if line.window_start else None,
        "window_end": line.window_end.isoformat() if line.window_end else None,
        "created_at": line.created_at.isoformat(),
        "projects": [serialize_line_project(p, pm_name) for p, pm_name in projects],
        "health": line_health(line.value_eur, sum_cells),
        "data_quality_note": data_quality_note(line),
        "dates_diverged": dates_diverged(line, projects),
    }


def _line_passes_filters(
    linked: list[tuple[ProjectDB, str | None]],
    source: str,
    *,
    status: str | None,
    project_manager_id: UUID | None,
    source_filter: str | None,
) -> bool:
    """A line passes when every active filter matches. status/pm match any linked
    project (so unlinked lines drop out once either is set)."""
    if status is not None and not any(p.status == status for p, _ in linked):
        return False
    if project_manager_id is not None and not any(
        p.project_manager_id == project_manager_id for p, _ in linked
    ):
        return False
    return source_filter is None or source == source_filter


def _compute_bounds(lines: list[AccrualLineDB]) -> dict | None:
    """Min/max window year across the given lines, or None when none are dated."""
    bounds_min = min(
        (line.window_start.year for line in lines if line.window_start is not None),
        default=None,
    )
    bounds_max = max(
        (line.window_end.year for line in lines if line.window_end is not None),
        default=None,
    )
    if bounds_min is None or bounds_max is None:
        return None
    return {"min_year": bounds_min, "max_year": bounds_max}


def _window_overlaps_years(line: AccrualLineDB, year_from: int, year_to: int) -> bool:
    """True when the line's window intersects [year_from, year_to]. Undated → excluded."""
    if line.window_start is None or line.window_end is None:
        return False
    return line.window_start <= date(year_to, 12, 31) and line.window_end >= date(year_from, 1, 1)


async def build_grid(
    db: AsyncSession,
    *,
    year_from: int,
    year_to: int,
    status: str | None = None,
    currency: str | None = None,
    project_manager_id: UUID | None = None,
    source: str | None = None,
) -> dict:
    """The accrual grid payload (lines, cells, months, bounds, available_currencies).

    Shared by the REST grid, its XLSX export and the MCP tools. The caller validates
    the year span; ``months`` is clamped to ``MAX_GRID_YEAR_SPAN`` regardless.
    """
    pm = aliased(UserDB)
    lines = list((await db.execute(select(AccrualLineDB))).scalars().all())

    # line_id -> [(project, pm_name)]
    lp_rows = (
        await db.execute(
            select(AccrualLineProjectDB.line_id, ProjectDB, user_display_name_expr(pm).label("pm"))
            .join(ProjectDB, ProjectDB.id == AccrualLineProjectDB.project_id)
            .outerjoin(pm, ProjectDB.project_manager_id == pm.id)
        )
    ).all()
    projects_by_line: dict[UUID, list[tuple[ProjectDB, str | None]]] = {}
    for line_id, project, pm_name in lp_rows:
        projects_by_line.setdefault(line_id, []).append((project, pm_name))

    filtered = [
        line
        for line in lines
        if _line_passes_filters(
            projects_by_line.get(line.id, []),
            line.source,
            status=status,
            project_manager_id=project_manager_id,
            source_filter=source,
        )
    ]

    # bounds + available currencies reflect the status/pm/source set, BEFORE the
    # year/currency narrowing — they drive the toolbar's full navigable range.
    bounds = _compute_bounds(filtered)
    available_currencies = sorted(
        {currency_to_code(line.currency) for line in filtered if line.currency}
    )

    if currency is not None:
        target_code = currency_to_code(currency)
        filtered = [
            line
            for line in filtered
            if line.currency and currency_to_code(line.currency) == target_code
        ]

    filtered = [line for line in filtered if _window_overlaps_years(line, year_from, year_to)]
    line_ids = [line.id for line in filtered]

    # Per-line total across ALL cells so the health badge is year-navigation stable.
    sum_by_line: dict[UUID, Decimal] = {}
    if line_ids:
        agg = await db.execute(
            select(
                AccrualCellDB.line_id,
                func.coalesce(func.sum(AccrualCellDB.amount), 0).label("total"),
            )
            .where(AccrualCellDB.line_id.in_(line_ids))
            .group_by(AccrualCellDB.line_id)
        )
        for lid, total in agg.all():
            sum_by_line[lid] = Decimal(str(total))

    period_rate_by_line = await _period_rates_for_lines(db, filtered)
    lines_serialised = [
        _serialize_grid_line(
            line,
            projects_by_line.get(line.id, []),
            sum_cells=sum_by_line.get(line.id, Decimal("0")),
            period_rate=period_rate_by_line.get(line.id),
        )
        for line in filtered
    ]

    cells_serialised: list[dict] = []
    if line_ids:
        cells_result = await db.execute(
            select(AccrualCellDB)
            .where(
                AccrualCellDB.line_id.in_(line_ids),
                AccrualCellDB.year >= year_from,
                AccrualCellDB.year <= year_to,
            )
            .order_by(
                AccrualCellDB.line_id,
                AccrualCellDB.year,
                AccrualCellDB.month,
            )
        )
        cells_serialised = [serialize_cell(c) for c in cells_result.scalars().all()]

    # Loop count is clamped to a constant (not the raw user span) so the bound is
    # provably bounded regardless of input — the span guard above already rejects
    # oversized ranges, this keeps the iteration count out of user control (S6680).
    year_count = min(year_to - year_from + 1, MAX_GRID_YEAR_SPAN + 1)
    months = [
        {"year": year_from + offset, "month": month}
        for offset in range(year_count)
        for month in range(1, 13)
    ]
    return {
        "lines": lines_serialised,
        "cells": cells_serialised,
        "months": months,
        "bounds": bounds,
        "available_currencies": available_currencies,
    }
