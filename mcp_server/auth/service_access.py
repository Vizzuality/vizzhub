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
    "SERVICE_DENIED_TOOLS",
    "SERVICE_TOOL_PREFIXES",
    "VizzHubMCP",
    "mint_service_mcp_token",
    "service_may_call",
]

logger = structlog.get_logger()

SERVICE_TOOL_PREFIXES = ("sbom_", "scorecard_", "devstack_", "portfolio_", "iso_", "playbook_")
# Read-only tools inside allowlisted modules that still expose personal data: ISO registries
# hold employee names and emails.
SERVICE_DENIED_TOOLS = frozenset({"iso_get_registry_rows"})
SERVICE_DENIED_MESSAGE = "Tool not available to service identities"
NO_IDENTITY_MESSAGE = "MCP caller identity not set"


def service_may_call(tool: Tool) -> bool:
    """A service may call *tool* only if allowlisted by prefix, not denied, and read-only."""
    return (
        tool.name.startswith(SERVICE_TOOL_PREFIXES)
        and tool.name not in SERVICE_DENIED_TOOLS
        and tool.annotations is not None
        and tool.annotations.readOnlyHint is True
    )


def _current_user() -> McpUserContext | None:
    try:
        return get_mcp_user()
    except RuntimeError:
        return None


class VizzHubMCP(FastMCP):
    """FastMCP that narrows the tool surface for service identities.

    A request without any identity fails closed: no tools listed, every call refused. The
    HTTP transport always attaches the verified token and stdio sets FULL_ACCESS at startup,
    so a missing identity means a wiring bug, and it must not default to the full surface.
    """

    async def list_tools(self) -> list[Tool]:
        user = _current_user()
        if user is None:
            logger.warning("mcp_identity_missing", operation="list_tools")
            return []
        tools = await super().list_tools()
        if not user.is_service:
            return tools
        return [tool for tool in tools if service_may_call(tool)]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        user = _current_user()
        if user is None:
            logger.warning("mcp_identity_missing", operation="call_tool", tool=name)
            raise ToolError(NO_IDENTITY_MESSAGE)
        if user.is_service:
            tool = next((t for t in await super().list_tools() if t.name == name), None)
            if tool is not None and not service_may_call(tool):
                logger.warning("mcp_service_tool_denied", tool=name, caller=user.user_id)
                raise ToolError(SERVICE_DENIED_MESSAGE)
        return await super().call_tool(name, arguments)
