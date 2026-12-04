"""XLSX export of the accrual grid, row-for-row with what the user sees on screen."""

from datetime import date
from decimal import Decimal

from openpyxl import Workbook

from app.core.services.export_helpers import (
    THIN_BORDER,
    apply_header_style,
    format_month_header,
    freeze_panes,
    set_column_widths,
)

EUR_FORMAT = '#,##0.00 "€"'
AMOUNT_FORMAT = "#,##0.00"
RATE_FORMAT = "0.0000"
DATE_FORMAT = "yyyy-mm-dd"

# (header, width, number_format)
_STATIC_COLUMNS: list[tuple[str, int, str | None]] = [
    ("Code", 20, None),
    ("Line", 40, None),
    ("Projects", 28, None),
    ("Start", 12, DATE_FORMAT),
    ("End", 12, DATE_FORMAT),
    ("Original", 16, AMOUNT_FORMAT),
    ("Currency", 10, None),
    ("Rate", 10, RATE_FORMAT),
    ("Value €", 16, EUR_FORMAT),
]
_MONTH_WIDTH = 13


def _num(value: str | None) -> float | None:
    return float(Decimal(value)) if value is not None else None


def _iso_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _is_eur(line: dict) -> bool:
    return not line["currency"] or line["currency"].upper() == "EUR"


def _rate(line: dict) -> float | None:
    """Same value the grid shows: 1 for EUR, else the override or the period rate."""
    if _is_eur(line):
        return 1.0
    return _num(line["rate"] if line["rate"] is not None else line["period_rate"])


def _projects_label(line: dict) -> str:
    return ", ".join(p["code"] or p["name"] for p in line["projects"])


def _static_values(line: dict) -> list:
    return [
        line["excel_code"],
        line["name"],
        _projects_label(line),
        _iso_date(line["window_start"]),
        _iso_date(line["window_end"]),
        _num(line["value_orig"]),
        line["currency"],
        _rate(line),
        _num(line["value_eur"]),
    ]


def build_grid_workbook(grid: dict, line_ids: list[str]) -> Workbook:
    """One row per requested line, in ``line_ids`` order; ids not in the grid are skipped."""
    lines_by_id = {line["id"]: line for line in grid["lines"]}
    amounts: dict[tuple[str, int, int], str] = {
        (c["line_id"], c["year"], c["month"]): c["amount"] for c in grid["cells"]
    }
    months = [(m["year"], m["month"]) for m in grid["months"]]

    wb = Workbook()
    ws = wb.active
    ws.title = "Accrual"
    ws.append(
        [header for header, _, _ in _STATIC_COLUMNS]
        + [format_month_header(year, month) for year, month in months]
    )
    apply_header_style(ws)

    formats = [fmt for _, _, fmt in _STATIC_COLUMNS] + [EUR_FORMAT] * len(months)
    for line_id in line_ids:
        line = lines_by_id.get(line_id)
        if line is None:
            continue
        month_values = [_num(amounts.get((line_id, year, month))) for year, month in months]
        ws.append(_static_values(line) + month_values)
        for cell, fmt in zip(ws[ws.max_row], formats, strict=True):
            # Line names/codes are user input: openpyxl stores "=..." as a formula,
            # so force every text cell to a literal string (formula injection).
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.border = THIN_BORDER
            if fmt:
                cell.number_format = fmt

    widths = {
        cell.column_letter: width
        for cell, (_, width, _) in zip(ws[1], _STATIC_COLUMNS, strict=False)
    }
    widths.update({cell.column_letter: _MONTH_WIDTH for cell in ws[1][len(_STATIC_COLUMNS) :]})
    set_column_widths(ws, widths)
    freeze_panes(ws, row=2, col=1)
    ws.auto_filter.ref = ws.dimensions
    return wb
