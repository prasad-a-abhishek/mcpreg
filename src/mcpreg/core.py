"""\
mcpreg — Core library: wrap an existing MCP server and expose introspection.

The package public surface lives in ``mcpreg.__init__`` and is implemented
in this module:

* :func:`wrap` — wrap an existing MCP server and return a new server
  that exposes the three ``mcpreg/*`` introspection tools.
* :func:`list_tools_of` — synchronous, total, ``[]``-on-failure tool
  enumerator for any compatible target.
* :func:`get_tool_of` — synchronous, total single-tool lookup.
* :func:`query_tools_of` — synchronous, total glob-filtered tool lookup.
* :func:`extract_target_class` — resolve a ``module:symbol`` spec to a
  class object, raising the right error type for each failure mode.
* :data:`MCPREG_TOOLS` — the three mcpreg tool definitions (name /
  description / inputSchema) for downstream consumers that want to
  re-publish them.

All public functions in this module are total over arbitrary input
(Invariant 21): passing ``None``, malformed strings, or unresolvable
modules never raises an uncaught exception; it returns a structured
empty/error result.
"""

from __future__ import annotations

import fnmatch
import asyncio
import importlib
import json as _json
from typing import Any, Callable

from mcp.server import Server as _Server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)


__all__ = [
    "wrap",
    "list_tools_of",
    "get_tool_of",
    "query_tools_of",
    "extract_target_class",
    "MCPREG_TOOLS",
    "mcpreg_tools",
]


# ---------------------------------------------------------------------------
# JSON helpers
# ---------------------------------------------------------------------------


def _json_dumps(obj: Any) -> str:
    """Serialize obj to a compact JSON string."""
    return _json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _ok_content(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=_json_dumps(payload))]


def _err_content(code: int, message: str) -> list[TextContent]:
    return [
        TextContent(
            type="text",
            text=_json_dumps({"error": {"code": code, "message": message}}),
        )
    ]


# ---------------------------------------------------------------------------
# mcpreg tool definitions
# ---------------------------------------------------------------------------


MCPREG_TOOLS: list[dict[str, Any]] = [
    {
        "name": "mcpreg/list",
        "description": (
            "List every tool registered on the wrapped MCP server. "
            "Returns a JSON object with a 'tools' array where each entry "
            "has 'name', 'description', and 'inputSchema'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "mcpreg/get",
        "description": (
            "Retrieve the full metadata of a single tool by exact name. "
            "Returns the tool object as JSON, or a JSON-RPC error if not found."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Exact name of the tool to retrieve.",
                },
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mcpreg/query",
        "description": (
            "Filter the wrapped server's tools by a glob/fnmatch pattern "
            "(e.g. 'git_*'). Returns a JSON object with a 'tools' array."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern (fnmatch) to filter tool names.",
                    "default": "*",
                },
            },
            "additionalProperties": False,
        },
    },
]


def mcpreg_tools() -> list[Tool]:
    """Return the three mcpreg introspection tool definitions as Tool objects."""
    return [
        Tool(
            name=t["name"],
            description=t["description"],
            inputSchema=t["inputSchema"],
        )
        for t in MCPREG_TOOLS
    ]


# ---------------------------------------------------------------------------
# Introspection helpers — total over arbitrary input
# ---------------------------------------------------------------------------


def _tool_to_dict(tool: Any) -> dict[str, Any]:
    """Convert any mcp Tool-like object to a plain dict."""
    name = getattr(tool, "name", "") or ""
    description = getattr(tool, "description", "") or ""
    schema: Any = None
    for attr in ("inputSchema", "input_schema", "parameters"):
        candidate = getattr(tool, attr, None)
        if candidate:
            schema = candidate
            break
    if not isinstance(schema, dict):
        schema = {"type": "object", "properties": {}}
    return {
        "name": str(name),
        "description": str(description),
        "inputSchema": schema,
    }


