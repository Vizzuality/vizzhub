"""POL09 catalog API: candidates, prohibited libraries, support windows, history."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyCatalogChangeDB,
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog import load_catalog
from app.modules.sbom.policy.window_refresh import refresh_support_windows
from tests.modules.sbom.test_policy_api import Login, login  # noqa: F401

BASE = "/api/sbom/policy"
pytestmark = pytest.mark.asyncio


async def _library(
    db: AsyncSession, name: str = "crypto-js", ecosystem: str = "npm"
) -> SbomPolicyProhibitedLibraryDB:
    row = SbomPolicyProhibitedLibraryDB(
        ecosystem=ecosystem,
        name=name,
        display_name=name,
        replacement="node:crypto",
        reason="deprecated",
        origin="seed",
    )
    db.add(row)
    await db.flush()
    return row


async def _candidate(
    db: AsyncSession, name: str = "left-pad", status: str = "pending"
) -> SbomPolicyCandidateDB:
    row = SbomPolicyCandidateDB(
        ecosystem="npm",
        name=name.lower().replace("_", "-"),
        display_name=name,
        signals=[{"kind": "deprecated", "detail": "Deprecated upstream", "url": None}],
        evidence=[],
        projects=[],
        status=status,
    )
    db.add(row)
    await db.flush()
    return row


async def _changes(db: AsyncSession) -> list[SbomPolicyCatalogChangeDB]:
    return list((await db.execute(select(SbomPolicyCatalogChangeDB))).scalars())


@pytest_asyncio.fixture
async def admin(login: Login) -> None:  # noqa: F811
    await login("admin")


async def test_non_admin_cannot_approve(
    client: AsyncClient,
    db_session: AsyncSession,
    login: Login,  # noqa: F811
) -> None:
    candidate = await _candidate(db_session)
    await login("user")
    response = await client.post(
        f"{BASE}/candidates/{candidate.id}/approve", json={"replacement": "native"}
    )
    assert response.status_code == 403


@pytest.mark.usefixtures("admin")
async def test_approve_adds_rule_and_logs(client: AsyncClient, db_session: AsyncSession) -> None:
    candidate = await _candidate(db_session, "Left_Pad")
    response = await client.post(
        f"{BASE}/candidates/{candidate.id}/approve", json={"replacement": "String.padStart"}
    )
    assert response.status_code == 200
    rows = (await db_session.execute(select(SbomPolicyProhibitedLibraryDB))).scalars().all()
    [row] = rows
    assert (row.name, row.display_name, row.origin) == ("left-pad", "Left_Pad", "candidate")
    assert row.reason == "Deprecated upstream"
    assert candidate.status == "approved"
    [change] = await _changes(db_session)
    assert (change.action, change.subject) == ("library_added", "npm:Left_Pad")
    assert (await load_catalog(db_session)).prohibited[("npm", "left-pad")] == "Left_Pad"


@pytest.mark.usefixtures("admin")
async def test_approve_is_idempotent_on_normalized_name(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _library(db_session, "crypto-js")
    candidate = await _candidate(db_session, "Crypto_JS")
    response = await client.post(
        f"{BASE}/candidates/{candidate.id}/approve", json={"replacement": "node:crypto"}
    )
    assert response.status_code == 200
    assert response.json() == {"already_prohibited": True}
    rows = (await db_session.execute(select(SbomPolicyProhibitedLibraryDB))).scalars().all()
    assert len(rows) == 1
    assert candidate.status == "approved"
    assert await _changes(db_session) == []


@pytest.mark.usefixtures("admin")
async def test_approve_unknown_and_decided(client: AsyncClient, db_session: AsyncSession) -> None:
    body = {"replacement": "x"}
    assert (
        await client.post(f"{BASE}/candidates/{UUID(int=1)}/approve", json=body)
    ).status_code == 404
    done = await _candidate(db_session, "old", status="dismissed")
    assert (await client.post(f"{BASE}/candidates/{done.id}/approve", json=body)).status_code == 409


@pytest.mark.usefixtures("admin")
async def test_dismiss_requires_note(client: AsyncClient, db_session: AsyncSession) -> None:
    candidate = await _candidate(db_session)
    url = f"{BASE}/candidates/{candidate.id}/dismiss"
    assert (await client.post(url, json={"note": ""})).status_code == 400
    assert (await client.post(url, json={"note": "Still maintained"})).status_code == 200
    assert candidate.status == "dismissed"
    [change] = await _changes(db_session)
    assert change.action == "candidate_dismissed"
    assert (await client.post(url, json={"note": "again"})).status_code == 409


@pytest.mark.usefixtures("admin")
async def test_manual_add_rejects_normalized_duplicate(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _library(db_session, "crypto-js")
    body = {"ecosystem": "npm", "name": "Crypto_JS", "replacement": "x", "reason": "y"}
    assert (await client.post(f"{BASE}/catalog/prohibited", json=body)).status_code == 409
    body["name"] = "Other_Lib"
    response = await client.post(f"{BASE}/catalog/prohibited", json=body)
    assert response.status_code == 201
    row = await db_session.get(SbomPolicyProhibitedLibraryDB, UUID(response.json()["id"]))
    assert row is not None
    assert (row.name, row.display_name, row.origin) == ("other-lib", "Other_Lib", "manual")


@pytest.mark.usefixtures("admin")
async def test_remove_library_soft_deletes(client: AsyncClient, db_session: AsyncSession) -> None:
    library = await _library(db_session)
    url = f"{BASE}/catalog/prohibited/{library.id}"
    response = await client.request("DELETE", url, json={"reason": "No longer a concern"})
    assert response.status_code == 204
    assert library.removed_at is not None
    assert ("npm", "crypto-js") not in (await load_catalog(db_session)).prohibited
    history = (await client.get(f"{BASE}/catalog/history")).json()
    assert history[0]["action"] == "library_removed"
    assert history[0]["actor_name"] == "Admin Tester"
    again = await client.request("DELETE", url, json={"reason": "twice"})
    assert again.status_code == 404


@pytest.mark.usefixtures("admin")
async def test_manual_window_overrides_and_survives_refresh(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    url = f"{BASE}/catalog/windows/node/24"
    body = {"end_of_support": "2027-01-31", "reason": "Vendor policy"}
    response = await client.put(url, json=body)
    assert response.status_code == 200
    assert response.json()["source"] == "manual"

    feeds = {
        "nodejs": [{"cycle": "24", "eol": "2028-04-30"}],
        "python": [{"cycle": "3.15", "eol": "2031-10-31"}],
        "debian": [{"cycle": "13", "eol": "2030-06-30"}],
        "ubuntu": [{"cycle": "26.04", "eol": "2031-04-30"}],
        "alpine-linux": [{"cycle": "3.23", "eol": "2027-11-01"}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        product = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        return httpx.Response(200, json=feeds[product])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as feed:
        await refresh_support_windows(db_session, feed, datetime.now(UTC))
    row = await db_session.scalar(
        select(SbomPolicySupportWindowDB).where(
            SbomPolicySupportWindowDB.component == "node", SbomPolicySupportWindowDB.line == "24"
        )
    )
    assert row is not None
    await db_session.refresh(row)
    assert (row.end_of_support, row.source) == (date(2027, 1, 31), "manual")


@pytest.mark.usefixtures("admin")
async def test_window_unknown_component(client: AsyncClient) -> None:
    response = await client.put(
        f"{BASE}/catalog/windows/ruby/3.3", json={"end_of_support": None, "reason": "x"}
    )
    assert response.status_code == 400


@pytest.mark.usefixtures("admin")
async def test_catalog_reports_stale_windows(client: AsyncClient, db_session: AsyncSession) -> None:
    empty = (await client.get(f"{BASE}/catalog")).json()
    assert empty["windows_stale"] is True
    assert empty["windows_refreshed_at"] is None

    await _library(db_session)
    db_session.add(
        SbomPolicySupportWindowDB(
            component="node",
            line="22",
            end_of_support=date(2027, 4, 30),
            source="endoflife.date",
            refreshed_at=datetime.now(UTC) - timedelta(days=8),
        )
    )
    await db_session.flush()
    stale = (await client.get(f"{BASE}/catalog")).json()
    assert stale["windows_stale"] is True
    assert stale["prohibited"][0]["name"] == "crypto-js"
    assert stale["windows"][0]["line"] == "22"

    await client.put(
        f"{BASE}/catalog/windows/node/22", json={"end_of_support": "2027-04-30", "reason": "x"}
    )
    assert (await client.get(f"{BASE}/catalog")).json()["windows_stale"] is True
    db_session.add(
        SbomPolicySupportWindowDB(
            component="python",
            line="3.15",
            end_of_support=None,
            source="endoflife.date",
            refreshed_at=datetime.now(UTC),
        )
    )
    await db_session.flush()
    assert (await client.get(f"{BASE}/catalog")).json()["windows_stale"] is False


@pytest.mark.usefixtures("admin")
async def test_candidates_filter_by_status(client: AsyncClient, db_session: AsyncSession) -> None:
    await _candidate(db_session, "a-pending")
    await _candidate(db_session, "b-done", status="dismissed")
    assert [c["name"] for c in (await client.get(f"{BASE}/candidates")).json()] == ["a-pending"]
    assert len((await client.get(f"{BASE}/candidates?status=all")).json()) == 2
    assert (await client.get(f"{BASE}/candidates?status=bogus")).status_code == 400
