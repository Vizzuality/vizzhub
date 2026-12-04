"""Tests for deploy environment mapping and collector component declarations."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.permissions.resolver import resolve_permissions
from app.modules.sbom.models import SbomDeployEventDB, SbomEnvironmentNameDB
from tests.conftest import assign_roles, seed_roles

_seq = 0


async def _project(db: AsyncSession, github_repo: str | None = "Acme/App") -> ProjectDB:
    global _seq
    _seq += 1
    project = ProjectDB(
        name=f"cc-{_seq}",
        code=f"CC{_seq}",
        status=ProjectStatus.LIVE.value,
        github_repo=github_repo,
    )
    db.add(project)
    await db.flush()
    return project


async def _env(
    db: AsyncSession,
    repo: str,
    name: str,
    *,
    repo_id: int = 1,
    seen_ago: timedelta = timedelta(0),
    target: str | None = None,
) -> SbomEnvironmentNameDB:
    row = SbomEnvironmentNameDB(
        repository_id=repo_id,
        repository_full_name=repo,
        name=name,
        target=target,
        deploy_count=2,
        last_seen_at=datetime.now(UTC) - seen_ago,
    )
    db.add(row)
    await db.flush()
    return row


async def _as_plain_user(client: AsyncClient, db: AsyncSession) -> None:
    roles = await seed_roles(db)
    user = UserDB(
        id=uuid4(), email=f"plain-{uuid4().hex[:6]}@test.com", first_name="P", last_name="U"
    )
    db.add(user)
    await db.flush()
    await assign_roles(db, user.id, [roles["user"].id])
    role_names, permissions = await resolve_permissions(db, str(user.id))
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


@pytest.mark.asyncio
async def test_environments_scoped_to_project_repo(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await _env(db_session, "acme/app", "Production", seen_ago=timedelta(days=2))
    await _env(db_session, "ACME/APP", "live", seen_ago=timedelta(hours=1), repo_id=1)
    await _env(db_session, "acme/other", "prod", repo_id=2)

    response = await client.get(f"/api/sbom/projects/{project.id}/environments")

    assert response.status_code == 200
    assert [e["name"] for e in response.json()] == ["live", "Production"]
    assert response.json()[0]["mode"] == "action"
    assert response.json()[0]["target"] is None


@pytest.mark.asyncio
async def test_environments_empty_without_repo_and_404_unknown(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session, github_repo=None)
    await _env(db_session, "acme/app", "live")

    assert (await client.get(f"/api/sbom/projects/{project.id}/environments")).json() == []
    assert (await client.get(f"/api/sbom/projects/{uuid4()}/environments")).status_code == 404


@pytest.mark.asyncio
async def test_manager_maps_environment(client: AsyncClient, db_session: AsyncSession) -> None:
    row = await _env(db_session, "acme/app", "live")

    response = await client.patch(
        f"/api/sbom/environments/{row.id}", json={"target": "production", "mode": "collector"}
    )

    assert response.status_code == 200
    assert response.json()["target"] == "production"
    assert response.json()["mode"] == "collector"

    cleared = await client.patch(
        f"/api/sbom/environments/{row.id}", json={"target": None, "mode": "action"}
    )
    assert cleared.json()["target"] is None
    assert (
        await client.patch(
            f"/api/sbom/environments/{row.id}", json={"target": "dev", "mode": "action"}
        )
    ).status_code == 400
    assert (
        await client.patch(
            f"/api/sbom/environments/{uuid4()}", json={"target": None, "mode": "action"}
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_plain_user_cannot_write(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    row = await _env(db_session, "acme/app", "live")
    await _as_plain_user(client, db_session)

    patch = await client.patch(
        f"/api/sbom/environments/{row.id}", json={"target": "production", "mode": "action"}
    )
    assert patch.status_code == 403
    create = await client.post(
        f"/api/sbom/projects/{project.id}/collector-components", json={"name": "api"}
    )
    assert create.status_code == 403
    assert (await client.get(f"/api/sbom/projects/{project.id}/environments")).status_code == 200


@pytest.mark.asyncio
async def test_remap_does_not_rewrite_existing_events(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    row = await _env(db_session, "acme/app", "live", target="production")
    event = SbomDeployEventDB(
        deployment_id=99,
        repository_id=1,
        repository_full_name="acme/app",
        environment="production",
        raw_environment="live",
        commit_sha="a" * 40,
        deployed_at=datetime.now(UTC),
    )
    db_session.add(event)
    await db_session.flush()

    response = await client.patch(
        f"/api/sbom/environments/{row.id}", json={"target": "ignored", "mode": "action"}
    )

    assert response.status_code == 200
    await db_session.refresh(event)
    assert event.environment == "production"


@pytest.mark.asyncio
async def test_collector_component_crud(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    url = f"/api/sbom/projects/{project.id}/collector-components"

    created = await client.post(
        url, json={"name": "api", "context": "backend", "dockerfile": "docker/Dockerfile.prod"}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["source"] == "rebuild"
    assert body["target"] is None

    assert [c["id"] for c in (await client.get(url)).json()] == [body["id"]]

    patched = await client.patch(
        f"/api/sbom/collector-components/{body['id']}",
        json={"name": "api", "context": "svc", "target": "runtime"},
    )
    assert patched.status_code == 200
    assert patched.json()["context"] == "svc"
    assert patched.json()["dockerfile"] == "docker/Dockerfile.prod"
    assert patched.json()["target"] == "runtime"

    assert (await client.delete(f"/api/sbom/collector-components/{body['id']}")).status_code == 204
    assert (await client.get(url)).json() == []
    assert (await client.delete(f"/api/sbom/collector-components/{body['id']}")).status_code == 404
    assert (
        await client.get(f"/api/sbom/projects/{uuid4()}/collector-components")
    ).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"name": "api", "context": "../x"},
        {"name": "api", "context": "a/../b"},
        {"name": "api", "context": "/abs"},
        {"name": "api", "dockerfile": "/etc/Dockerfile"},
        {"name": "api", "dockerfile": "x" * 256},
        {"name": "Bad_Name"},
        {"name": "-api"},
        {"name": "a" * 65},
        {"name": "api", "source": "registry"},
    ],
)
async def test_collector_component_validation_400(
    client: AsyncClient, db_session: AsyncSession, payload: dict
) -> None:
    project = await _project(db_session)
    response = await client.post(
        f"/api/sbom/projects/{project.id}/collector-components", json=payload
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_collector_component_lockfiles_source(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    url = f"/api/sbom/projects/{project.id}/collector-components"

    created = await client.post(
        url, json={"name": "client", "context": "client", "source": "lockfiles"}
    )
    assert created.status_code == 201
    assert created.json()["source"] == "lockfiles"

    patched = await client.patch(
        f"/api/sbom/collector-components/{created.json()['id']}",
        json={"name": "client", "source": "rebuild"},
    )
    assert patched.json()["source"] == "rebuild"


@pytest.mark.asyncio
async def test_collector_component_duplicate_409(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    url = f"/api/sbom/projects/{project.id}/collector-components"
    await client.post(url, json={"name": "api"})
    other = (await client.post(url, json={"name": "web"})).json()

    assert (await client.post(url, json={"name": "api"})).status_code == 409
    rename = await client.patch(
        f"/api/sbom/collector-components/{other['id']}", json={"name": "api"}
    )
    assert rename.status_code == 409