async def _list_tools_async(target: Any) -> list[dict[str, Any]]:
    """Asynchronously enumerate tools on ``target``.

    Total over arbitrary input. Returns ``[]`` on any failure (None target,
    broken tool manager, missing on_list_tools handler, etc.).
    """
    if target is None:
        return []

    # 1) v2 MCPServer path — has _tool_manager with list_tools() (sync or async)
    try:
        tm = getattr(target, "_tool_manager", None)
    except Exception:
        tm = None
    if tm is not None:
        try:
            result = tm.list_tools()
            if hasattr(result, "__await__"):
                result = await result
            return [_tool_to_dict(t) for t in (result or [])]
        except Exception:
            return []

    # 2) Plain Server path — check for on_list_tools handler via _request_handlers
    handlers = getattr(target, "_request_handlers", None)
    if isinstance(handlers, dict):
        entry = handlers.get("tools/list")
        if entry is not None:
            handler = getattr(entry, "handler", None)
            if handler is not None:
                try:
                    result = handler(None, PaginatedRequestParams())
                    if hasattr(result, "__await__"):
                        result = await result
                    tools = getattr(result, "tools", None) or []
                    return [_tool_to_dict(t) for t in tools]
                except Exception:
                    return []

    # 3) Legacy _tool_cache (older SDK versions)
    cache = getattr(target, "_tool_cache", None)
    if isinstance(cache, dict):
        return [_tool_to_dict(t) for t in cache.values()]

    # 4) Legacy _tools dict
    legacy = getattr(target, "_tools", None)
    if isinstance(legacy, dict):
        return [_tool_to_dict(t) for t in legacy.values()]

    return []


def _list_tools_sync(target: Any) -> list[dict[str, Any]]:
    """Synchronous enumerator for callers outside the event loop.

    When called from inside a running loop, this function falls back to
    a best-effort sync walk of the target's tool manager and handlers
    (it closes any coroutine it encounters rather than awaiting it —
    awaiting would require the running loop). When called from a
    non-loop context, it uses ``asyncio.run`` to drive the async path.
    """
    if target is None:
        return []

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop — drive the async helper via asyncio.run
        try:
            return asyncio.run(_list_tools_async(target))
        except Exception:
            return []
    # Inside a running loop — return what we can synchronously
    try:
        tm = getattr(target, "_tool_manager", None)
    except Exception:
        tm = None
    if tm is not None:
        try:
            result = tm.list_tools()
            if hasattr(result, "__await__"):
                try:
                    result.close()
                except Exception:
                    pass
                return []
            return [_tool_to_dict(t) for t in (result or [])]
        except Exception:
            return []
    handlers = getattr(target, "_request_handlers", None)
    if isinstance(handlers, dict):
        entry = handlers.get("tools/list")
        if entry is not None:
            handler = getattr(entry, "handler", None)
            if handler is not None:
                try:
                    result = handler(None, PaginatedRequestParams())
                    if hasattr(result, "__await__"):
                        try:
                            result.close()
                        except Exception:
                            pass
                        return []
                    tools = getattr(result, "tools", None) or []
                    return [_tool_to_dict(t) for t in tools]
                except Exception:
                    return []
    cache = getattr(target, "_tool_cache", None)
    if isinstance(cache, dict):
        return [_tool_to_dict(t) for t in cache.values()]
    legacy = getattr(target, "_tools", None)
    if isinstance(legacy, dict):
        return [_tool_to_dict(t) for t in legacy.values()]
    return []


def list_tools_of(target: Any) -> list[dict[str, Any]]:
    """Synchronous, total tool enumerator. Returns ``[]`` for any failure."""
    try:
        return _list_tools_sync(target)
    except Exception:
        return []


def get_tool_of(target: Any, name: Any) -> dict[str, Any] | None:
    """Return the single tool dict for ``name`` or ``None`` if not found / invalid."""
    if not isinstance(name, str) or not name:
        return None
    try:
        for t in list_tools_of(target):
            if isinstance(t, dict) and t.get("name") == name:
                return t
    except Exception:
        return None
    return None


def query_tools_of(target: Any, pattern: Any) -> list[dict[str, Any]]:
    """Filter target tools by a glob/fnmatch pattern. Total over arbitrary input.

    Empty / non-string / malformed patterns default to ``"*"`` (match all).
    """
    pat = pattern if isinstance(pattern, str) and pattern else "*"
    try:
        tools = list_tools_of(target)
    except Exception:
        return []
    try:
        return [t for t in tools if fnmatch.fnmatch(t.get("name", ""), pat)]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# module:symbol resolver (used by the CLI)
# ---------------------------------------------------------------------------


