from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCatalogChangeDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog import CatalogSourceError
from app.modules.sbom.policy.endoflife import fetch_cycles
from app.modules.sbom.policy.window_refresh import (
    refresh_support_windows,
    windows_refreshed_by_component,
)

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
OLD = datetime(2026, 1, 1, tzinfo=UTC)

FEEDS: dict[str, Any] = {
    "nodejs": [{"cycle": "24", "eol": "2028-04-30", "lts": True}],
    "python": [{"cycle": "3.15", "eol": "2031-10-31"}],
    "debian": [{"cycle": "13", "eol": "2030-06-30"}],
    "ubuntu": [{"cycle": "26.04", "eol": "2031-04-30"}],
    "alpine-linux": [{"cycle": "3.23", "eol": "2027-11-01"}],
}


def _client(feeds: dict[str, Any], failing: set[str] | None = None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        product = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        if product in (failing or set()):
            return httpx.Response(500)
        return httpx.Response(200, json=feeds[product])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _window(component: str, line: str, eol: date | None, source: str) -> SbomPolicySupportWindowDB:
    return SbomPolicySupportWindowDB(
        component=component, line=line, end_of_support=eol, source=source, refreshed_at=OLD
    )


async def _rows(db: AsyncSession) -> dict[tuple[str, str], SbomPolicySupportWindowDB]:
    result = await db.execute(select(SbomPolicySupportWindowDB))
    return {(r.component, r.line): r for r in result.scalars()}


async def _changes(db: AsyncSession) -> list[SbomPolicyCatalogChangeDB]:
    result = await db.execute(
        select(SbomPolicyCatalogChangeDB).order_by(SbomPolicyCatalogChangeDB.subject)
    )
    return list(result.scalars())


@pytest.mark.asyncio
async def test_refresh_adds_new_lines_and_logs(db_session: AsyncSession) -> None:
    async with _client(FEEDS) as client:
        result = await refresh_support_windows(db_session, client, NOW)
    rows = await _rows(db_session)
    row = rows[("python", "3.15")]
    assert row.end_of_support == date(2031, 10, 31)
    assert row.source == "endoflife.date"
    assert row.refreshed_at == NOW
    assert result.added == 5
    assert result.failed_components == []
    changes = {c.subject: c for c in await _changes(db_session)}
    added = changes["python 3.15"]
    assert (added.action, added.detail, added.actor_id) == ("window_added", "2031-10-31", None)


@pytest.mark.asyncio
async def test_refresh_corrects_seed_dates(db_session: AsyncSession) -> None:
    db_session.add(_window("python", "3.10", date(2026, 10, 31), "seed"))
    await db_session.flush()
    feeds = {**FEEDS, "python": [{"cycle": "3.10", "eol": "2026-10-01"}]}
    async with _client(feeds) as client:
        result = await refresh_support_windows(db_session, client, NOW)
    row = (await _rows(db_session))[("python", "3.10")]
    assert row.end_of_support == date(2026, 10, 1)
    assert row.source == "endoflife.date"
    assert result.changed == 1
    change = next(c for c in await _changes(db_session) if c.subject == "python 3.10")
    assert (change.action, change.detail) == ("window_changed", "2026-10-31 → 2026-10-01")


@pytest.mark.asyncio
async def test_unchanged_seed_row_flips_source_without_log(db_session: AsyncSession) -> None:
    db_session.add(_window("python", "3.10", date(2026, 10, 31), "seed"))
    await db_session.flush()
    feeds = {**FEEDS, "python": [{"cycle": "3.10", "eol": "2026-10-31"}]}
    async with _client(feeds) as client:
        await refresh_support_windows(db_session, client, NOW)
    row = (await _rows(db_session))[("python", "3.10")]
    assert (row.source, row.refreshed_at) == ("endoflife.date", NOW)
    assert not [c for c in await _changes(db_session) if c.subject == "python 3.10"]


@pytest.mark.asyncio
async def test_refresh_keeps_manual_rows(db_session: AsyncSession) -> None:
    db_session.add(_window("python", "3.10", date(2027, 1, 1), "manual"))
    await db_session.flush()
    feeds = {**FEEDS, "python": [{"cycle": "3.10", "eol": "2026-10-01"}]}
    async with _client(feeds) as client:
        await refresh_support_windows(db_session, client, NOW)
    row = (await _rows(db_session))[("python", "3.10")]
    assert (row.end_of_support, row.source, row.refreshed_at) == (date(2027, 1, 1), "manual", OLD)
    assert not [c for c in await _changes(db_session) if c.subject == "python 3.10"]


@pytest.mark.asyncio
async def test_refresh_handles_boolean_eol(db_session: AsyncSession) -> None:
    feeds = {
        **FEEDS,
        "python": [{"cycle": "3.16", "eol": False}, {"cycle": "2.7", "eol": True}],
    }
    async with _client(feeds) as client:
        await refresh_support_windows(db_session, client, NOW)
    rows = await _rows(db_session)
    assert rows[("python", "3.16")].end_of_support is None
    assert ("python", "2.7") not in rows
    detail = next(c for c in await _changes(db_session) if c.subject == "python 3.16").detail
    assert detail == "still supported"


@pytest.mark.asyncio
async def test_failed_component_keeps_rows(db_session: AsyncSession) -> None:
    db_session.add(_window("debian", "12", date(2028, 6, 30), "seed"))
    await db_session.flush()
    async with _client(FEEDS, failing={"debian"}) as client:
        result = await refresh_support_windows(db_session, client, NOW)
    assert result.failed_components == ["debian"]
    rows = await _rows(db_session)
    assert rows[("debian", "12")].refreshed_at == OLD
    assert ("debian", "13") not in rows
    assert ("python", "3.15") in rows


@pytest.mark.asyncio
async def test_feed_without_usable_cycles_fails_component(db_session: AsyncSession) -> None:
    feeds = {**FEEDS, "ubuntu": [{"cycle": "10.04", "eol": True}]}
    async with _client(feeds) as client:
        result = await refresh_support_windows(db_session, client, NOW)
    assert result.failed_components == ["ubuntu"]


@pytest.mark.asyncio
async def test_fetch_cycles_rejects_non_list() -> None:
    async with _client({"python": {"error": "nope"}}) as client:
        with pytest.raises(CatalogSourceError):
            await fetch_cycles(client, "python")


@pytest.mark.asyncio
async def test_windows_refreshed_by_component(db_session: AsyncSession) -> None:
    components = {"node", "python", "debian", "ubuntu", "alpine"}
    assert await windows_refreshed_by_component(db_session) == dict.fromkeys(components)
    db_session.add(_window("python", "3.9", date(2025, 10, 31), "seed"))
    db_session.add(_window("node", "20", date(2026, 4, 30), "endoflife.date"))
    await db_session.flush()
    refreshed = await windows_refreshed_by_component(db_session)
    assert refreshed["python"] is None
    assert refreshed["node"] == OLD
    async with _client(FEEDS, failing={"debian"}) as client:
        await refresh_support_windows(db_session, client, NOW)
    refreshed = await windows_refreshed_by_component(db_session)
    assert refreshed["python"] == NOW and refreshed["node"] == NOW
    assert refreshed["debian"] is None


@pytest.mark.asyncio
async def test_fetch_cycles_skips_lines_outside_the_component_format(
    caplog: pytest.LogCaptureFixture,
) -> None:
    feeds = {"nodejs": [{"cycle": "24", "eol": False}, {"cycle": "v25-next", "eol": False}]}
    async with _client(feeds) as client:
        cycles = await fetch_cycles(client, "nodejs")
    assert cycles == [("24", None)]
    assert "sbom_catalog_cycle_skipped" in caplog.text


@pytest.mark.asyncio
async def test_duplicate_cycle_keeps_the_first(db_session: AsyncSession) -> None:
    feeds = {
        **FEEDS,
        "python": [
            {"cycle": "3.15", "eol": "2031-10-31"},
            {"cycle": "3.15", "eol": "2032-01-01"},
        ],
    }
    async with _client(feeds) as client:
        result = await refresh_support_windows(db_session, client, NOW)
    await db_session.flush()
    assert (await _rows(db_session))[("python", "3.15")].end_of_support == date(2031, 10, 31)
    assert result.added == 5


@pytest.mark.asyncio
async def test_failed_component_logs_the_error_type(
    db_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    async with _client(FEEDS, failing={"debian"}) as client:
        await refresh_support_windows(db_session, client, NOW)
    assert "sbom_catalog_refresh_failed" in caplog.text
    assert "HTTPStatusError" in caplog.text
