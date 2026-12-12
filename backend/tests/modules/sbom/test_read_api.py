"""Tests for the SBOM read API (search, project view, coverage, downloads)."""

import gzip
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.permissions.resolver import resolve_permissions
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from app.modules.sbom.models.policy import SbomPolicyProjectStatusDB
from app.modules.sbom.services import storage
from tests.conftest import assign_roles, seed_roles

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
_seq = 0


def _next() -> int:
    global _seq
    _seq += 1
    return _seq


async def _project(
    db: AsyncSession,
    status: ProjectStatus = ProjectStatus.LIVE,
    name: str | None = None,
    repo: str | None = None,
) -> ProjectDB:
    n = _next()
    project = ProjectDB(
        name=name or f"proj-{n}",
        code=f"RD{n}",
        status=status.value,
        github_repo=repo if repo is not None else f"acme/repo{n}",
    )
    db.add(project)
    await db.flush()
    return project


async def _repo(db: AsyncSession, full_name: str, previous: str | None = None) -> SbomRepositoryDB:
    repo = SbomRepositoryDB(
        repository_id=10_000 + _next(), full_name=full_name, previous_full_name=previous
    )
    db.add(repo)
    await db.flush()
    return repo


async def _document(
    db: AsyncSession,
    project: ProjectDB,
    components: list[tuple[str, str | None]] | None = None,
    *,
    current: bool = True,
    component: str = "api",
    received_at: datetime = NOW,
    repo: SbomRepositoryDB | None = None,
    environment: str = "production",
    fidelity: str = "exact",
) -> SbomDocumentDB:
    repo = repo or await _repo(db, f"acme/doc{_next()}")
    n = _next()
    document = SbomDocumentDB(
        repository_id=repo.repository_id,
        component=component,
        environment=environment,
        image="ghcr.io/acme/img",
        digest=f"sha256:{n:064d}",
        commit_sha=f"{n:040x}",
        ref="refs/heads/main",
        workflow_run_url="https://github.com/acme/x/actions/runs/1",
        generator="syft 1.4.1",
        spec_version="1.5",
        storage_key=f"sbom/{repo.repository_id}/{n}.cdx.json.gz",
        size_bytes=10,
        component_count=len(components or []),
        counts_by_type={"library": len(components or [])},
        licenses=[],
        received_at=received_at,
        fidelity=fidelity,
    )
    db.add(document)
    await db.flush()
    db.add(
        SbomDocumentProjectDB(document_id=document.id, project_id=project.id, is_current=current)
    )
    for name, version in components or []:
        db.add(
            SbomComponentDB(
                document_id=document.id,
                name=name,
                normalized_name=name.lower().replace("_", "-").replace(".", "-"),
                version=version,
                type="library",
                purl=f"pkg:generic/{name}@{version}",
                licenses=["MIT"],
            )
        )
    await db.flush()
    return document


def _bom(components: list[dict[str, Any]]) -> bytes:
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "components": components}
    return gzip.compress(json.dumps(bom).encode())


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    blobs: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "get_sbom", lambda key: blobs[key])
    return blobs


@pytest.mark.asyncio
async def test_search_current_only_by_default(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("requests", "2.31.0")], current=False)
    await _document(db_session, project, [("requests", "2.32.0")], component="web")

    hits = (await client.get("/api/sbom/search", params={"q": "requests"})).json()["items"]

    assert [(h["version"], h["is_current"], h["component"]) for h in hits] == [
        ("2.32.0", True, "web")
    ]
    assert hits[0]["project_id"] == str(project.id)


@pytest.mark.asyncio
async def test_search_include_history(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("requests", "2.31.0")], current=False)
    await _document(db_session, project, [("requests", "2.32.0")])

    hits = (
        await client.get("/api/sbom/search", params={"q": "requests", "include_history": "true"})
    ).json()["items"]

    assert sorted((h["version"], h["is_current"]) for h in hits) == [
        ("2.31.0", False),
        ("2.32.0", True),
    ]


