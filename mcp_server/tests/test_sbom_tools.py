"""Tests for MCP SBOM tools — package search, project SBOMs and history."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomPlatformServiceDB,
    SbomRepositoryDB,
)
from mcp_server.data.base import override_mcp_user, override_session
from mcp_server.server import create_mcp_server

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def _parse(result) -> dict | list:
    return json.loads(result[0][0].text)


async def _document(
    db: AsyncSession,
    project: ProjectDB,
    repository_id: int,
    seq: int,
    components: list[tuple[str, str]],
    *,
    current: bool,
    received_at: datetime,
    environment: str = "production",
    fidelity: str = "exact",
) -> SbomDocumentDB:
    document = SbomDocumentDB(
        repository_id=repository_id,
        component="api",
        environment=environment,
        image="ghcr.io/acme/img",
        digest=f"sha256:{seq:064d}",
        commit_sha=f"{seq:040x}",
        ref="refs/heads/main",
        workflow_run_url="https://github.com/acme/x/actions/runs/1",
        generator="syft 1.4.1",
        spec_version="1.5",
        storage_key=f"sbom/{repository_id}/{seq}.cdx.json.gz",
        size_bytes=10,
        component_count=len(components),
        counts_by_type={"library": len(components)},
        licenses=[],
        received_at=received_at,
        fidelity=fidelity,
    )
    db.add(document)
    await db.flush()
    db.add(
        SbomDocumentProjectDB(document_id=document.id, project_id=project.id, is_current=current)
    )
    for name, version in components:
        db.add(
            SbomComponentDB(
                document_id=document.id,
                name=name,
                normalized_name=name.lower(),
                version=version,
                type="library",
                purl=f"pkg:generic/{name}@{version}",
                licenses=["MIT"],
            )
        )
    await db.flush()
    return document


@pytest_asyncio.fixture
async def seed_sbom(db_session: AsyncSession) -> dict:
    project = ProjectDB(
        name="Atlas", code="SB1", status=ProjectStatus.LIVE.value, github_repo="acme/atlas"
    )
    db_session.add(project)
    db_session.add(SbomRepositoryDB(repository_id=777, full_name="acme/atlas"))
    await db_session.flush()
    await _document(
        db_session, project, 777, 1, [("openssl", "3.0.10"), ("zlib", "1.3")],
        current=False, received_at=NOW - timedelta(days=5),
    )
    await _document(
        db_session, project, 777, 2, [("openssl", "3.0.16"), ("zlib", "1.3")],
        current=True, received_at=NOW,
    )
    await db_session.commit()
    return {"project_id": str(project.id)}


@pytest.mark.asyncio
async def test_sbom_search_returns_hits_with_url(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        result = await server.call_tool("sbom_search", {"package": "openssl"})
    data = _parse(result)
    assert data["total"] == 1
    assert data["truncated"] is False
    hit = data["items"][0]
    assert hit["version"] == "3.0.16"
    assert hit["project_name"] == "Atlas"
    assert hit["fidelity"] == "exact"
    assert hit["url"] == f"https://hub.vizzuality.com/projects/{seed_sbom['project_id']}/sbom"


@pytest.mark.asyncio
async def test_sbom_search_staging_opt_in(db_session, seed_sbom) -> None:
    project_id = seed_sbom["project_id"]
    project = await db_session.get(ProjectDB, UUID(project_id))
    await _document(
        db_session, project, 777, 3, [("openssl", "3.0.17")],
        current=True, received_at=NOW, environment="staging",
    )
    await db_session.commit()
    server = create_mcp_server()
    async with override_session(db_session):
        default = _parse(await server.call_tool("sbom_search", {"package": "openssl"}))
        staging = _parse(
            await server.call_tool(
                "sbom_search", {"package": "openssl", "include_staging": True}
            )
        )
    assert [h["version"] for h in default["items"]] == ["3.0.16"]
    assert default["items"][0]["environment_kind"] == "production"
    assert sorted(h["environment_kind"] for h in staging["items"]) == ["production", "staging"]


@pytest.mark.asyncio
async def test_sbom_search_version_constraint_and_history(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        current = _parse(await server.call_tool("sbom_search", {"package": "openssl < 3.0.15"}))
        history = _parse(
            await server.call_tool(
                "sbom_search", {"package": "openssl < 3.0.15", "include_history": True}
            )
        )
    assert current["total"] == 0
    assert [h["version"] for h in history["items"]] == ["3.0.10"]


@pytest.mark.asyncio
async def test_sbom_search_invalid_query_returns_error_json(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        data = _parse(await server.call_tool("sbom_search", {"package": "a*"}))
    assert "at least 2 characters" in data["error"]


@pytest.mark.asyncio
async def test_sbom_get_project_returns_documents_with_components(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        data = _parse(
            await server.call_tool("sbom_get_project", {"project_id": seed_sbom["project_id"]})
        )
    assert data["url"].endswith(f"/projects/{seed_sbom['project_id']}/sbom")
    assert len(data["documents"]) == 1
    doc = data["documents"][0]
    assert doc["is_current"] is True
    assert doc["components"]["total"] == 2
    assert [c["name"] for c in doc["components"]["items"]] == ["openssl", "zlib"]


@pytest.mark.asyncio
async def test_sbom_get_project_component_filter(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        data = _parse(
            await server.call_tool(
                "sbom_get_project",
                {"project_id": seed_sbom["project_id"], "component": "zli"},
            )
        )
    assert [c["name"] for c in data["documents"][0]["components"]["items"]] == ["zlib"]


@pytest.mark.asyncio
async def test_sbom_get_project_unknown_or_invalid_id_is_empty(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        unknown = _parse(await server.call_tool("sbom_get_project", {"project_id": str(uuid4())}))
        invalid = _parse(await server.call_tool("sbom_get_project", {"project_id": "nope"}))
        history = _parse(await server.call_tool("sbom_get_history", {"project_id": "nope"}))
    assert unknown["documents"] == []
    assert invalid["documents"] == []
    assert history["documents"] == []


@pytest.mark.asyncio
async def test_sbom_get_history_newest_first(db_session, seed_sbom) -> None:
    server = create_mcp_server()
    async with override_session(db_session):
        data = _parse(
            await server.call_tool(
                "sbom_get_history", {"project_id": seed_sbom["project_id"], "limit": 5}
            )
        )
    assert [d["is_current"] for d in data["documents"]] == [True, False]
    assert "components" not in data["documents"][0]


@pytest.mark.asyncio
async def test_sbom_tools_require_sbom_view(db_session, seed_sbom, restricted_user) -> None:
    server = create_mcp_server()
    args = {
        "sbom_search": {"package": "openssl"},
        "sbom_get_project": {"project_id": seed_sbom["project_id"]},
        "sbom_get_history": {"project_id": seed_sbom["project_id"]},
    }
    async with override_session(db_session), override_mcp_user(restricted_user):
        for tool, params in args.items():
            with pytest.raises(ToolError, match="Permission denied"):
                await server.call_tool(tool, params)


@pytest.mark.asyncio
async def test_sbom_get_project_includes_platform_services(db_session, seed_sbom) -> None:
    db_session.add(
        SbomPlatformServiceDB(
            project_id=UUID(seed_sbom["project_id"]),
            name="PostgreSQL",
            normalized_name="postgresql",
            version="16.2",
            provider="managed",
        )
    )
    await db_session.commit()
    server = create_mcp_server()
    async with override_session(db_session):
        data = _parse(
            await server.call_tool("sbom_get_project", {"project_id": seed_sbom["project_id"]})
        )
        unknown = _parse(await server.call_tool("sbom_get_project", {"project_id": str(uuid4())}))
        hits = _parse(await server.call_tool("sbom_search", {"package": "postgresql"}))
    assert [(p["name"], p["version"], p["provider"]) for p in data["platform_services"]] == [
        ("PostgreSQL", "16.2", "managed")
    ]
    assert unknown["platform_services"] == []
    assert [(h["source"], h["version_known"]) for h in hits["items"]] == [("platform", True)]


@pytest.mark.asyncio
async def test_sbom_outputs_carry_fidelity(db_session, seed_sbom) -> None:
    project = await db_session.get(ProjectDB, UUID(seed_sbom["project_id"]))
    await _document(
        db_session, project, 777, 3, [("curl", "8.0")],
        current=True, received_at=NOW, fidelity="rebuilt",
    )
    await db_session.commit()
    server = create_mcp_server()
    async with override_session(db_session):
        hits = _parse(await server.call_tool("sbom_search", {"package": "curl"}))
        current = _parse(
            await server.call_tool("sbom_get_project", {"project_id": seed_sbom["project_id"]})
        )
    assert hits["items"][0]["fidelity"] == "rebuilt"
    assert {d["fidelity"] for d in current["documents"]} == {"exact", "rebuilt"}
