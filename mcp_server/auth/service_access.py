"""Read-only, allowlisted MCP access for service identities.

A service token (``service=True`` claim) only sees and calls read-only tools from a fixed set
of modules. Tools outside the allowlist (users, tracker, capacity, events, command queue) and
every write tool are hidden from ``list_tools`` and refused by ``call_tool``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import structlog
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ContentBlock, Tool

from app.core.services.service_mcp_token import (
    SERVICE_MCP_PERMISSIONS,
    SERVICE_MCP_TTL,
    mint_service_mcp_token,
)
from mcp_server.data.base import McpUserContext, get_mcp_user

__all__ = [
    "SERVICE_MCP_PERMISSIONS",
    "SERVICE_MCP_TTL",
    "SERVICE_TOOL_PREFIXES",
    "VizzHubMCP",
    "mint_service_mcp_token",
    "service_may_call",
]

logger = structlog.get_logger()

SERVICE_TOOL_PREFIXES = ("sbom_", "scorecard_", "devstack_", "portfolio_", "iso_", "playbook_")
SERVICE_DENIED_MESSAGE = "Tool not available to service identities"


def service_may_call(tool: Tool) -> bool:
    """A service may call *tool* only if it is allowlisted by prefix and annotated read-only."""
    return (
        tool.name.startswith(SERVICE_TOOL_PREFIXES)
        and tool.annotations is not None
        and tool.annotations.readOnlyHint is True
    )


def _current_service() -> McpUserContext | None:
    try:
        user = get_mcp_user()
    except RuntimeError:
        return None
    return user if user.is_service else None


class VizzHubMCP(FastMCP):
    """FastMCP that narrows the tool surface for service identities."""

    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        if _current_service() is None:
            return tools
        return [tool for tool in tools if service_may_call(tool)]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        service = _current_service()
        if service is not None:
            tool = next((t for t in await super().list_tools() if t.name == name), None)
            if tool is not None and not service_may_call(tool):
                logger.warning("mcp_service_tool_denied", tool=name, caller=service.user_id)
                raise ToolError(SERVICE_DENIED_MESSAGE)
        return await super().call_tool(name, arguments)
