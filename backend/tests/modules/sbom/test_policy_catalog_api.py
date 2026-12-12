"""POL09 catalog API: candidates, prohibited libraries, support windows, history."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.modules.sbom.models.policy import SbomPolicyFindingDB
from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyCatalogChangeDB,
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog import load_catalog
from app.modules.sbom.policy.window_refresh import refresh_support_windows
from tests.modules.sbom.test_policy_api import Login, login, project  # noqa: F401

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
    assert change.detail == "Approved candidate (signals: deprecated). Replacement: String.padStart"
    assert (await load_catalog(db_session)).prohibited[("npm", "left-pad")] == "Left_Pad"


@pytest.mark.usefixtures("admin")
async def test_approve_log_carries_signals_and_note(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    candidate = await _candidate(db_session, "old-crypto")
    candidate.signals = [
        {"kind": "deprecated", "detail": "gone", "url": None},
        {"kind": "unmaintained", "detail": "old", "url": None},
    ]
    await db_session.flush()
    response = await client.post(
        f"{BASE}/candidates/{candidate.id}/approve",
        json={"replacement": "node:crypto", "note": "Weak hashing"},
    )
    assert response.status_code == 200
    [change] = await _changes(db_session)
    assert change.detail == (
        "Approved candidate (signals: deprecated, unmaintained). "
        "Replacement: node:crypto. Note: Weak hashing"
    )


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
    [change] = await _changes(db_session)
    assert change.detail == "Reason: y. Replacement: x"


@pytest.mark.usefixtures("admin")
async def test_remove_library_soft_deletes(client: AsyncClient, db_session: AsyncSession) -> None:
    library = await _library(db_session)
    url = f"{BASE}/catalog/prohibited/{library.id}"
    response = await client.request("DELETE", url, json={"reason": "No longer a concern"})
    assert response.status_code == 204
    assert library.removed_at is not None
    assert ("npm", "crypto-js") not in (await load_catalog(db_session)).prohibited
    history = (await client.get(f"{BASE}/catalog/history")).json()["items"]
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
@pytest.mark.parametrize(
    "path", ["node/v24", "python/3.10.1", "python/next", "ubuntu/24", "alpine/" + "3" * 40]
)
async def test_window_line_must_match_the_component_format(
    client: AsyncClient, db_session: AsyncSession, path: str
) -> None:
    response = await client.put(
        f"{BASE}/catalog/windows/{path}", json={"end_of_support": None, "reason": "x"}
    )
    assert response.status_code == 400
    assert (await db_session.scalars(select(SbomPolicySupportWindowDB))).all() == []


def _endoflife_window(component: str, line: str, age: timedelta) -> SbomPolicySupportWindowDB:
    return SbomPolicySupportWindowDB(
        component=component,
        line=line,
        end_of_support=None,
        source="endoflife.date",
        refreshed_at=datetime.now(UTC) - age,
    )


@pytest.mark.usefixtures("admin")
async def test_catalog_reports_stale_windows(client: AsyncClient, db_session: AsyncSession) -> None:
    empty = (await client.get(f"{BASE}/catalog")).json()
    assert empty["windows_stale"] is True
    assert empty["windows_refreshed_at"] is None
    assert [c["component"] for c in empty["window_components"]] == [
        "alpine",
        "debian",
        "node",
        "python",
        "ubuntu",
    ]
    assert all(c["stale"] and c["refreshed_at"] is None for c in empty["window_components"])

    await _library(db_session)
    db_session.add(_endoflife_window("node", "22", timedelta(days=8)))
    await db_session.flush()
    stale = (await client.get(f"{BASE}/catalog")).json()
    assert stale["windows_stale"] is True
    assert stale["prohibited"][0]["name"] == "crypto-js"
    assert stale["windows"][0]["line"] == "22"

    await client.put(
        f"{BASE}/catalog/windows/node/22", json={"end_of_support": "2027-04-30", "reason": "x"}
    )
    node = next(
        c
        for c in (await client.get(f"{BASE}/catalog")).json()["window_components"]
        if c["component"] == "node"
    )
    assert (node["stale"], node["refreshed_at"]) == (True, None)


@pytest.mark.usefixtures("admin")
async def test_catalog_staleness_is_per_component(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    for component, line in (
        ("node", "24"),
        ("python", "3.15"),
        ("debian", "13"),
        ("ubuntu", "26.04"),
    ):
        db_session.add(_endoflife_window(component, line, timedelta(days=1)))
    db_session.add(_endoflife_window("alpine", "3.23", timedelta(days=9)))
    await db_session.flush()

    body = (await client.get(f"{BASE}/catalog")).json()
    by_component = {c["component"]: c for c in body["window_components"]}
    assert by_component["alpine"]["stale"] is True
    assert by_component["node"]["stale"] is False
    assert body["windows_stale"] is True
    assert body["windows_refreshed_at"] == by_component["alpine"]["refreshed_at"]

    db_session.add(_endoflife_window("alpine", "3.22", timedelta(days=1)))
    await db_session.flush()
    body = (await client.get(f"{BASE}/catalog")).json()
    assert body["windows_stale"] is False
    assert not any(c["stale"] for c in body["window_components"])


@pytest.mark.usefixtures("admin")
async def test_catalog_orders_lines_numerically(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    for line in ("3.9", "3.16", "3.10"):
        db_session.add(_endoflife_window("python", line, timedelta(days=1)))
    db_session.add(_endoflife_window("python", "next", timedelta(days=1)))
    db_session.add(_endoflife_window("node", "9", timedelta(days=1)))
    db_session.add(_endoflife_window("node", "10", timedelta(days=1)))
    await db_session.flush()
    windows = (await client.get(f"{BASE}/catalog")).json()["windows"]
    assert [(w["component"], w["line"]) for w in windows] == [
        ("node", "9"),
        ("node", "10"),
        ("python", "3.9"),
        ("python", "3.10"),
        ("python", "3.16"),
        ("python", "next"),
    ]


async def test_catalog_marks_lines_cited_by_unresolved_findings(
    client: AsyncClient,
    db_session: AsyncSession,
    project: ProjectDB,  # noqa: F811
) -> None:
    for line in ("16", "18", "20"):
        db_session.add(_endoflife_window("node", line, timedelta(days=1)))
    await db_session.flush()
    migrated = ProjectDB(
        name="migrated", code="MIG", status=ProjectStatus.LIVE.value, github_repo="acme/migrated"
    )
    db_session.add(migrated)
    await db_session.flush()
    await _runtime_finding(db_session, project, "node", "18.19.0", status="open")
    await _runtime_finding(db_session, migrated, "node", "16.20.2", status="resolved")

    windows = (await client.get(f"{BASE}/catalog")).json()["windows"]

    assert {w["line"]: w["in_use"] for w in windows} == {"16": False, "18": True, "20": False}


async def _runtime_finding(
    db: AsyncSession, owner: ProjectDB, component: str, version: str, *, status: str
) -> None:
    now = datetime.now(UTC)
    db.add(
        SbomPolicyFindingDB(
            project_id=owner.id,
            rule="unsupported_runtime",
            subject=component,
            detected_version=version,
            locations=[".nvmrc"],
            source="repository",
            status=status,
            first_detected_at=now,
            effective_at=now,
            deadline_at=now + timedelta(days=90),
            last_seen_at=now,
            resolved_at=now if status == "resolved" else None,
        )
    )
    await db.flush()


def _change(
    action: str, subject: str, *, at: datetime, human: UUID | None
) -> SbomPolicyCatalogChangeDB:
    return SbomPolicyCatalogChangeDB(
        at=at, actor_id=human, action=action, subject=subject, detail="d"
    )


async def test_history_filters_by_kind_origin_and_subject(
    client: AsyncClient,
    db_session: AsyncSession,
    login: Login,  # noqa: F811
) -> None:
    await login("admin")
    admin_id = (await db_session.execute(select(UserDB.id))).scalars().first()
    now = datetime.now(UTC)
    db_session.add_all(
        [
            _change("library_added", "npm:crypto-js", at=now, human=admin_id),
            _change("candidate_dismissed", "npm:left_pad", at=now, human=admin_id),
            _change("window_added", "node 24", at=now, human=None),
            _change("window_manual", "node 22", at=now, human=admin_id),
        ]
    )
    await db_session.flush()

    async def subjects(**params: str) -> list[str]:
        body = (await client.get(f"{BASE}/catalog/history", params=params)).json()
        return sorted(item["subject"] for item in body["items"])

    assert await subjects(kind="windows") == ["node 22", "node 24"]
    assert await subjects(origin="refresh") == ["node 24"]
    assert await subjects(origin="people", kind="windows") == ["node 22"]
    assert await subjects(kind="candidates") == ["npm:left_pad"]
    # LIKE wildcards in the query are matched literally.
    assert await subjects(q="left_") == ["npm:left_pad"]
    assert await subjects(q="%") == []
    bad = await client.get(f"{BASE}/catalog/history", params={"kind": "nope"})
    assert bad.status_code == 400


async def test_history_pages_newest_first_with_total(
    client: AsyncClient,
    db_session: AsyncSession,
    login: Login,  # noqa: F811
) -> None:
    await login("admin")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    db_session.add_all(
        _change("window_added", f"node {i}", at=start + timedelta(minutes=i), human=None)
        for i in range(5)
    )
    await db_session.flush()

    page = (await client.get(f"{BASE}/catalog/history", params={"limit": 2, "offset": 2})).json()

    assert page["total"] == 5
    assert [item["subject"] for item in page["items"]] == ["node 2", "node 1"]


@pytest.mark.usefixtures("admin")
async def test_candidates_filter_by_status(client: AsyncClient, db_session: AsyncSession) -> None:
    await _candidate(db_session, "a-pending")
    await _candidate(db_session, "b-done", status="dismissed")
    assert [c["name"] for c in (await client.get(f"{BASE}/candidates")).json()] == ["a-pending"]
    assert len((await client.get(f"{BASE}/candidates?status=all")).json()) == 2
    assert (await client.get(f"{BASE}/candidates?status=bogus")).status_code == 400
