"""Tests for the deployed and repository observation sources of the policy check."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from app.modules.sbom.policy.deployed_source import deployed_observations
from app.modules.sbom.policy.github_source import (
    RepositoryCheckError,
    RepositoryRateLimitedError,
    repository_observations,
)

GRAPH = json.loads((Path(__file__).parent / "fixtures" / "dependency_graph_sbom.json").read_text())
REPO = "acme/shop"
REPO_ID = 7700


def _github(
    files: dict[str, str],
    graph_status: int = 200,
    graph_headers: dict[str, str] | None = None,
    repo_status: int = 200,
    file_status: int = 200,
    truncated: bool = False,
    repo_body: dict[str, Any] | None = None,
    file_error: bool = False,
) -> httpx.AsyncClient:
    tree = [{"path": p, "type": "blob"} for p in files]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        assert request.headers["Authorization"] == "Bearer tok"
        if path == f"/repos/{REPO}/dependency-graph/sbom":
            return httpx.Response(graph_status, json=GRAPH, headers=graph_headers)
        if path == f"/repos/{REPO}":
            return httpx.Response(repo_status, json=repo_body or {"default_branch": "main"})
        if path == f"/repos/{REPO}/git/trees/main":
            return httpx.Response(200, json={"tree": tree, "truncated": truncated})
        prefix = f"/repos/{REPO}/contents/"
        if path.startswith(prefix) and path[len(prefix) :] in files:
            if file_error:
                raise httpx.ReadTimeout("slow", request=request)
            if file_status != 200:
                return httpx.Response(file_status)
            assert request.headers["Accept"] == "application/vnd.github.raw"
            return httpx.Response(200, text=files[path[len(prefix) :]])
        return httpx.Response(404)

    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.com"
    )


def _keys(observations: list[Any]) -> set[tuple[str, str, str | None, str]]:
    return {(o.kind, o.ecosystem_or_component, o.version, o.location) for o in observations}


@pytest.mark.asyncio
async def test_repository_observations_reads_graph_dockerfile_and_nvmrc() -> None:
    client = _github(
        {
            "Dockerfile": "FROM python:3.12-slim-bookworm\n",
            "web/Dockerfile": "FROM node:20-alpine3.19\n",
            "web/.nvmrc": "20\n",
        }
    )
    observations, undetermined = await repository_observations(client, "tok", REPO)
    keys = _keys(observations)
    assert ("package", "npm", "4.2.0", "dependency graph") in keys
    assert ("package", "pypi", "2.15.1", "dependency graph") in keys
    assert not any(o.ecosystem_or_component == "githubactions" for o in observations)
    assert ("runtime", "python", "3.12", "Dockerfile") in keys
    assert ("runtime", "debian", "12", "Dockerfile") in keys
    assert ("runtime", "node", "20", "web/Dockerfile") in keys
    assert ("runtime", "alpine", "3.19", "web/Dockerfile") in keys
    assert ("runtime", "node", "20", "web/.nvmrc") in keys
    assert {o.source for o in observations} == {"repository"}
    assert undetermined == []


@pytest.mark.asyncio
async def test_dependency_graph_404_raises_repository_check_error() -> None:
    client = _github({}, graph_status=404)
    with pytest.raises(RepositoryCheckError) as exc:
        await repository_observations(client, "tok", REPO)
    assert "404" in exc.value.reason


@pytest.mark.asyncio
async def test_server_error_raises_repository_check_error() -> None:
    client = _github({}, repo_status=500)
    with pytest.raises(RepositoryCheckError) as exc:
        await repository_observations(client, "tok", REPO)
    assert "500" in exc.value.reason


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 403, 500])
async def test_listed_file_fetch_failure_raises(status: int) -> None:
    client = _github({"web/Dockerfile": "FROM node:20\n"}, file_status=status)
    with pytest.raises(RepositoryCheckError) as exc:
        await repository_observations(client, "tok", REPO)
    assert "web/Dockerfile" in exc.value.reason
    assert str(status) in exc.value.reason


@pytest.mark.asyncio
async def test_listed_file_timeout_raises() -> None:
    client = _github({"Dockerfile": "FROM node:20\n"}, file_error=True)
    with pytest.raises(RepositoryCheckError):
        await repository_observations(client, "tok", REPO)


@pytest.mark.asyncio
async def test_truncated_tree_raises() -> None:
    client = _github({"Dockerfile": "FROM node:20\n"}, truncated=True)
    with pytest.raises(RepositoryCheckError) as exc:
        await repository_observations(client, "tok", REPO)
    assert "truncated" in exc.value.reason


@pytest.mark.asyncio
async def test_missing_default_branch_raises() -> None:
    client = _github({}, repo_body={"name": "shop"})
    with pytest.raises(RepositoryCheckError):
        await repository_observations(client, "tok", REPO)


@pytest.mark.asyncio
async def test_runtime_location_is_the_file_that_produced_the_version() -> None:
    client = _github(
        {
            "package.json": '{"engines": {"node": ">=20"}}',
            "pyproject.toml": "[project]\nname='x'\n",
            "runtime.txt": "python-3.11.4\n",
        }
    )
    observations, _ = await repository_observations(client, "tok", REPO)
    keys = _keys(observations)
    assert ("runtime", "node", "20", "package.json") in keys
    assert ("runtime", "python", "3.11.4", "runtime.txt") in keys


@pytest.mark.asyncio
async def test_unresolved_dockerfile_goes_to_undetermined() -> None:
    client = _github({"Dockerfile": "FROM ${BASE}\n"})
    observations, undetermined = await repository_observations(client, "tok", REPO)
    assert not [o for o in observations if o.kind == "runtime"]
    assert undetermined == [{"subject": "base system", "looked_at": ["Dockerfile"]}]


@pytest.mark.asyncio
async def test_package_json_without_engines_is_undetermined_node() -> None:
    client = _github({"package.json": '{"name": "shop"}'})
    _, undetermined = await repository_observations(client, "tok", REPO)
    assert undetermined == [{"subject": "node", "looked_at": ["package.json"]}]


@pytest.mark.asyncio
async def test_runtimes_pinned_by_the_dockerfile_are_not_undetermined() -> None:
    client = _github(
        {
            "Dockerfile": "FROM python:3.12-slim-bookworm\n",
            "pyproject.toml": "[project]\nname='x'\n",
            "web/Dockerfile": "FROM node:22-alpine3.21\n",
            "package.json": '{"name": "shop"}',
        }
    )
    observations, undetermined = await repository_observations(client, "tok", REPO)
    keys = _keys(observations)
    assert ("runtime", "python", "3.12", "Dockerfile") in keys
    assert ("runtime", "node", "22", "web/Dockerfile") in keys
    assert undetermined == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "headers"),
    [
        (403, {"x-ratelimit-remaining": "0"}),
        (429, {"x-ratelimit-remaining": "0"}),
        (429, {"retry-after": "60"}),
        (403, {"retry-after": "60"}),
    ],
)
async def test_rate_limit_raises_rate_limited_error(status: int, headers: dict[str, str]) -> None:
    client = _github({}, graph_status=status, graph_headers=headers)
    with pytest.raises(RepositoryRateLimitedError) as exc:
        await repository_observations(client, "tok", REPO)
    assert "rate limited" in exc.value.reason


@pytest.mark.asyncio
async def test_plain_403_is_not_rate_limited() -> None:
    client = _github({}, graph_status=403, graph_headers={"x-ratelimit-remaining": "4999"})
    with pytest.raises(RepositoryCheckError) as exc:
        await repository_observations(client, "tok", REPO)
    assert not isinstance(exc.value, RepositoryRateLimitedError)
    assert "403" in exc.value.reason


async def _document(
    db: AsyncSession,
    project: ProjectDB,
    environment: str,
    components: list[tuple[str, str, str, str]],
    current: bool = True,
) -> None:
    if await db.get(SbomRepositoryDB, REPO_ID) is None:
        db.add(SbomRepositoryDB(repository_id=REPO_ID, full_name=REPO))
        await db.flush()
    document = SbomDocumentDB(
        repository_id=REPO_ID,
        component="api",
        environment=environment,
        image="registry.example/acme/shop:1",
        digest="sha256:" + "b" * 64,
        commit_sha="e" * 40,
        ref="refs/heads/main",
        workflow_run_url="https://github.com/acme/shop/actions/runs/1",
        spec_version="1.5",
        storage_key="k",
        size_bytes=1,
        component_count=len(components),
        counts_by_type={},
        licenses=[],
    )
    db.add(document)
    await db.flush()
    db.add(
        SbomDocumentProjectDB(document_id=document.id, project_id=project.id, is_current=current)
    )
    for name, version, type_, purl in components:
        db.add(
            SbomComponentDB(
                document_id=document.id,
                name=name,
                normalized_name=name.lower(),
                version=version,
                type=type_,
                purl=purl,
                licenses=[],
            )
        )
    await db.flush()


@pytest.mark.asyncio
async def test_deployed_observations_reads_distro_and_packages(
    db_session: AsyncSession, default_program: str
) -> None:
    project = ProjectDB(name="shop", code="SRC1", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    await db_session.flush()
    await _document(
        db_session,
        project,
        "production",
        [
            (
                "openssl",
                "3.5.9-1~deb13u1",
                "library",
                "pkg:deb/debian/openssl@3.5.9-1~deb13u1?arch=amd64&distro=debian-13.8",
            ),
            ("pyjwt", "2.15.1", "library", "pkg:pypi/pyjwt@2.15.1"),
            ("node", "20.20.2", "generic", "pkg:generic/node@20.20.2"),
            ("python", "3.13.18", "binary", None),
            ("curl", "8.0", "library", "pkg:generic/curl@8.0"),
        ],
    )
    await _document(
        db_session,
        project,
        "staging",
        [("ubuntu-only", "1", "library", "pkg:deb/ubuntu/x@1?distro=ubuntu-24.04")],
    )
    observations = await deployed_observations(db_session, project.id)
    keys = _keys(observations)
    assert ("runtime", "debian", "13.8", "api") in keys
    assert ("package", "deb", "3.5.9-1~deb13u1", "api") in keys
    assert ("package", "pypi", "2.15.1", "api") in keys
    assert ("runtime", "node", "20.20.2", "api") in keys
    assert ("runtime", "python", "3.13.18", "api") in keys
    assert not any(o.ecosystem_or_component == "ubuntu" for o in observations)
    assert not any(o.name == "curl" for o in observations)
    assert {o.source for o in observations} == {"deployed"}


@pytest.mark.asyncio
async def test_deployed_observations_ignores_non_current_documents(
    db_session: AsyncSession, default_program: str
) -> None:
    project = ProjectDB(name="shop2", code="SRC2", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    await db_session.flush()
    await _document(
        db_session,
        project,
        "production",
        [("pyjwt", "2.15.1", "library", "pkg:pypi/pyjwt@2.15.1")],
        current=False,
    )
    assert await deployed_observations(db_session, project.id) == []