@pytest.mark.asyncio
async def test_search_version_range(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("openssl", "3.0.11-1")], component="a")
    await _document(db_session, project, [("openssl", "3.2.0")], component="b")

    hits = (await client.get("/api/sbom/search", params={"q": "openssl<3.1"})).json()["items"]
    assert [h["version"] for h in hits] == ["3.0.11-1"]

    hits = (await client.get("/api/sbom/search", params={"q": "openssl>=3.1"})).json()["items"]
    assert [h["version"] for h in hits] == ["3.2.0"]


@pytest.mark.asyncio
async def test_search_name_at_version_and_purl(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("lodash", "4.17.21")], component="a")
    await _document(db_session, project, [("lodash", "4.17.20")], component="b")

    for q in ("lodash@4.17.21", "pkg:npm/lodash@4.17.21", "pkg:npm/lodash@4.17.21?x=1"):
        hits = (await client.get("/api/sbom/search", params={"q": q})).json()["items"]
        assert [(h["package"], h["version"]) for h in hits] == [("lodash", "4.17.21")], q

    hits = (await client.get("/api/sbom/search", params={"q": "pkg:npm/lodash"})).json()["items"]
    assert sorted(h["version"] for h in hits) == ["4.17.20", "4.17.21"]


@pytest.mark.asyncio
async def test_search_prefix_and_bad_query(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("libssl3", "1"), ("libc6", "2"), ("zlib", "1")])

    hits = (await client.get("/api/sbom/search", params={"q": "lib*"})).json()["items"]
    assert sorted(h["package"] for h in hits) == ["libc6", "libssl3"]

    assert (await client.get("/api/sbom/search", params={"q": "<<"})).status_code == 400


@pytest.mark.asyncio
async def test_search_case_and_spacing(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("Flask_Login", "0.6.3")])

    for q in ("flask-login", "FLASK_LOGIN", "flask.login", "  flask-login  >= 0.6 "):
        hits = (await client.get("/api/sbom/search", params={"q": q})).json()["items"]
        assert [h["package"] for h in hits] == ["Flask_Login"], q


