"""GET /api/projects/{id}/closure-document — ISO 9001 §8.6 closure evidence."""

from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import TokenData, get_current_user
from app.core.models.client import ClientDB
from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.core.permissions.roles import ROLE_PERMISSIONS
from app.main import app
from app.modules.tracker.models.invoice import InvoiceDB


async def _finished_project(
    db: AsyncSession, *, finished_at: date | None, end_date: date = date(2026, 9, 30)
) -> ProjectDB:
    client = ClientDB(name="Nature Org", slug="nature-org")
    pm = UserDB(email="pm@example.com", first_name="Ana", last_name="Ruiz")
    db.add_all([client, pm])
    await db.flush()
    project = ProjectDB(
        name="Atlas",
        code="NAT.ATLAS.1",
        status="finished",
        currency="euro",
        client_id=client.id,
        project_manager_id=pm.id,
        start_date=date(2026, 1, 1),
        end_date=end_date,
        finished_at=finished_at,
    )
    db.add(project)
    await db.flush()
    db.add_all(
        [
            InvoiceDB(
                project_id=project.id,
                code="2026-3T-001",
                amount=Decimal("1500.50"),
                due_date=date(2026, 6, 30),
                invoiced_on=date(2026, 7, 2),
                milestone="Design",
                status="paid",
            ),
            InvoiceDB(
                project_id=project.id,
                code=None,
                amount=Decimal("2000"),
                due_date=date(2026, 9, 30),
                milestone="Launch",
                status="scheduled",
            ),
        ]
    )
    await db.commit()
    return project


@pytest.mark.asyncio
async def test_closed_project_gets_a_signed_document(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _finished_project(db_session, finished_at=date(2026, 10, 15))

    resp = await client.get(f"/api/projects/{project.id}/closure-document")

    assert resp.status_code == 200
    doc = resp.json()
    assert doc["project_name"] == "Atlas"
    assert doc["project_code"] == "NAT.ATLAS.1"
    assert doc["client_name"] == "Nature Org"
    assert doc["project_manager_name"] == "Ana Ruiz"
    assert (doc["start_date"], doc["end_date"]) == ("2026-01-01", "2026-09-30")
    assert doc["closure_date"] == "2026-10-15"
    assert doc["currency"] == "euro"
    assert doc["invoices"] == [
        {"code": "2026-3T-001", "milestone": "Design", "date": "2026-07-02", "amount": 1500.5},
        {"code": None, "milestone": "Launch", "date": "2026-09-30", "amount": 2000.0},
    ]
    assert doc["final_invoice_date"] == "2026-09-30"
    assert doc["signed_by"] == "David González de la Cámara"
    assert doc["signer_role"] == "Chief Executive Officer (CEO)"


@pytest.mark.asyncio
async def test_closure_date_falls_back_to_end_date(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _finished_project(db_session, finished_at=None)

    resp = await client.get(f"/api/projects/{project.id}/closure-document")

    assert resp.json()["closure_date"] == "2026-09-30"


@pytest.mark.asyncio
async def test_projects_closed_before_the_cutoff_have_none(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _finished_project(db_session, finished_at=date(2026, 5, 6))

    resp = await client.get(f"/api/projects/{project.id}/closure-document")

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_open_projects_have_none(client: AsyncClient, db_session: AsyncSession) -> None:
    project = ProjectDB(name="Open", status="live", currency="euro")
    db_session.add(project)
    await db_session.commit()

    resp = await client.get(f"/api/projects/{project.id}/closure-document")

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_unknown_project_is_404(client: AsyncClient) -> None:
    resp = await client.get("/api/projects/00000000-0000-0000-0000-000000000999/closure-document")

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_users_who_cannot_manage_the_tracker_are_refused(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _finished_project(db_session, finished_at=date(2026, 10, 15))

    async def plain_user() -> TokenData:
        perms = ROLE_PERMISSIONS["user"]
        return TokenData(user_id="00000000-0000-0000-0000-000000000022", permissions=sorted(perms))

    app.dependency_overrides[get_current_user] = plain_user
    try:
        resp = await client.get(f"/api/projects/{project.id}/closure-document")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert resp.status_code == 403
