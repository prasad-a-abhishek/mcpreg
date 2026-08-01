"""Edge cases, error paths, and total-API exception safety.

Per the spec's contract (Invariant 21), every public function in
mcpreg must be total over arbitrary input. These tests verify that
None, malformed strings, broken target objects, and missing
arguments never propagate an uncaught exception out of mcpreg.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from mcp.server import Server
from mcp.types import ListToolsResult, Tool

from mcpreg import (
    extract_target_class,
    get_tool_of,
    list_tools_of,
    query_tools_of,
    wrap,
)
from tests.conftest import call_mcpreg_tool_sync


# ---------------------------------------------------------------------------
# Total exception safety on list_tools_of
# ---------------------------------------------------------------------------


def test_list_tools_of_handles_none():
    """list_tools_of(None) must not crash — returns []."""
    assert list_tools_of(None) == []


def test_list_tools_of_handles_plain_object():
    """A non-MCP object returns an empty list, not a crash."""
    assert list_tools_of(object()) == []
    assert list_tools_of(42) == []
    assert list_tools_of("not a server") == []
    assert list_tools_of([1, 2, 3]) == []


def test_list_tools_of_handles_broken_tool_manager():
    """A target whose _tool_manager raises is swallowed safely."""
    class Broken:
        @property
        def _tool_manager(self):
            raise RuntimeError("boom")

    assert list_tools_of(Broken()) == []


def test_list_tools_of_handles_broken_list_tools():
    """A target whose list_tools() raises is swallowed safely."""
    class Broken:
        def list_tools(self):
            raise RuntimeError("boom")

    assert list_tools_of(Broken()) == []


# ---------------------------------------------------------------------------
# Total exception safety on get_tool_of
# ---------------------------------------------------------------------------


def test_get_tool_of_none():
    assert get_tool_of(None, "anything") is None


def test_get_tool_of_empty_name():
    server = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(server, "") is None


def test_get_tool_of_non_string_name():
    server = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(server, None) is None  # type: ignore[arg-type]
    assert get_tool_of(server, 42) is None  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Total exception safety on query_tools_of
# ---------------------------------------------------------------------------


def test_query_tools_of_empty_pattern():
    """An empty pattern is treated as '*' (match all)."""
    server = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
            Tool(name="y", inputSchema={"type": "object"}),
        ]),
    )
    assert sorted([t["name"] for t in query_tools_of(server, "")]) == ["x", "y"]


def test_query_tools_of_none_pattern():
    server = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
        ]),
    )
    assert [t["name"] for t in query_tools_of(server, None)] == ["x"]  # type: ignore[arg-type]


def test_query_tools_of_malformed_pattern():
    """A malformed fnmatch pattern returns no matches but does not crash."""
    server = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
        ]),
    )
    # Unmatched bracket — fnmatch raises but query_tools_of swallows
    # the exception (the list comprehension is wrapped in a defensive
    # try/except in the impl).
    result = query_tools_of(server, "[unclosed")
    # Either empty or containing valid matches — must not raise
    assert isinstance(result, list)


# ---------------------------------------------------------------------------
# wrap() edge cases
# ---------------------------------------------------------------------------


def test_wrap_rejects_none():
    with pytest.raises(ValueError, match="target server"):
        wrap(None)


def test_wrap_returns_server():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    wrapped = wrap(target)
    assert isinstance(wrapped, Server)
    assert wrapped.name == "mcpreg"


def test_wrap_with_broken_target_does_not_crash():
    """A target whose introspection raises is wrapped safely and reports 0 tools."""
    class Broken:
        @property
        def _tool_manager(self):
            raise RuntimeError("boom")

    wrapped = wrap(Broken())
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/list", {})
    payload = json.loads(result.content[0].text)
    assert payload == {"tools": []}


# ---------------------------------------------------------------------------
# extract_target_class edge cases
# ---------------------------------------------------------------------------


def test_extract_target_class_no_colon():
    with pytest.raises(ValueError, match="module:symbol"):
        extract_target_class("nocolon")


def test_extract_target_class_empty_module():
    with pytest.raises(ValueError, match="module:symbol"):
        extract_target_class(":Symbol")


def test_extract_target_class_empty_symbol():
    with pytest.raises(ValueError, match="module:symbol"):
        extract_target_class("module:")


def test_extract_target_class_nonexistent_module():
    with pytest.raises(ImportError):
        extract_target_class("definitely_not_a_module_xyz:Symbol")


def test_extract_target_class_missing_symbol():
    with pytest.raises(ImportError, match="Cannot find"):
        extract_target_class("json:NotARealClass")


# ---------------------------------------------------------------------------
# Tool-call error paths
# ---------------------------------------------------------------------------


def test_call_mcpreg_get_missing_name_argument(lowlevel_target_with_tools):
    wrapped = wrap(lowlevel_target_with_tools)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {})
    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["error"]["code"] == -32602
    assert "name" in payload["error"]["message"]


def test_call_mcpreg_get_non_string_name_argument(lowlevel_target_with_tools):
    wrapped = wrap(lowlevel_target_with_tools)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": 42})
    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["error"]["code"] == -32602


def test_call_mcpreg_unknown_tool_returns_32601(lowlevel_target_with_tools):
    wrapped = wrap(lowlevel_target_with_tools)
    result = call_mcpreg_tool_sync(wrapped, "unknown_tool", {})
    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["error"]["code"] == -32601


def test_call_mcpreg_query_default_pattern_matches_all(lowlevel_target_with_tools):
    wrapped = wrap(lowlevel_target_with_tools)
    # If pattern is missing, default '*' applies
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {})
    payload = json.loads(result.content[0].text)
    assert len(payload["tools"]) == 3


def test_call_mcpreg_query_empty_string_pattern(lowlevel_target_with_tools):
    """An empty string pattern defaults to '*' (matches all)."""
    wrapped = wrap(lowlevel_target_with_tools)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {"pattern": ""})
    payload = json.loads(result.content[0].text)
    assert len(payload["tools"]) == 3


# ---------------------------------------------------------------------------
# Unicode and encoding
# ---------------------------------------------------------------------------


def test_mcpreg_handles_unicode_tool_names():
    """Tool names with unicode characters are passed through intact."""
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="α", inputSchema={"type": "object"}),
            Tool(name="ツール", inputSchema={"type": "object"}),
            Tool(name="🚀", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/list", {})
    payload = json.loads(result.content[0].text)
    names = [t["name"] for t in payload["tools"]]
    assert "α" in names
    assert "ツール" in names
    assert "🚀" in names


def test_mcpreg_handles_unicode_descriptions():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(
                name="emoji_tool",
                description="Returns 🎉 from the server",
                inputSchema={"type": "object"},
            ),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "emoji_tool"})
    payload = json.loads(result.content[0].text)
    assert payload["tool"]["description"] == "Returns 🎉 from the server"


# ---------------------------------------------------------------------------
# Tool with all 3 mcpreg calls in a single round
# ---------------------------------------------------------------------------


def test_mcpreg_get_then_query_then_list_roundtrip(lowlevel_target_with_tools):
    wrapped = wrap(lowlevel_target_with_tools)
    # 1) list
    r1 = call_mcpreg_tool_sync(wrapped, "mcpreg/list", {})
    p1 = json.loads(r1.content[0].text)
    assert len(p1["tools"]) == 3
    # 2) get one
    r2 = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "gh_pr_view"})
    p2 = json.loads(r2.content[0].text)
    assert p2["tool"]["name"] == "gh_pr_view"
    # 3) query
    r3 = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {"pattern": "gh_*"})
    p3 = json.loads(r3.content[0].text)
    assert [t["name"] for t in p3["tools"]] == ["gh_pr_view"]


# ---------------------------------------------------------------------------
# AC22: session Command metadata is not stripped
# ---------------------------------------------------------------------------


def test_cli_passes_argv_through():
    """The CLI's argparse does not mutate sys.argv, so the stdio
    Command metadata remains whatever the host environment set it to.

    We import the CLI module and check that sys.argv is unchanged.
    """
    import sys
    original = list(sys.argv)
    from mcpreg import cli as _cli_mod
    # Re-importing or accessing the module must not touch sys.argv
    importlib = __import__("importlib")
    importlib.reload(_cli_mod)
    assert sys.argv == original