@pytest.mark.asyncio
async def test_search_excludes_non_live_from_current(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    live = await _project(db_session)
    finished = await _project(db_session, ProjectStatus.FINISHED)
    await _document(db_session, live, [("requests", "1")])
    await _document(db_session, finished, [("requests", "1")])

    hits = (await client.get("/api/sbom/search", params={"q": "requests"})).json()["items"]
    assert [h["project_id"] for h in hits] == [str(live.id)]

    hits = (
        await client.get("/api/sbom/search", params={"q": "requests", "include_history": "true"})
    ).json()["items"]
    assert len(hits) == 2


@pytest.mark.asyncio
async def test_project_current_shows_delivery_sbom_for_finished_project(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    finished = await _project(db_session, ProjectStatus.FINISHED)
    current = await _document(db_session, finished, [("a", "1")])
    await _document(db_session, finished, [("a", "0")], current=False)

    response = await client.get(f"/api/sbom/projects/{finished.id}")

    assert response.status_code == 200
    body = response.json()
    assert [d["id"] for d in body] == [str(current.id)]
    assert body[0]["component_count"] == 1
    assert body[0]["is_current"] is True

    history = (await client.get(f"/api/sbom/projects/{finished.id}/history")).json()
    assert len(history) == 2


@pytest.mark.asyncio
async def test_components_filters_and_pagination(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    names = [(f"pkg-{i:02d}", "1") for i in range(5)]
    document = await _document(db_session, project, names)
    url = f"/api/sbom/documents/{document.id}/components"

    page = (await client.get(url, params={"page": 2, "page_size": 2})).json()
    assert page["total"] == 5
    assert [i["name"] for i in page["items"]] == ["pkg-02", "pkg-03"]
    assert page["page"] == 2 and page["page_size"] == 2

    assert (await client.get(url, params={"search": "PKG-0_"})).json()["total"] == 0
    assert (await client.get(url, params={"search": "pkg-03"})).json()["total"] == 1
    assert (await client.get(url, params={"type": "application"})).json()["total"] == 0
    assert (await client.get(url, params={"license": "MIT"})).json()["total"] == 5
    assert (await client.get(url, params={"license": "GPL"})).json()["total"] == 0
    assert (await client.get(url, params={"page_size": 500})).status_code == 400


@pytest.mark.asyncio
async def test_coverage_statuses(client: AsyncClient, db_session: AsyncSession) -> None:
    ok = await _project(db_session, name="a-ok")
    missing = await _project(db_session, name="b-missing")
    never = await _project(db_session, name="c-never")
    ok_nodeploy = await _project(db_session, name="d-nodeploy")
    await _project(db_session, ProjectStatus.FINISHED, name="e-finished")
    await _project(db_session, name="f-norepo", repo="")
    unlinked = await _project(db_session, name="g-nolink")
    unlinked.github_repo = None
    await db_session.flush()

    repo_ok = await _repo(db_session, ok.github_repo or "")
    repo_missing = await _repo(db_session, missing.github_repo or "")
    await _document(db_session, ok, [("a", "1")], received_at=NOW, repo=repo_ok)
    await _document(db_session, ok_nodeploy, [("a", "1")], received_at=NOW - timedelta(days=1))
    await _document(db_session, missing, [("a", "1")], received_at=NOW - timedelta(days=9))
    for repo, status, hours in (
        (repo_ok, "ok", 1),
        (repo_missing, "missing", 2),
    ):
        db_session.add(
            SbomDeployEventDB(
                deployment_id=_next(),
                repository_id=repo.repository_id,
                repository_full_name=repo.full_name,
                environment="production",
                commit_sha="e" * 40,
                deployed_at=NOW - timedelta(hours=hours),
                status=status,
            )
        )
    await db_session.flush()

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["a-ok"]["status"] == "ok"
    assert rows["a-ok"]["last_deploy_at"] is not None and rows["a-ok"]["last_sbom_at"] is not None
    assert rows["b-missing"]["status"] == "missing"
    assert rows["c-never"]["status"] == "never"
    assert rows["c-never"]["last_sbom_at"] is None
    assert rows["d-nodeploy"]["status"] == "ok"
    assert rows["d-nodeploy"]["last_deploy_at"] is None
    assert "e-finished" not in rows and "g-nolink" not in rows
    assert never.id == UUID(rows["c-never"]["project_id"])


@pytest.mark.asyncio
async def test_platform_document_alone_does_not_count_in_coverage(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session, name="p-platform-only")
    repo = await _repo(db_session, project.github_repo or "")
    await _document(db_session, project, [("pg", "16")], component="platform", repo=repo)

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["p-platform-only"]["status"] == "never"
    assert rows["p-platform-only"]["last_sbom_at"] is None


@pytest.mark.asyncio
async def test_coverage_reports_staging_separately(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    prod_only = await _project(db_session, name="s-prod-only")
    both = await _project(db_session, name="s-both")
    staging_missing = await _project(db_session, name="s-staging-missing")
    staging_only = await _project(db_session, name="s-staging-only")
    repos = {}
    for project in (prod_only, both, staging_missing, staging_only):
        repos[project.name] = await _repo(db_session, project.github_repo or "")
    await _document(db_session, prod_only, [("a", "1")], repo=repos["s-prod-only"])
    await _document(db_session, both, [("a", "1")], repo=repos["s-both"])
    await _document(
        db_session,
        both,
        [("a", "1")],
        repo=repos["s-both"],
        environment="staging-eu",
        received_at=NOW - timedelta(days=2),
    )
    await _document(
        db_session,
        staging_only,
        [("a", "1")],
        repo=repos["s-staging-only"],
        environment="staging",
    )
    for name, environment, status in (
        ("s-staging-missing", "staging", "missing"),
        ("s-both", "staging-eu", "ok"),
    ):
        repo = repos[name]
        db_session.add(
            SbomDeployEventDB(
                deployment_id=_next(),
                repository_id=repo.repository_id,
                repository_full_name=repo.full_name,
                environment=environment,
                commit_sha="e" * 40,
                deployed_at=NOW - timedelta(hours=3),
                status=status,
            )
        )
    await db_session.flush()

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["s-prod-only"]["staging_status"] is None
    assert rows["s-prod-only"]["status"] == "ok"
    assert rows["s-both"]["status"] == "ok"
    assert rows["s-both"]["staging_status"] == "ok"
    assert rows["s-both"]["staging_last_deploy_at"] is not None
    assert rows["s-both"]["staging_last_sbom_at"] is not None
    assert rows["s-both"]["last_deploy_at"] is None
    assert rows["s-staging-missing"]["staging_status"] == "missing"
    assert rows["s-staging-missing"]["status"] == "never"
    assert rows["s-staging-only"]["staging_status"] == "ok"
    assert rows["s-staging-only"]["status"] == "never"
    assert rows["s-staging-only"]["last_sbom_at"] is None


@pytest.mark.asyncio
async def test_coverage_flags_renamed_repo(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session, repo="Acme/Old-Name")
    repo = await _repo(db_session, "acme/new-name", previous="acme/old-name")
    await _document(db_session, project, [("a", "1")], repo=repo)

    rows = (await client.get("/api/sbom/coverage")).json()

    row = next(r for r in rows if r["project_id"] == str(project.id))
    assert row["repo_renamed_to"] == "acme/new-name"
    assert row["status"] == "ok"


@pytest.mark.asyncio
async def test_download_requires_export(client: AsyncClient, db_session: AsyncSession) -> None:
    roles = await seed_roles(db_session)
    user = UserDB(id=uuid4(), email="plain@test.com", first_name="Plain", last_name="User")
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
    project = await _project(db_session)
    document = await _document(db_session, project, [("a", "1")])

    assert (await client.get(f"/api/sbom/documents/{document.id}/download")).status_code == 403
    assert (await client.get(f"/api/sbom/projects/{project.id}/download")).status_code == 403
    assert (await client.get(f"/api/sbom/projects/{project.id}")).status_code == 200


@pytest.mark.asyncio
async def test_download_cyclonedx_and_spdx_shape(
    client: AsyncClient, db_session: AsyncSession, stored: dict[str, bytes]
) -> None:
    project = await _project(db_session)
    document = await _document(db_session, project, [("a", "1")], component="api server")
    components = [
        {
            "type": "library",
            "name": "requests",
            "version": "2.31.0",
            "purl": "pkg:pypi/requests@2.31.0",
        }
    ]
    stored[document.storage_key] = _bom(components)
    url = f"/api/sbom/documents/{document.id}/download"
    short = document.commit_sha[:7]

    cdx = await client.get(url)
    assert cdx.status_code == 200
    assert cdx.json()["bomFormat"] == "CycloneDX"
    assert (
        f'filename="{project.code}-api-server-production-{short}.cdx.json"'
        in cdx.headers["content-disposition"]
    )

    spdx = await client.get(url, params={"format": "spdx"})
    assert spdx.status_code == 200
    assert f"{short}.spdx.json" in spdx.headers["content-disposition"]
    body = spdx.json()
    assert body["spdxVersion"] == "SPDX-2.3"
    assert body["packages"][0]["name"] == "requests"

    assert (await client.get(url, params={"format": "xml"})).status_code == 400
    assert (await client.get(f"/api/sbom/documents/{uuid4()}/download")).status_code == 404


@pytest.mark.asyncio
async def test_project_zip_contains_each_current_document(
    client: AsyncClient, db_session: AsyncSession, stored: dict[str, bytes]
) -> None:
    project = await _project(db_session)
    api = await _document(db_session, project, [("a", "1")], component="api")
    web = await _document(db_session, project, [("a", "1")], component="web")
    old = await _document(db_session, project, [("a", "1")], component="old", current=False)
    for doc in (api, web, old):
        stored[doc.storage_key] = _bom([{"type": "library", "name": "a", "version": "1"}])

    response = await client.get(
        f"/api/sbom/projects/{project.id}/download", params={"format": "spdx"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = sorted(archive.namelist())
        assert names == sorted(
            [
                f"{project.code}-api-production-{api.commit_sha[:7]}.spdx.json",
                f"{project.code}-web-production-{web.commit_sha[:7]}.spdx.json",
            ]
        )
        assert json.loads(archive.read(names[0]))["spdxVersion"] == "SPDX-2.3"


@pytest.mark.asyncio
async def test_search_reports_truncation(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    for i in range(5):
        await _document(db_session, project, [("requests", f"2.{i}")], component=f"c{i}")

    body = (await client.get("/api/sbom/search", params={"q": "requests", "limit": 3})).json()
    assert (len(body["items"]), body["total"], body["truncated"]) == (3, 5, True)

    body = (await client.get("/api/sbom/search", params={"q": "requests<2.2", "limit": 1})).json()
    assert (len(body["items"]), body["total"], body["truncated"]) == (1, 2, True)

    body = (await client.get("/api/sbom/search", params={"q": "requests"})).json()
    assert (len(body["items"]), body["total"], body["truncated"]) == (5, 5, False)

    assert (await client.get("/api/sbom/search", params={"q": "r", "limit": 0})).status_code == 400


@pytest.mark.asyncio
async def test_search_rejects_short_prefix(client: AsyncClient) -> None:
    for q in ("*", "a*"):
        assert (await client.get("/api/sbom/search", params={"q": q})).status_code == 400
    assert (await client.get("/api/sbom/search", params={"q": "ab*"})).status_code == 200


@pytest.mark.asyncio
async def test_components_unknown_document_404(client: AsyncClient) -> None:
    response = await client.get(f"/api/sbom/documents/{uuid4()}/components")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_download_storage_unavailable_returns_502(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await _project(db_session)
    document = await _document(db_session, project, [("a", "1")])

    def boom(key: str) -> bytes:
        raise OSError("NoSuchKey")

    monkeypatch.setattr(storage, "get_sbom", boom)

    single = await client.get(f"/api/sbom/documents/{document.id}/download")
    zipped = await client.get(f"/api/sbom/projects/{project.id}/download")

    assert single.status_code == 502
    assert zipped.status_code == 502


@pytest.mark.asyncio
async def test_search_staging_opt_in(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("requests", "2.31.0")], environment="production")
    await _document(db_session, project, [("requests", "2.30.0")], environment="staging-eu")
    await _document(
        db_session, project, [("requests", "2.29.0")], environment="staging", current=False
    )

    default = (await client.get("/api/sbom/search", params={"q": "requests"})).json()
    history = (
        await client.get("/api/sbom/search", params={"q": "requests", "include_history": "true"})
    ).json()
    staging = (
        await client.get("/api/sbom/search", params={"q": "requests", "include_staging": "true"})
    ).json()
    both = (
        await client.get(
            "/api/sbom/search",
            params={"q": "requests", "include_staging": "true", "include_history": "true"},
        )
    ).json()

    assert [h["version"] for h in default["items"]] == ["2.31.0"]
    assert default["items"][0]["environment_kind"] == "production"
    assert [h["version"] for h in history["items"]] == ["2.31.0"]
    assert sorted(h["version"] for h in staging["items"]) == ["2.30.0", "2.31.0"]
    assert {h["environment"]: h["environment_kind"] for h in staging["items"]} == {
        "production": "production",
        "staging-eu": "staging",
    }
    assert len(both["items"]) == 3


@pytest.mark.asyncio
async def test_project_current_orders_production_first(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await _document(db_session, project, component="a", environment="staging", received_at=NOW)
    await _document(
        db_session,
        project,
        component="z",
        environment="production-eu",
        received_at=NOW - timedelta(days=2),
    )
    await _document(
        db_session,
        project,
        component="m",
        environment="production",
        received_at=NOW - timedelta(days=1),
    )

    rows = (await client.get(f"/api/sbom/projects/{project.id}")).json()
    history = (await client.get(f"/api/sbom/projects/{project.id}/history")).json()

    expected = [("production", "m"), ("production", "z"), ("staging", "a")]
    assert [(r["environment_kind"], r["component"]) for r in rows] == expected
    assert [r["component"] for r in history] == ["a", "m", "z"]
    limited = (await client.get(f"/api/sbom/projects/{project.id}/history?limit=1")).json()
    assert [r["component"] for r in limited] == ["a"]


@pytest.mark.asyncio
async def test_project_zip_is_production_only(
    client: AsyncClient, db_session: AsyncSession, stored: dict[str, bytes]
) -> None:
    project = await _project(db_session)
    prod = await _document(db_session, project, [("a", "1")], component="api")
    stg = await _document(db_session, project, [("a", "1")], component="api", environment="staging")
    for doc in (prod, stg):
        stored[doc.storage_key] = _bom([{"type": "library", "name": "a", "version": "1"}])

    response = await client.get(f"/api/sbom/projects/{project.id}/download")
    single = await client.get(f"/api/sbom/documents/{stg.id}/download")

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == [
            f"{project.code}-api-production-{prod.commit_sha[:7]}.cdx.json"
        ]
    assert single.status_code == 200


@pytest.mark.asyncio
async def test_coverage_reports_least_exact_fidelity(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    mixed = await _project(db_session, name="a-mixed")
    exact = await _project(db_session, name="b-exact")
    await _project(db_session, name="c-none")
    await _document(db_session, mixed, component="api", fidelity="exact")
    await _document(db_session, mixed, component="worker", fidelity="rebuilt")
    await _document(db_session, mixed, component="web", fidelity="approximated", current=False)
    await _document(db_session, exact, component="api")

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["a-mixed"]["fidelity"] == "rebuilt"
    assert rows["b-exact"]["fidelity"] == "exact"
    assert rows["c-none"]["fidelity"] is None


@pytest.mark.asyncio
async def test_coverage_policy_scope_is_deployed_only_with_a_current_production_sbom(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    deployed = await _project(db_session, name="a-deployed")
    staging_only = await _project(db_session, name="b-staging")
    await _document(db_session, deployed)
    await _document(db_session, staging_only, environment="staging")
    for project in (deployed, staging_only):
        db_session.add(
            SbomPolicyProjectStatusDB(
                project_id=project.id, last_run_at=NOW, ok=True, error=None, undetermined=[]
            )
        )
    await db_session.flush()

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["a-deployed"]["policy_scope"] == "deployed"
    assert rows["b-staging"]["policy_scope"] == "repository"


@pytest.mark.asyncio
async def test_project_current_summary_includes_fidelity(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session)
    await _document(db_session, project, fidelity="approximated")
    body = (await client.get(f"/api/sbom/projects/{project.id}")).json()
    assert body[0]["fidelity"] == "approximated"


@pytest.mark.asyncio
async def test_search_hits_carry_fidelity(client: AsyncClient, db_session: AsyncSession) -> None:
    project = await _project(db_session)
    await _document(db_session, project, [("requests", "2.32.0")], fidelity="rebuilt")
    hits = (await client.get("/api/sbom/search", params={"q": "requests"})).json()["items"]
    assert [h["fidelity"] for h in hits] == ["rebuilt"]


@pytest.mark.asyncio
async def test_coverage_fidelity_ignores_staging_and_platform_documents(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    project = await _project(db_session, name="a-rollup")
    await _document(db_session, project, component="api", fidelity="exact")
    await _document(
        db_session, project, component="api", environment="staging", fidelity="approximated"
    )
    await _document(db_session, project, component="platform", fidelity="approximated")

    rows = {r["project_name"]: r for r in (await client.get("/api/sbom/coverage")).json()}

    assert rows["a-rollup"]["fidelity"] == "exact"
