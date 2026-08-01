"""\
mcpreg — MCP tool registry introspection.

Wrap an existing MCP server to expose its tools via mcpreg/list,
mcpreg/get, and mcpreg/query.

Example::

    from mcp.server.mcpserver import MCPServer
    from mcpreg import wrap

    inner = MCPServer("my-server")

    @inner.tool()
    def hello(name: str) -> str:
        return f"hi {name}"

    outer = wrap(inner)   # new MCP server named "mcpreg"
    # outer.run(read, write) over stdio
"""

from mcpreg.core import (
    MCPREG_TOOLS,
    extract_target_class,
    get_tool_of,
    list_tools_of,
    mcpreg_tools,
    query_tools_of,
    wrap,
)

__all__ = [
    "MCPREG_TOOLS",
    "extract_target_class",
    "get_tool_of",
    "list_tools_of",
    "mcpreg_tools",
    "query_tools_of",
    "wrap",
]
__version__ = "0.1.0"
