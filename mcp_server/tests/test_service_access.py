"""Service identities (Cerebro) get a read-only, allowlisted view of the MCP server."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import date

import pytest
import pytest_asyncio
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import Tool, ToolAnnotations
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.scorecard.models.metrics.db import MetricsDB
from mcp_server.auth.service_access import (
    SERVICE_MCP_PERMISSIONS,
    VizzHubMCP,
    mint_service_mcp_token,
    service_may_call,
)
from mcp_server.auth.token_verifier import VizzHubTokenVerifier
from mcp_server.data.base import (
    FULL_ACCESS,
    McpUserContext,
    override_mcp_user,
    override_session,
    user_context_from_claims,
)
from mcp_server.models.command import CommandDB
from mcp_server.server import create_mcp_server, mcp
from mcp_server.tools._shared import enqueue_command
from mcp_server.tools.commands import (
    approve_all,
    approve_command,
    get_pending_commands,
    reject_command,
)

SECRET = "test-secret-key-for-testing-only"
SERVICE_CTX = McpUserContext(
    user_id="service:cerebro",
    email="",
    roles=[],
    permissions=list(SERVICE_MCP_PERMISSIONS),
    is_service=True,
)
BLOCKED = {
    "users_get_team",
    "users_get_rates",
    "tracker_get_project_detail",
    "approve_all",
    "get_pending_commands",
    "iso_create_page",
    "playbook_create_article",
    "portfolio_create_program",
    "capacity_plan_set_allocation",
    "iso_get_registry_rows",
    "accrual_get_grid",
    "accrual_move_line",
}


@pytest_asyncio.fixture
async def service_ctx() -> AsyncGenerator[McpUserContext, None]:
    async with override_mcp_user(SERVICE_CTX):
        yield SERVICE_CTX


@pytest_asyncio.fixture
async def user_ctx() -> AsyncGenerator[McpUserContext, None]:
    async with override_mcp_user(FULL_ACCESS):
        yield FULL_ACCESS


def test_server_is_vizzhub_mcp() -> None:
    assert isinstance(mcp, VizzHubMCP)
    assert isinstance(create_mcp_server(), VizzHubMCP)


def _tool(name: str, read_only: bool | None) -> Tool:
    annotations = None if read_only is None else ToolAnnotations(readOnlyHint=read_only)
    return Tool(name=name, inputSchema={"type": "object"}, annotations=annotations)


@pytest.mark.parametrize(
    ("name", "read_only", "allowed"),
    [
        ("sbom_search", True, True),
        ("playbook_get_article", True, True),
        ("iso_create_page", False, False),
        ("sbom_search", None, False),
        ("users_get_team", True, False),
        ("get_pending_commands", True, False),
        ("iso_get_registry_rows", True, False),
    ],
)
def test_service_may_call(name: str, read_only: bool | None, allowed: bool) -> None:
    assert service_may_call(_tool(name, read_only)) is allowed


@pytest.mark.asyncio
async def test_service_lists_only_allowlisted_read_tools(service_ctx) -> None:
    names = {t.name for t in await mcp.list_tools()}
    assert "sbom_search" in names and "scorecard_get_project_scores" in names
    assert "devstack_get_catalog" in names and "playbook_get_article" in names
    assert not names & BLOCKED


@pytest.mark.asyncio
async def test_service_call_to_blocked_tool_raises(service_ctx, caplog) -> None:
    with pytest.raises(ToolError, match="not available to service identities"):
        await mcp.call_tool("users_get_team", {})
    with pytest.raises(ToolError, match="not available to service identities"):
        await mcp.call_tool("iso_create_page", {"parent_slug": "x", "title": "y"})
    assert "mcp_service_tool_denied" in caplog.text
    assert "service:cerebro" in caplog.text


@pytest.mark.asyncio
async def test_service_unknown_tool_keeps_fastmcp_behavior(service_ctx) -> None:
    with pytest.raises(ToolError, match="Unknown tool"):
        await mcp.call_tool("no_such_tool", {})


@pytest.mark.asyncio
async def test_human_user_sees_everything_unchanged(user_ctx) -> None:
    all_tools = mcp._tool_manager.list_tools()
    assert len(await mcp.list_tools()) == len(all_tools)


@pytest.mark.asyncio
async def test_no_user_context_fails_closed(caplog) -> None:
    assert await mcp.list_tools() == []
    with pytest.raises(ToolError, match="identity not set"):
        await mcp.call_tool("sbom_search", {"package": "openssl"})
    assert "mcp_identity_missing" in caplog.text


@pytest.mark.asyncio
async def test_service_registry_rows_hidden_and_refused(service_ctx) -> None:
    assert "iso_get_registry_rows" not in {t.name for t in await mcp.list_tools()}
    with pytest.raises(ToolError, match="not available to service identities"):
        await mcp.call_tool("iso_get_registry_rows", {"slug": "x"})


@pytest.mark.asyncio
async def test_service_allowlisted_read_tool_succeeds(
    service_ctx, db_session: AsyncSession
) -> None:
    async with override_session(db_session):
        result = await mcp.call_tool("sbom_search", {"package": "openssl"})
    body = json.loads(result[0][0].text)
    assert body["items"] == [] and body["total"] == 0


async def _seed_scorecard_with_evm(db: AsyncSession) -> str:
    project = ProjectDB(name="Evm Project", code="EVM", status="live", has_scorecard=True)
    db.add(project)
    await db.flush()
    db.add(
        MetricsDB(
            project_id=project.id,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            period_year=2026,
            period_month=1,
            snapshot_type="cumulative",
            budget_total=50000.0,
            cost_to_date=15000.0,
            percent_completed=0.30,
            percent_planned=0.17,
        )
    )
    await db.commit()
    return str(project.id)


@pytest.mark.asyncio
async def test_service_scorecard_has_no_money(service_ctx, db_session: AsyncSession) -> None:
    project_id = await _seed_scorecard_with_evm(db_session)
    async with override_session(db_session):
        result = await mcp.call_tool("scorecard_get_project_scorecard", {"project_id": project_id})
    text = result[0][0].text
    body = json.loads(text)
    assert body["period"] == "2026-01"
    assert "evm" not in body
    assert "budget_total" not in text and "cost_to_date" not in text
    assert "50000" not in text and "15000" not in text


@pytest.mark.asyncio
async def test_human_scorecard_keeps_evm(user_ctx, db_session: AsyncSession) -> None:
    project_id = await _seed_scorecard_with_evm(db_session)
    async with override_session(db_session):
        result = await mcp.call_tool("scorecard_get_project_scorecard", {"project_id": project_id})
    assert json.loads(result[0][0].text)["evm"]["budget_total"] == 50000.0


@pytest.mark.asyncio
async def test_enqueue_refuses_service(service_ctx, db_session: AsyncSession) -> None:
    async with override_session(db_session):
        with pytest.raises(ToolError, match="service identities"):
            await enqueue_command("iso_docs", "create_page", None, {"title": "x"})
    count = (await db_session.execute(select(func.count()).select_from(CommandDB))).scalar()
    assert count == 0


@pytest.mark.parametrize(
    ("tool", "kwargs"),
    [
        (get_pending_commands, {}),
        (approve_command, {"command_id": "00000000-0000-0000-0000-000000000001"}),
        (approve_all, {}),
        (reject_command, {"command_id": "00000000-0000-0000-0000-000000000001"}),
    ],
)
@pytest.mark.asyncio
async def test_command_tools_refuse_service(service_ctx, tool, kwargs) -> None:
    with pytest.raises(ToolError, match="service identities"):
        await tool(**kwargs)


def test_user_claims_are_not_service() -> None:
    ctx = user_context_from_claims({"sub": "u1", "email": "a@b.c", "service": "true"})
    assert ctx.is_service is False


@pytest.mark.asyncio
async def test_minted_token_passes_verifier_and_maps_to_service() -> None:
    token, expires_at = mint_service_mcp_token("cerebro", SECRET)
    access = await VizzHubTokenVerifier(SECRET).verify_token(token)
    assert access is not None
    ctx = user_context_from_claims(access.claims)
    assert ctx.is_service and ctx.user_id == "service:cerebro" and "read" in access.scopes
    assert ctx.permissions == SERVICE_MCP_PERMISSIONS
    assert access.client_id == "service:cerebro"
    assert access.expires_at == int(expires_at.timestamp())


@pytest.mark.asyncio
async def test_minted_token_rejected_with_other_secret() -> None:
    token, _ = mint_service_mcp_token("cerebro", SECRET)
    assert await VizzHubTokenVerifier("another-secret-key-of-32-bytes!!").verify_token(token) is None
