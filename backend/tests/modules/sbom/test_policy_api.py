"""POL09 policy read API, exception requests and admin decisions."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.permissions.resolver import resolve_permissions
from app.modules.sbom.models.policy import (
    SbomPolicyExceptionDB,
    SbomPolicyFindingDB,
    SbomPolicyProjectStatusDB,
)
from app.modules.sbom.policy.evaluate import RULE_PROHIBITED, RULE_RUNTIME
from tests.conftest import assign_roles, seed_roles

type Login = Callable[[str], Awaitable[UserDB]]

FINDINGS = "/api/sbom/policy/findings"
EXCEPTIONS = "/api/sbom/policy/exceptions"


@pytest_asyncio.fixture
async def login(client: AsyncClient, db_session: AsyncSession) -> Login:
    roles = await seed_roles(db_session)

    async def _login(role: str) -> UserDB:
        user = UserDB(
            id=uuid4(),
            email=f"{role}-{uuid4().hex[:6]}@test.com",
            first_name=role.capitalize(),
            last_name="Tester",
        )
        db_session.add(user)
        await db_session.flush()
        await assign_roles(db_session, user.id, [roles[role].id])
        role_names, permissions = await resolve_permissions(db_session, str(user.id))
        client.cookies.set(
            "access_token",
            create_access_token(
                {
                    "sub": str(user.id),
                    "email": user.email,
                    "roles": role_names,
                    "permissions": permissions,
                }
            ),
        )
        return user

    return _login


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> ProjectDB:
    row = ProjectDB(
        name="widget", code="WDG", status=ProjectStatus.LIVE.value, github_repo="acme/widget"
    )
    db_session.add(row)
    await db_session.flush()
    return row


async def _finding(
    db: AsyncSession,
    project: ProjectDB,
    subject: str = "crypto-js",
    *,
    status: str = "open",
    deadline_in: timedelta = timedelta(days=20),
    rule: str = RULE_PROHIBITED,
) -> SbomPolicyFindingDB:
    now = datetime.now(UTC)
    finding = SbomPolicyFindingDB(
        project_id=project.id,
        rule=rule,
        subject=subject,
        detected_version="1.0.0",
        locations=["package-lock.json"],
        source="repository",
        status=status,
        first_detected_at=now - timedelta(days=10),
        effective_at=now + timedelta(days=10) if status == "upcoming" else now - timedelta(days=10),
        deadline_at=now + deadline_in,
        last_seen_at=now,
        resolved_at=now if status == "resolved" else None,
        notified_state=status,
    )
    db.add(finding)
    await db.flush()
    return finding


async def _exception(
    db: AsyncSession,
    project: ProjectDB,
    subject: str = "crypto-js",
    *,
    status: str = "approved",
    expires_in: timedelta | None = timedelta(days=60),
) -> SbomPolicyExceptionDB:
    now = datetime.now(UTC)
    row = SbomPolicyExceptionDB(
        project_id=project.id,
        rule=RULE_PROHIBITED,
        subject=subject,
        reason="legacy integration",
        compensating_measures="network isolated",
        requested_at=now,
        status=status,
        decided_at=now if status != "pending" else None,
        expires_at=now + expires_in if expires_in is not None else None,
    )
    db.add(row)
    await db.flush()
    return row


def _request_body(subject: str = "crypto-js") -> dict[str, str]:
    return {
        "rule": RULE_PROHIBITED,
        "subject": subject,
        "reason": "Vendor SDK still requires it",
        "compensating_measures": "Only hashes public data",
    }


def _expiry(days: int) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


@pytest.mark.asyncio
async def test_user_role_can_read_findings(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    finding = await _finding(db_session, project)
    db_session.add(
        SbomPolicyProjectStatusDB(
            project_id=project.id,
            last_run_at=datetime.now(UTC),
            ok=False,
            error="dependency graph unavailable (403)",
            undetermined=[],
        )
    )
    await db_session.flush()
    await login("user")

    response = await client.get(FINDINGS)

    assert response.status_code == 200
    [item] = response.json()
    assert item["id"] == str(finding.id)
    assert item["project_name"] == "widget"
    assert item["status"] == "open"
    assert item["days_left"] in (19, 20)
    assert item["exception_id"] is None

    status = await client.get("/api/sbom/policy/status")
    assert status.status_code == 200
    assert status.json()["last_run_at"] is not None
    assert [p["project_name"] for p in status.json()["failed"]] == ["widget"]

    detail = await client.get(f"/api/sbom/projects/{project.id}/policy")
    assert detail.status_code == 200
    assert [f["subject"] for f in detail.json()["findings"]] == ["crypto-js"]
    assert detail.json()["status"]["ok"] is False
    assert detail.json()["exceptions"] == []

    assert (await client.get(EXCEPTIONS)).status_code == 200
    assert (await client.get(f"/api/sbom/projects/{uuid4()}/policy")).status_code == 404


@pytest.mark.asyncio
async def test_request_exception_requires_sbom_manage(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project)
    await login("user")

    response = await client.post(
        f"/api/sbom/projects/{project.id}/policy/exceptions", json=_request_body()
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_request_exception_manager_201_then_duplicate_409(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project)
    await login("manager")
    url = f"/api/sbom/projects/{project.id}/policy/exceptions"

    created = await client.post(url, json=_request_body())

    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "pending"
    assert body["active"] is False
    assert body["project_name"] == "widget"
    assert body["requested_by_name"] == "Manager Tester"
    assert body["decided_by_name"] is None
    assert body["expires_at"] is None

    duplicate = await client.post(url, json=_request_body())
    assert duplicate.status_code == 409

    short = await client.post(url, json={**_request_body(), "reason": "too short"})
    assert short.status_code == 400


@pytest.mark.asyncio
async def test_request_conflicts_with_active_exception_only(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project)
    await _exception(db_session, project, expires_in=timedelta(days=5))
    await login("manager")
    url = f"/api/sbom/projects/{project.id}/policy/exceptions"

    assert (await client.post(url, json=_request_body())).status_code == 409

    await _finding(db_session, project, "bcrypt-nodejs")
    await _exception(db_session, project, "bcrypt-nodejs", expires_in=timedelta(days=-1))
    assert (await client.post(url, json=_request_body("bcrypt-nodejs"))).status_code == 201


@pytest.mark.asyncio
async def test_request_for_unknown_finding_404(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project, "bcrypt-nodejs", status="resolved")
    await login("manager")
    url = f"/api/sbom/projects/{project.id}/policy/exceptions"

    assert (await client.post(url, json=_request_body("crypto-js"))).status_code == 404
    assert (await client.post(url, json=_request_body("bcrypt-nodejs"))).status_code == 404
    other = f"/api/sbom/projects/{uuid4()}/policy/exceptions"
    assert (await client.post(other, json=_request_body())).status_code == 404


@pytest.mark.asyncio
async def test_approve_admin_only_and_expiry_limit(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project)
    await login("manager")
    created = await client.post(
        f"/api/sbom/projects/{project.id}/policy/exceptions", json=_request_body()
    )
    exception_id = created.json()["id"]
    approve = f"{EXCEPTIONS}/{exception_id}/approve"

    assert (await client.post(approve, json={"expires_at": _expiry(30)})).status_code == 403

    await login("admin")
    assert (await client.post(approve, json={"expires_at": _expiry(200)})).status_code == 400
    assert (await client.post(approve, json={"note": "ok"})).status_code == 400
    assert (await client.post(approve, json={"expires_at": _expiry(-1)})).status_code == 400

    approved = await client.post(approve, json={"note": "Accepted", "expires_at": _expiry(180)})

    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["active"] is True
    assert body["decision_note"] == "Accepted"
    assert body["decided_by_name"] == "Admin Tester"
    assert body["requested_by_name"] == "Manager Tester"

    assert (await client.post(approve, json={"expires_at": _expiry(30)})).status_code == 409
    reject = f"{EXCEPTIONS}/{exception_id}/reject"
    assert (await client.post(reject, json={})).status_code == 409
    unknown = f"{EXCEPTIONS}/{uuid4()}/reject"
    assert (await client.post(unknown, json={})).status_code == 404

    findings = (await client.get(FINDINGS)).json()
    assert [(f["status"], f["exception_id"]) for f in findings] == [("excepted", exception_id)]
    active = (await client.get(EXCEPTIONS, params={"active": "true"})).json()
    assert [e["id"] for e in active] == [exception_id]
    assert (await client.get(EXCEPTIONS, params={"active": "false"})).json() == []


@pytest.mark.asyncio
async def test_reject_pending_exception(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project)
    pending = await _exception(db_session, project, status="pending", expires_in=None)
    await login("admin")

    response = await client.post(f"{EXCEPTIONS}/{pending.id}/reject", json={"note": "No"})

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["active"] is False
    assert response.json()["expires_at"] is None
    findings = (await client.get(FINDINGS)).json()
    assert [f["status"] for f in findings] == ["open"]


@pytest.mark.asyncio
async def test_expired_exception_shows_overdue_with_original_deadline(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    finding = await _finding(db_session, project, deadline_in=timedelta(days=-3))
    exception = await _exception(db_session, project, expires_in=timedelta(days=30))
    await login("admin")
    assert [f["status"] for f in (await client.get(FINDINGS)).json()] == ["excepted"]

    exception.expires_at = datetime.now(UTC) - timedelta(hours=1)
    await db_session.flush()

    [item] = (await client.get(FINDINGS)).json()
    assert item["status"] == "overdue"
    assert datetime.fromisoformat(item["deadline_at"]) == finding.deadline_at
    assert item["days_left"] < 0
    assert item["exception_id"] is None
    [listed] = (await client.get(EXCEPTIONS, params={"active": "false"})).json()
    assert listed["id"] == str(exception.id)
    assert listed["active"] is False


@pytest.mark.asyncio
async def test_active_exception_shows_excepted_and_not_in_coverage_count(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project, "crypto-js")
    await _finding(db_session, project, "bcrypt-nodejs", deadline_in=timedelta(days=-1))
    await _finding(db_session, project, "pycrypto")
    await _finding(
        db_session,
        project,
        "node",
        rule=RULE_RUNTIME,
        status="upcoming",
        deadline_in=timedelta(days=120),
    )
    await _finding(db_session, project, "python-jose", status="resolved")
    await _exception(db_session, project, "crypto-js")
    await login("admin")

    findings = (await client.get(FINDINGS)).json()

    assert [(f["subject"], f["status"]) for f in findings] == [
        ("bcrypt-nodejs", "overdue"),
        ("crypto-js", "excepted"),
        ("pycrypto", "open"),
        ("node", "upcoming"),
    ]
    [row] = (await client.get("/api/sbom/coverage")).json()
    assert row["open_findings"] == 2


@pytest.mark.asyncio
async def test_findings_hide_resolved_by_default(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    await _finding(db_session, project, "crypto-js")
    await _finding(db_session, project, "python-jose", status="resolved")
    await _finding(db_session, project, "node", rule=RULE_RUNTIME)
    await login("user")

    default = (await client.get(FINDINGS)).json()
    assert {f["subject"] for f in default} == {"crypto-js", "node"}

    resolved = (await client.get(FINDINGS, params={"status": "resolved"})).json()
    assert [f["subject"] for f in resolved] == ["python-jose"]
    by_rule = (await client.get(FINDINGS, params={"rule": RULE_RUNTIME})).json()
    assert [f["subject"] for f in by_rule] == ["node"]
    by_source = (await client.get(FINDINGS, params={"source": "deployed"})).json()
    assert by_source == []
    by_project = (await client.get(FINDINGS, params={"project_id": str(uuid4())})).json()
    assert by_project == []
    assert (await client.get(FINDINGS, params={"status": "bogus"})).status_code == 400
    assert (await client.get(FINDINGS, params={"rule": "bogus"})).status_code == 400
    assert (await client.get(FINDINGS, params={"source": "bogus"})).status_code == 400


@pytest.mark.asyncio
async def test_stored_upcoming_past_effective_date_reads_open_and_counts(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    # The job never got to flip it (its check kept failing): time alone makes it open.
    finding = await _finding(
        db_session,
        project,
        "node",
        rule=RULE_RUNTIME,
        status="upcoming",
        deadline_in=timedelta(days=80),
    )
    finding.effective_at = datetime.now(UTC) - timedelta(days=1)
    await db_session.flush()
    await login("admin")

    [item] = (await client.get(FINDINGS)).json()
    assert item["status"] == "open"
    assert [
        f["subject"] for f in (await client.get(FINDINGS, params={"status": "open"})).json()
    ] == ["node"]
    [row] = (await client.get("/api/sbom/coverage")).json()
    assert row["open_findings"] == 1


def _status_row(project: ProjectDB, *, ok: bool) -> SbomPolicyProjectStatusDB:
    return SbomPolicyProjectStatusDB(
        project_id=project.id,
        last_run_at=datetime.now(UTC),
        ok=ok,
        error=None if ok else "dependency graph unavailable (404)",
        undetermined=[],
    )


@pytest.mark.asyncio
async def test_status_lists_live_projects_the_check_did_not_cover(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    pending = ProjectDB(name="pending", code="PND", status=ProjectStatus.LIVE.value)
    never = ProjectDB(
        name="never", code="NVR", status=ProjectStatus.LIVE.value, github_repo="acme/never"
    )
    failed = ProjectDB(
        name="broken", code="BRK", status=ProjectStatus.LIVE.value, github_repo="acme/broken"
    )
    finished = ProjectDB(name="old", code="OLD", status=ProjectStatus.FINISHED.value)
    db_session.add_all([pending, never, failed, finished])
    await db_session.flush()
    db_session.add_all([_status_row(project, ok=True), _status_row(failed, ok=False)])
    await db_session.flush()
    await login("user")

    body = (await client.get("/api/sbom/policy/status")).json()

    assert [(p["project_name"], p["reason"]) for p in body["not_checked"]] == [
        ("never", "not_run"),
        ("pending", "no_repository"),
    ]
    assert [p["project_name"] for p in body["failed"]] == ["broken"]


@pytest.mark.asyncio
async def test_coverage_marks_projects_without_a_successful_check(
    client: AsyncClient, db_session: AsyncSession, login: Login, project: ProjectDB
) -> None:
    never = ProjectDB(
        name="never", code="NVR", status=ProjectStatus.LIVE.value, github_repo="acme/never"
    )
    failed = ProjectDB(
        name="broken", code="BRK", status=ProjectStatus.LIVE.value, github_repo="acme/broken"
    )
    db_session.add_all([never, failed])
    await db_session.flush()
    db_session.add_all([_status_row(project, ok=True), _status_row(failed, ok=False)])
    await db_session.flush()
    await login("user")

    rows = (await client.get("/api/sbom/coverage")).json()

    assert {r["project_name"]: r["policy_checked"] for r in rows} == {
        "widget": True,
        "never": False,
        "broken": False,
    }
    # No production SBOM: the check could only read the repository.
    assert {r["project_name"]: r["policy_scope"] for r in rows} == {
        "widget": "repository",
        "never": None,
        "broken": None,
    }
