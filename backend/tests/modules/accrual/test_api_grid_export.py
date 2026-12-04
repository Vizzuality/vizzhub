"""HTTP tests for POST /api/accrual/grid/export."""

from datetime import date
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import DEFAULT_PROGRAM_ID
from tests.modules.accrual.test_api_cells import _make_line


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program on create; seed the shared one for every test."""


def _rows(content: bytes) -> list[tuple]:
    ws = load_workbook(BytesIO(content)).active
    return list(ws.iter_rows(values_only=True))


@pytest.mark.asyncio
async def test_export_follows_requested_order_and_months(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    p = await client.post(
        "/api/projects",
        json={
            "program_id": DEFAULT_PROGRAM_ID,
            "name": "Export Test",
            "code": "TEST.AC.EXP1",
            "currency": "USD",
            "budget": 1200,
            "start_date": "2026-01-01",
            "end_date": "2026-12-01",
        },
    )
    pid = UUID(p.json()["id"])
    usd = await _make_line(
        db_session,
        name="USD line",
        excel_code="TEST.AC.EXP1",
        currency="USD",
        value_orig="1300",
        rate="1.0833",
        window_start=date(2026, 1, 1),
        window_end=date(2026, 12, 1),
        cells=[(2026, 3, "150.5")],
        project_ids=[pid],
    )
    eur = await _make_line(
        db_session,
        name="EUR line",
        window_start=date(2026, 1, 1),
        window_end=date(2026, 12, 1),
        cells=[(2026, 1, "100")],
    )

    resp = await client.post(
        "/api/accrual/grid/export",
        json={"year_from": 2026, "year_to": 2026, "line_ids": [str(eur.id), str(usd.id)]},
    )

    assert resp.status_code == 200, resp.text
    assert "accrual_grid_2026-2026.xlsx" in resp.headers["content-disposition"]
    header, first, second = _rows(resp.content)
    assert header[:9] == (
        "Code",
        "Line",
        "Projects",
        "Start",
        "End",
        "Original",
        "Currency",
        "Rate",
        "Value €",
    )
    assert header[9] == "Jan 2026"
    assert header[-1] == "Dec 2026"
    assert first[1] == "EUR line"
    assert first[7] == 1.0
    assert first[9] == 100.0
    assert second[:3] == ("TEST.AC.EXP1", "USD line", "TEST.AC.EXP1")
    assert second[3].date() == date(2026, 1, 1)
    assert second[5:9] == (1300.0, "USD", 1.0833, 1200.0)
    assert second[11] == 150.5
    assert second[9] is None


@pytest.mark.asyncio
async def test_export_skips_ids_outside_the_grid(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    outside = await _make_line(
        db_session,
        name="2024 line",
        window_start=date(2024, 1, 1),
        window_end=date(2024, 12, 1),
    )

    resp = await client.post(
        "/api/accrual/grid/export",
        json={"year_from": 2026, "year_to": 2026, "line_ids": [str(outside.id), str(uuid4())]},
    )

    assert resp.status_code == 200, resp.text
    assert len(_rows(resp.content)) == 1


@pytest.mark.asyncio
async def test_export_rejects_inverted_year_range(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/accrual/grid/export",
        json={"year_from": 2027, "year_to": 2026, "line_ids": []},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_export_writes_formula_like_names_as_text(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    line = await _make_line(
        db_session,
        name='=HYPERLINK("http://example.invalid","x")',
        excel_code="+1+1",
        window_start=date(2026, 1, 1),
        window_end=date(2026, 12, 1),
        cells=[(2026, 1, "100")],
    )

    resp = await client.post(
        "/api/accrual/grid/export",
        json={"year_from": 2026, "year_to": 2026, "line_ids": [str(line.id)]},
    )

    ws = load_workbook(BytesIO(resp.content)).active
    assert ws["A2"].data_type == "s"
    assert ws["B2"].data_type == "s"
    assert ws["B2"].value == '=HYPERLINK("http://example.invalid","x")'
