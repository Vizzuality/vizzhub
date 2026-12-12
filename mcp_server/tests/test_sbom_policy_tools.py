"""Tests for MCP SBOM policy tools — candidates, rules, findings, history and queued writes."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
import pytest_asyncio
from mcp.server.fastmcp.exceptions import ToolError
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
from mcp_server.auth.service_access import SERVICE_MCP_PERMISSIONS
from mcp_server.data.base import McpUserContext, override_mcp_user, override_session
from mcp_server.server import create_mcp_server

PERSON_FIELDS = ("decided_by_name", "added_by_name", "actor_name")
SERVICE_CTX = McpUserContext(
    user_id="service:cerebro",
    email="",
    roles=[],
    permissions=list(SERVICE_MCP_PERMISSIONS),
    is_service=True,
)


def _parse(result) -> dict:
    return json.loads(result[0][0].text)


@pytest_asyncio.fixture
async def admin(db_session: AsyncSession) -> tuple[UserDB, McpUserContext]:
    user = UserDB(email="policy-admin@example.com", name="Policy Admin")
    db_session.add(user)
    await db_session.flush()
    ctx = McpUserContext(
        user_id=str(user.id), email=user.email, roles=["admin"], permissions=["*"]
    )
    return user, ctx


@pytest_asyncio.fixture
async def seed(db_session: AsyncSession, admin) -> dict:
    user, _ = admin
    now = datetime.now(UTC)
    project = ProjectDB(
        name="Atlas", code="POL", status=ProjectStatus.LIVE.value, github_repo="acme/atlas"
    )
    pending = SbomPolicyCandidateDB(
        ecosystem="npm",
        name="crypto-js",
        display_name="crypto-js",
        signals=[{"kind": "deprecated", "detail": "Deprecated upstream", "url": None}],
        evidence=[],
        projects=[{"project_name": "Atlas"}],
        status="pending",
    )
    decided = SbomPolicyCandidateDB(
        ecosystem="pypi",
        name="pycrypto",
        display_name="pycrypto",
        signals=[],
        evidence=[],
        projects=[],
        status="dismissed",
        decided_by_id=user.id,
        decided_at=now,
        note="transitive only",
    )
    library = SbomPolicyProhibitedLibraryDB(
        ecosystem="npm",
        name="left-pad",
        display_name="left-pad",
        replacement="String.prototype.padStart",
        reason="abandoned",
        origin="manual",
        added_by_id=user.id,
        added_at=now,
    )
    db_session.add_all([project, pending, decided, library])
    db_session.add_all(
        SbomPolicySupportWindowDB(
            component="node",
            line=line,
            end_of_support=end,
            source="endoflife.date",
            refreshed_at=now,
        )
        for line, end in (("12", date(2022, 4, 30)), ("16", date(2023, 9, 11)), ("24", None))
    )
    await db_session.flush()
    db_session.add(
        SbomPolicyFindingDB(
            project_id=project.id,
            rule="unsupported_runtime",
            subject="node",
            detected_version="16.20.2",
            locations=[".nvmrc"],
            source="repository",
            status="open",
            first_detected_at=now,
            effective_at=now,
            deadline_at=now + timedelta(days=30),
            last_seen_at=now,
        )
    )
    db_session.add_all(
        [
            SbomPolicyCatalogChangeDB(
                at=now, actor_id=user.id, action="library_added", subject="npm:left-pad", detail="d"
            ),
            SbomPolicyCatalogChangeDB(
                at=now - timedelta(minutes=1),
                actor_id=None,
                action="window_added",
                subject="node 24",
                detail="d",
            ),
        ]
    )
    await db_session.commit()
    return {
        "project_id": str(project.id),
        "candidate_id": str(pending.id),
        "library_id": str(library.id),
    }


def _assert_no_people(data: object) -> None:
    text = json.dumps(data)
    assert "Policy Admin" not in text
    assert "policy-admin@" not in text
    for field in PERSON_FIELDS:
        assert f'"{field}"' not in text


@pytest.mark.asyncio
async def test_policy_reads_carry_no_person_names(db_session, seed, admin) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(admin[1]):
        candidates = _parse(await server.call_tool("sbom_list_candidates", {"status": "all"}))
        rules = _parse(await server.call_tool("sbom_get_rules", {}))
        history = _parse(await server.call_tool("sbom_get_rules_history", {}))
    assert {c["name"] for c in candidates["items"]} == {"crypto-js", "pycrypto"}
    assert [lib["name"] for lib in rules["prohibited"]] == ["left-pad"]
    assert [(c["subject"], c["origin"]) for c in history["items"]] == [
        ("npm:left-pad", "people"),
        ("node 24", "refresh"),
    ]
    for data in (candidates, rules, history):
        _assert_no_people(data)


@pytest.mark.asyncio
async def test_rules_fold_old_unused_lines_and_filter_libraries(db_session, seed, admin) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(admin[1]):
        default = _parse(await server.call_tool("sbom_get_rules", {}))
        everything = _parse(await server.call_tool("sbom_get_rules", {"include_older": True}))
        pypi = _parse(await server.call_tool("sbom_get_rules", {"ecosystem": "pypi"}))
        by_name = _parse(await server.call_tool("sbom_get_rules", {"query": "LEFT"}))
    # 16 ended long ago but a live project still runs it; 12 is old and unused.
    assert {(w["line"], w["in_use"]) for w in default["windows"]} == {("16", True), ("24", False)}
    assert default["older_lines_hidden"] == 1
    assert {w["line"] for w in everything["windows"]} == {"12", "16", "24"}
    assert pypi["prohibited"] == []
    assert [lib["name"] for lib in by_name["prohibited"]] == ["left-pad"]


@pytest.mark.asyncio
async def test_findings_and_history_filters(db_session, seed, admin) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(admin[1]):
        findings = _parse(await server.call_tool("sbom_list_findings", {}))
        none = _parse(await server.call_tool("sbom_list_findings", {"rule": "prohibited_library"}))
        bad = _parse(await server.call_tool("sbom_list_findings", {"project_id": "nope"}))
        refresh = _parse(
            await server.call_tool("sbom_get_rules_history", {"origin": "refresh"})
        )
        paged = _parse(
            await server.call_tool("sbom_get_rules_history", {"page": 2, "page_size": 1})
        )
    assert [f["subject"] for f in findings["items"]] == ["node"]
    assert findings["items"][0]["url"].endswith(f"/projects/{seed['project_id']}/sbom")
    assert none["items"] == []
    assert "Invalid project_id" in bad["error"]
    assert [c["subject"] for c in refresh["items"]] == ["node 24"]
    assert paged["total"] == 2 and [c["subject"] for c in paged["items"]] == ["node 24"]


@pytest.mark.asyncio
async def test_service_identity_reads_policy_without_people(db_session, seed) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(SERVICE_CTX):
        names = {t.name for t in await server.list_tools()}
        candidates = _parse(await server.call_tool("sbom_list_candidates", {"status": "all"}))
        history = _parse(await server.call_tool("sbom_get_rules_history", {}))
    assert {"sbom_list_candidates", "sbom_get_rules", "sbom_list_findings"} <= names
    assert not names & {"sbom_approve_candidate", "sbom_add_prohibited"}
    _assert_no_people(candidates)
    _assert_no_people(history)


@pytest.mark.asyncio
async def test_candidate_approval_is_queued_then_executed(db_session, seed, admin) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(admin[1]):
        queued = _parse(
            await server.call_tool(
                "sbom_approve_candidate",
                {"candidate_id": seed["candidate_id"], "replacement": "node:crypto"},
            )
        )
        assert queued["status"] == "queued"
        assert "npm:crypto-js" in queued["summary"] and "node:crypto" in queued["summary"]
        assert "used by 1 project" in queued["summary"]
        candidate = await db_session.get(SbomPolicyCandidateDB, seed["candidate_id"])
        assert candidate.status == "pending"

        done = _parse(
            await server.call_tool("approve_command", {"command_id": queued["command_id"]})
        )
        again = _parse(
            await server.call_tool(
                "sbom_dismiss_candidate", {"candidate_id": seed["candidate_id"], "note": "x"}
            )
        )
        failed = _parse(
            await server.call_tool("approve_command", {"command_id": again["command_id"]})
        )
    assert done["status"] == "executed"
    assert done["result"]["already_prohibited"] is False
    libraries = (
        await db_session.execute(
            select(SbomPolicyProhibitedLibraryDB.name).where(
                SbomPolicyProhibitedLibraryDB.removed_at.is_(None)
            )
        )
    ).scalars()
    assert set(libraries) == {"left-pad", "crypto-js"}
    assert "already decided" in json.dumps(failed)


@pytest.mark.asyncio
async def test_add_and_remove_prohibited_via_queue(db_session, seed, admin) -> None:
    server = create_mcp_server()
    async with override_session(db_session), override_mcp_user(admin[1]):
        add = _parse(
            await server.call_tool(
                "sbom_add_prohibited",
                {"ecosystem": "pypi", "name": "pycrypto", "replacement": "cryptography",
                 "reason": "unmaintained crypto"},
            )
        )
        added = _parse(await server.call_tool("approve_command", {"command_id": add["command_id"]}))
        remove = _parse(
            await server.call_tool(
                "sbom_remove_prohibited", {"library_id": seed["library_id"], "reason": "obsolete"}
            )
        )
        assert "npm:left-pad" in remove["summary"]
        removed = _parse(
            await server.call_tool("approve_command", {"command_id": remove["command_id"]})
        )
    assert added["status"] == "executed" and added["result"]["name"] == "pycrypto"
    assert removed["status"] == "executed"
    library = await db_session.get(SbomPolicyProhibitedLibraryDB, seed["library_id"])
    await db_session.refresh(library)
    assert library.removed_at is not None


@pytest.mark.asyncio
async def test_policy_writes_need_admin(db_session, seed, restricted_user) -> None:
    server = create_mcp_server()
    sbom_viewer = McpUserContext(
        user_id=restricted_user.user_id,
        email=restricted_user.email,
        roles=["user"],
        permissions=["sbom:view"],
    )
    async with override_session(db_session), override_mcp_user(sbom_viewer):
        with pytest.raises(ToolError):
            await server.call_tool(
                "sbom_dismiss_candidate", {"candidate_id": seed["candidate_id"], "note": "x"}
            )
