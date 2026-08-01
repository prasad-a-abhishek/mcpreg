"""Shared pytest fixtures for mcpreg.

Provides reusable target-server fixtures and a helper for
dispatching JSON-RPC tool calls directly against a wrapped server,
bypassing the stdio transport for fast in-process tests.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp.server import Server
from mcp.server.mcpserver import MCPServer
from mcp.types import (
    CallToolRequestParams,
    ListToolsResult,
    PaginatedRequestParams,
    Tool,
)

from mcpreg import wrap


# ---------------------------------------------------------------------------
# Target-server fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def lowlevel_target_with_tools() -> Server:
    """A v2 lowlevel Server with three sample tools registered."""
    async def list_handler(ctx: Any, params: Any) -> ListToolsResult:
        return ListToolsResult(
            tools=[
                Tool(
                    name="git_log",
                    description="Show recent commits",
                    inputSchema={
                        "type": "object",
                        "properties": {"n": {"type": "integer", "default": 10}},
                    },
                ),
                Tool(
                    name="git_status",
                    description="Show working-tree status",
                    inputSchema={"type": "object", "properties": {}},
                ),
                Tool(
                    name="gh_pr_view",
                    description="View a PR",
                    inputSchema={
                        "type": "object",
                        "properties": {"number": {"type": "integer"}},
                        "required": ["number"],
                    },
                ),
            ]
        )

    return Server("test-target", version="1.0.0", on_list_tools=list_handler)


@pytest.fixture
def lowlevel_target_empty() -> Server:
    """A v2 lowlevel Server with zero tools registered."""
    async def empty_list(ctx: Any, params: Any) -> ListToolsResult:
        return ListToolsResult(tools=[])

    return Server("empty-target", on_list_tools=empty_list)


@pytest.fixture
def mcpserver_target() -> MCPServer:
    """A v2 MCPServer with two tools registered via the decorator API."""
    s = MCPServer("test-mcp")

    @s.tool()
    def add(a: int, b: int) -> int:
        return a + b

    @s.tool()
    def greet(name: str) -> str:
        return f"hi {name}"

    return s


@pytest.fixture
def wrapped_server(lowlevel_target_with_tools: Server) -> Server:
    """A v2 lowlevel Server wrapped by mcpreg.wrap()."""
    return wrap(lowlevel_target_with_tools)


@pytest.fixture
def wrapped_mcpserver(mcpserver_target: MCPServer) -> Server:
    """An MCPServer wrapped by mcpreg.wrap()."""
    return wrap(mcpserver_target)


# ---------------------------------------------------------------------------
# JSON-RPC dispatch helper — bypass stdio for fast in-process tests
# ---------------------------------------------------------------------------


def call_mcpreg_tool_sync(
    wrapped: Server, name: str, arguments: dict[str, Any] | None = None
) -> Any:
    """Synchronously call a mcpreg/* tool on the wrapped server."""
    entry = wrapped._request_handlers["tools/call"]
    crp = CallToolRequestParams.model_validate(
        {"name": name, "arguments": arguments or {}}
    )
    return asyncio.run(entry.handler(None, crp))


def call_list_tools_sync(wrapped: Server) -> Any:
    """Synchronously call tools/list on the wrapped server."""
    entry = wrapped._request_handlers["tools/list"]
    return asyncio.run(entry.handler(None, PaginatedRequestParams()))


def result_to_payload(result: Any) -> dict[str, Any]:
    """Parse a CallToolResult's first TextContent.text as JSON."""
    text = result.content[0].text
    return json.loads(text)
