"""Tests for per-project manual platform services."""

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.permissions.resolver import resolve_permissions
from tests.conftest import assign_roles, seed_roles

_seq = 0


async def _project(db: AsyncSession, status: ProjectStatus = ProjectStatus.LIVE) -> ProjectDB:
    global _seq
    _seq += 1
    project = ProjectDB(name=f"plat-{_seq}", code=f"PL{_seq}", status=status.value)
    db.add(project)
    await db.flush()
    return project


def _url(project: ProjectDB) -> str:
    return f"/api/sbom/projects/{project.id}/platform"


async def _search(client: AsyncClient, q: str, **params: str) -> dict:
    return (await client.get("/api/sbom/search", params={"q": q, **params})).json()


@pytest.mark.asyncio
async def test_platform_crud(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)

    created = await client.post(
        _url(project), json={"name": "PostgreSQL", "version": "16.2", "provider": "AWS RDS"}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "PostgreSQL"
    assert body["version"] == "16.2"
    assert body["project_id"] == str(project.id)

    listed = (await client.get(_url(project))).json()
    assert [r["id"] for r in listed] == [body["id"]]

    patched = await client.patch(
        f"/api/sbom/platform/{body['id']}", json={"version": "16.4", "notes": "upgraded"}
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == "16.4"
    assert patched.json()["notes"] == "upgraded"
    assert patched.json()["provider"] == "AWS RDS"

    assert (await client.delete(f"/api/sbom/platform/{body['id']}")).status_code == 204
    assert (await client.get(_url(project))).json() == []
    assert (await client.delete(f"/api/sbom/platform/{body['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_platform_unknown_project_and_service_404(client: AsyncClient) -> None:
    assert (await client.get(f"/api/sbom/projects/{uuid4()}/platform")).status_code == 404
    assert (
        await client.post(f"/api/sbom/projects/{uuid4()}/platform", json={"name": "x"})
    ).status_code == 404
    assert (
        await client.patch(f"/api/sbom/platform/{uuid4()}", json={"notes": "x"})
    ).status_code == 404


@pytest.mark.asyncio
async def test_platform_write_requires_manage(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    created = (await client.post(_url(project), json={"name": "Redis"})).json()
    roles = await seed_roles(db_session)
    user = UserDB(id=uuid4(), email="plain-plat@test.com", first_name="P", last_name="U")
    db_session.add(user)
    await db_session.flush()
    await assign_roles(db_session, user.id, [roles["user"].id])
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

    assert (await client.post(_url(project), json={"name": "Kafka"})).status_code == 403
    patch = await client.patch(f"/api/sbom/platform/{created['id']}", json={"notes": "x"})
    assert patch.status_code == 403
    assert (await client.delete(f"/api/sbom/platform/{created['id']}")).status_code == 403
    assert (await client.get(_url(project))).status_code == 200


@pytest.mark.asyncio
async def test_platform_duplicate_409(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    first = await client.post(_url(project), json={"name": "Postgres", "provider": "rds"})
    assert first.status_code == 201

    same = await client.post(_url(project), json={"name": "postgres", "provider": "rds"})
    assert same.status_code == 409
    other_provider = await client.post(_url(project), json={"name": "Postgres", "provider": "x"})
    assert other_provider.status_code == 201
    no_provider = await client.post(_url(project), json={"name": "Postgres"})
    assert no_provider.status_code == 201
    assert (await client.post(_url(project), json={"name": "POSTGRES"})).status_code == 409

    patch = await client.patch(
        f"/api/sbom/platform/{other_provider.json()['id']}", json={"provider": "rds"}
    )
    assert patch.status_code == 409


@pytest.mark.asyncio
async def test_platform_unknown_version_is_returned(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await client.post(_url(project), json={"name": "PostgreSQL"})

    result = await _search(client, "postgresql < 15")

    assert result["total"] == 1
    hit = result["items"][0]
    assert hit["source"] == "platform"
    assert hit["version_known"] is False
    assert hit["version"] is None
    assert hit["component"] == "platform"
    assert hit["environment_kind"] == "production"
    assert hit["project_id"] == str(project.id)
    assert hit["is_current"] is True


@pytest.mark.asyncio
async def test_platform_version_filter_applies_when_known(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await client.post(_url(project), json={"name": "PostgreSQL", "version": "16.2"})

    assert (await _search(client, "postgresql < 15"))["total"] == 0
    found = await _search(client, "postgresql >= 15")
    assert [(h["source"], h["version"], h["version_known"]) for h in found["items"]] == [
        ("platform", "16.2", True)
    ]
    assert (await _search(client, "postgres*"))["total"] == 1


@pytest.mark.asyncio
async def test_platform_hidden_for_non_live_in_current_search(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    finished = await _project(db_session, ProjectStatus.FINISHED)
    await client.post(_url(finished), json={"name": "PostgreSQL", "version": "16"})

    assert (await _search(client, "postgresql"))["total"] == 0
    history = await _search(client, "postgresql", include_history="true")
    assert [h["source"] for h in history["items"]] == ["platform"]


@pytest.mark.asyncio
async def test_platform_counts_toward_truncation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    for _ in range(3):
        project = await _project(db_session)
        await client.post(_url(project), json={"name": "Redis", "version": "7"})

    result = await _search(client, "redis", limit="2")

    assert result["total"] == 3
    assert result["truncated"] is True
    assert len(result["items"]) == 2