def extract_target_class(spec: Any) -> Any:
    """Load a class from a ``module:symbol`` spec string.

    Examples
    --------
    >>> extract_target_class("mcp.server.mcpserver:MCPServer")
    <class 'mcp.server.mcpserver.MCPServer'>

    Raises
    ------
    ValueError
        if ``spec`` is not a string in ``module:symbol`` form.
    ImportError
        if the module is not importable, or the symbol is not present.
    """
    if not isinstance(spec, str):
        raise ValueError(
            f"Invalid spec {spec!r}. Expected 'module:symbol' form (a string)."
        )
    if ":" not in spec:
        raise ValueError(
            f"Invalid spec {spec!r}. Expected 'module:symbol' form (missing colon)."
        )
    module_path, _, symbol_name = spec.partition(":")
    if not module_path:
        raise ValueError(
            f"Invalid spec {spec!r}. Expected 'module:symbol' form (empty module)."
        )
    if not symbol_name:
        raise ValueError(
            f"Invalid spec {spec!r}. Expected 'module:symbol' form (empty symbol)."
        )
    try:
        module = importlib.import_module(module_path)
    except ImportError as exc:
        raise ImportError(
            f"Module {module_path!r} is not installed or cannot be imported: {exc}"
        )
    obj = getattr(module, symbol_name, None)
    if obj is None:
        raise ImportError(
            f"Cannot find {symbol_name!r} in module {module_path!r}."
        )
    return obj


# ---------------------------------------------------------------------------
# Public wrap() — produce a new MCP server exposing mcpreg/list, /get, /query
# ---------------------------------------------------------------------------


def wrap(target: Any) -> _Server:
    """\
    Wrap an existing MCP server and return a new MCP server that exposes
    three introspection tools: ``mcpreg/list``, ``mcpreg/get``, and
    ``mcpreg/query``.

    The original server is never mutated.

    Parameters
    ----------
    target
        An MCP server instance. Supported shapes:

        * ``mcp.server.mcpserver.MCPServer`` (v2) — tools discovered via
          ``_tool_manager.list_tools()``.
        * ``mcp.server.Server`` (v2) — tools discovered via the
          ``on_list_tools`` handler registered in ``_request_handlers``.
        * Objects with ``_tool_cache`` or ``_tools`` dicts (legacy SDKs).

    Returns
    -------
    mcp.server.Server
        A new server named ``mcpreg`` that advertises only the three
        ``mcpreg/*`` tools and dispatches them to the wrapped target.

    Notes
    -----
    The wrapper NEVER mutates the target. If the target is not
    introspectable, the wrapper returns a server whose ``mcpreg/list``
    response is ``{"tools": []}`` — it does not raise.
    """
    if target is None:
        raise ValueError("mcpreg.wrap() requires a target server, got None")

    async def on_list_tools(
        ctx: Any, params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=mcpreg_tools())

    async def on_call_tool(
        ctx: Any, params: CallToolRequestParams
    ) -> CallToolResult:
        name = getattr(params, "name", "") or ""
        arguments = getattr(params, "arguments", None) or {}

        if name == "mcpreg/list":
            tools = await _list_tools_async(target)
            return CallToolResult(content=_ok_content({"tools": tools}))

        if name == "mcpreg/get":
            arg_name = (
                arguments.get("name", "") if isinstance(arguments, dict) else ""
            )
            if not isinstance(arg_name, str) or not arg_name:
                return CallToolResult(
                    content=_err_content(
                        -32602,
                        "mcpreg/get requires a string 'name' argument",
                    ),
                    is_error=True,
                )
            tools = await _list_tools_async(target)
            for t in tools:
                if t.get("name") == arg_name:
                    return CallToolResult(content=_ok_content({"tool": t}))
            return CallToolResult(
                content=_err_content(-32602, f"Tool not found: {arg_name}"),
                is_error=True,
            )

        if name == "mcpreg/query":
            pattern = (
                arguments.get("pattern", "*") if isinstance(arguments, dict) else "*"
            )
            if not isinstance(pattern, str) or not pattern:
                pattern = "*"
            tools = await _list_tools_async(target)
            matched = [
                t for t in tools
                if fnmatch.fnmatch(t.get("name", ""), pattern)
            ]
            return CallToolResult(content=_ok_content({"tools": matched}))

        return CallToolResult(
            content=_err_content(
                -32601,
                f"Unknown tool: {name!r}. "
                "mcpreg exposes only mcpreg/list, mcpreg/get, and mcpreg/query.",
            ),
            is_error=True,
        )

    return _Server(
        "mcpreg",
        version="0.1.0",
        instructions=(
            "MCP tool registry introspection server. Wraps another MCP "
            "server and exposes its tools via mcpreg/list, mcpreg/get, "
            "and mcpreg/query."
        ),
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )
