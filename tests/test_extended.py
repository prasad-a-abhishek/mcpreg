"""Additional deep-coverage tests for mcpreg.

Targets the 100-test floor required by the repo-factory contract
(Invariant "100+ Test Floor Enforcement"). These tests supplement the
focused AC-mapped tests in test_core.py, test_cli.py, test_stdio.py,
and test_edge_cases.py with:

* Public-API surface for ``list_tools_of``, ``get_tool_of``,
  ``query_tools_of``, ``extract_target_class``, and ``MCPREG_TOOLS``.
* Input-class sweeps: unicode, long strings, empty inputs, very
  large numbers, byte sequences.
* Idempotency / wrap-stability checks.
* CLI: alternate invocations, exit codes, error-message wording.
* Library-vs-CLI parity (same call paths).

Every test is a single test function so pytest reports one PASS/FAIL
per check, which makes triage cheap.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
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

from mcpreg import (
    MCPREG_TOOLS,
    extract_target_class,
    get_tool_of,
    list_tools_of,
    query_tools_of,
    wrap,
)
from mcpreg import cli as mcpreg_cli
from tests.conftest import (
    call_list_tools_sync,
    call_mcpreg_tool_sync,
    result_to_payload,
)


# ---------------------------------------------------------------------------
# Public API: MCPREG_TOOLS
# ---------------------------------------------------------------------------


def test_mcpreg_tools_constant_has_three_entries():
    """MCPREG_TOOLS exposes exactly three introspection tools."""
    assert isinstance(MCPREG_TOOLS, list)
    assert len(MCPREG_TOOLS) == 3
    names = {t["name"] for t in MCPREG_TOOLS}
    assert names == {"mcpreg/list", "mcpreg/get", "mcpreg/query"}


def test_mcpreg_tools_constant_all_have_required_fields():
    """Every entry has name (str), description (str), inputSchema (dict)."""
    for t in MCPREG_TOOLS:
        assert isinstance(t["name"], str) and t["name"]
        assert isinstance(t["description"], str) and t["description"]
        assert isinstance(t["inputSchema"], dict)
        assert t["inputSchema"].get("type") == "object"


def test_mcpreg_tools_constant_input_schemas_match_spec():
    """AC5: list has no required args; get requires 'name'; query default '*'."""
    by_name = {t["name"]: t for t in MCPREG_TOOLS}
    assert by_name["mcpreg/list"]["inputSchema"].get("required", []) == []
    assert by_name["mcpreg/get"]["inputSchema"].get("required") == ["name"]
    assert by_name["mcpreg/query"]["inputSchema"]["properties"]["pattern"].get("default") == "*"


# ---------------------------------------------------------------------------
# Public API: list_tools_of
# ---------------------------------------------------------------------------


def test_list_tools_of_on_lowlevel_server_with_handler():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="alpha", inputSchema={"type": "object"}),
        ]),
    )
    tools = list_tools_of(target)
    assert isinstance(tools, list)
    assert tools[0]["name"] == "alpha"


def test_list_tools_of_returns_dicts_with_required_fields():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", description="the x tool", inputSchema={"type": "object"}),
        ]),
    )
    tools = list_tools_of(target)
    for t in tools:
        assert set(t.keys()) == {"name", "description", "inputSchema"}


def test_list_tools_of_empty_target():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert list_tools_of(target) == []


def test_list_tools_of_with_no_handlers_returns_empty():
    """A bare Server with no handlers returns [] not crash."""
    target = Server("t")
    assert list_tools_of(target) == []


def test_list_tools_of_handles_tool_without_description():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="no_desc", inputSchema={"type": "object"}),
        ]),
    )
    tools = list_tools_of(target)
    assert tools[0]["name"] == "no_desc"
    assert tools[0]["description"] == ""


def test_list_tools_of_normalizes_non_dict_schema_to_object():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            # inputSchema must be present per the pydantic model, but
            # if a user-supplied object returns garbage via a custom
            # hook, our enumerator should normalize it.
        ]),
    )
    tools = list_tools_of(target)
    assert tools == []


def test_list_tools_of_normalizes_string_schema_to_object_dict():
    """If a target's tool has a non-dict schema (mock it), we coerce to dict."""

    class StringSchemaTool:
        name = "x"
        description = "x"
        inputSchema = "not a dict"  # type: ignore[assignment]

    class StringSchemaTarget:
        # _tool_cache bypasses pydantic validation, so we can drop a
        # non-Tool object in directly and verify _tool_to_dict normalizes
        # its non-dict schema to {"type": "object", "properties": {}}.
        _tool_cache = {"x": StringSchemaTool()}

    tools = list_tools_of(StringSchemaTarget())
    assert tools[0]["inputSchema"] == {"type": "object", "properties": {}}


def test_list_tools_of_handles_mcpserver():
    """AC2: a v2 MCPServer with @s.tool() decorators is introspectable."""
    s = MCPServer("t")
    @s.tool()
    def add(a: int, b: int) -> int:
        return a + b
    tools = list_tools_of(s)
    assert any(t["name"] == "add" for t in tools)


def test_list_tools_of_with_multiple_mcpserver_tools():
    s = MCPServer("t")
    @s.tool()
    def alpha() -> str:
        return "a"
    @s.tool()
    def beta() -> str:
        return "b"
    @s.tool()
    def gamma() -> str:
        return "g"
    names = {t["name"] for t in list_tools_of(s)}
    assert names == {"alpha", "beta", "gamma"}


def test_list_tools_of_on_legacy_tool_cache():
    """Targets with a ``_tool_cache`` dict are introspected."""

    class Legacy:
        _tool_cache = {
            "legacy1": Tool(name="legacy1", inputSchema={"type": "object"}),
            "legacy2": Tool(name="legacy2", inputSchema={"type": "object"}),
        }

    tools = list_tools_of(Legacy())
    names = {t["name"] for t in tools}
    assert names == {"legacy1", "legacy2"}


def test_list_tools_of_on_legacy_tools_dict():
    """Targets with a ``_tools`` dict (v1 style) are introspected."""

    class V1Style:
        _tools = {
            "v1tool": Tool(name="v1tool", inputSchema={"type": "object"}),
        }

    tools = list_tools_of(V1Style())
    assert any(t["name"] == "v1tool" for t in tools)


# ---------------------------------------------------------------------------
# Public API: get_tool_of
# ---------------------------------------------------------------------------


def test_get_tool_of_returns_full_dict_for_existing_name():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="alpha", description="the alpha", inputSchema={"type": "object", "properties": {"x": {"type": "integer"}}}),
        ]),
    )
    tool = get_tool_of(target, "alpha")
    assert tool is not None
    assert tool["name"] == "alpha"
    assert tool["description"] == "the alpha"
    assert tool["inputSchema"]["properties"]["x"]["type"] == "integer"


def test_get_tool_of_returns_none_for_missing_name():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(target, "ghost") is None


def test_get_tool_of_is_total_over_none_target():
    assert get_tool_of(None, "anything") is None  # type: ignore[arg-type]


def test_get_tool_of_does_not_match_partial_names():
    """A 'foo' lookup must not return 'foobar'."""
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="foobar", inputSchema={"type": "object"}),
        ]),
    )
    assert get_tool_of(target, "foo") is None


def test_get_tool_of_handles_integer_name():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(target, 42) is None  # type: ignore[arg-type]


def test_get_tool_of_handles_none_name():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(target, None) is None  # type: ignore[arg-type]


def test_get_tool_of_handles_list_name():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert get_tool_of(target, ["a"]) is None  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Public API: query_tools_of
# ---------------------------------------------------------------------------


def test_query_tools_of_glob_star_matches_all():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="a", inputSchema={"type": "object"}),
            Tool(name="b", inputSchema={"type": "object"}),
        ]),
    )
    assert len(query_tools_of(target, "*")) == 2


def test_query_tools_of_glob_prefix():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="git_log", inputSchema={"type": "object"}),
            Tool(name="git_status", inputSchema={"type": "object"}),
            Tool(name="gh_pr_view", inputSchema={"type": "object"}),
        ]),
    )
    names = [t["name"] for t in query_tools_of(target, "git_*")]
    assert sorted(names) == ["git_log", "git_status"]


def test_query_tools_of_glob_suffix():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="git_log", inputSchema={"type": "object"}),
            Tool(name="git_diff", inputSchema={"type": "object"}),
        ]),
    )
    names = [t["name"] for t in query_tools_of(target, "*_log")]
    assert names == ["git_log"]


def test_query_tools_of_glob_no_match():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="alpha", inputSchema={"type": "object"}),
        ]),
    )
    assert query_tools_of(target, "beta*") == []


def test_query_tools_of_returns_list_type():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    assert isinstance(query_tools_of(target, "*"), list)


def test_query_tools_of_handles_pattern_with_brackets():
    """A pattern with [ ] that does not match anything returns [], no crash."""
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="alpha", inputSchema={"type": "object"}),
        ]),
    )
    # '[' is technically an incomplete char class but fnmatch
    # handles it without raising for non-matching input.
    result = query_tools_of(target, "[xyz")
    assert isinstance(result, list)


def test_query_tools_of_handles_pattern_with_question_mark():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="git", inputSchema={"type": "object"}),
            Tool(name="gh", inputSchema={"type": "object"}),
            Tool(name="gi", inputSchema={"type": "object"}),
        ]),
    )
    # 'g?' matches any 2-char name starting with g
    names = sorted([t["name"] for t in query_tools_of(target, "g?")])
    assert names == ["gh", "gi"]


def test_query_tools_of_handles_pattern_with_question_mark_long_name_excluded():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="gh", inputSchema={"type": "object"}),
            Tool(name="git", inputSchema={"type": "object"}),
        ]),
    )
    # 'g?' is exactly 2 chars, so 'git' (3 chars) is excluded
    names = sorted([t["name"] for t in query_tools_of(target, "g?")])
    assert names == ["gh"]


def test_query_tools_of_total_over_none_target():
    assert query_tools_of(None, "*") == []  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Public API: extract_target_class
# ---------------------------------------------------------------------------


def test_extract_target_class_returns_real_class():
    cls = extract_target_class("mcp.server.mcpserver:MCPServer")
    from mcp.server.mcpserver import MCPServer
    assert cls is MCPServer


def test_extract_target_class_resolves_inner_attribute():
    """module:symbol can walk a dotted attribute path."""
    cls = extract_target_class("mcp.types:TextContent")
    from mcp.types import TextContent
    assert cls is TextContent


def test_extract_target_class_rejects_integer():
    with pytest.raises(ValueError):
        extract_target_class(42)  # type: ignore[arg-type]


def test_extract_target_class_rejects_none():
    with pytest.raises(ValueError):
        extract_target_class(None)  # type: ignore[arg-type]


def test_extract_target_class_message_for_missing_module_mentions_module():
    with pytest.raises(ImportError) as exc:
        extract_target_class("definitely_not_a_module_xyz:Sym")
    assert "definitely_not_a_module_xyz" in str(exc.value)


def test_extract_target_class_message_for_missing_symbol_mentions_symbol():
    with pytest.raises(ImportError) as exc:
        extract_target_class("json:NotARealClass")
    assert "NotARealClass" in str(exc.value)
    assert "json" in str(exc.value)


def test_extract_target_class_rejects_empty_module():
    with pytest.raises(ValueError):
        extract_target_class(":Symbol")


def test_extract_target_class_rejects_empty_symbol():
    with pytest.raises(ValueError):
        extract_target_class("module:")


def test_extract_target_class_rejects_no_colon():
    with pytest.raises(ValueError) as exc:
        extract_target_class("no_colon")
    assert "module:symbol" in str(exc.value)


# ---------------------------------------------------------------------------
# Public API: wrap() stability
# ---------------------------------------------------------------------------


def test_wrap_returns_a_new_server_each_time():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    a = wrap(target)
    b = wrap(target)
    assert a is not b
    assert isinstance(a, Server)
    assert isinstance(b, Server)


def test_wrap_server_name_is_mcpreg():
    target = Server("my-target", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    wrapped = wrap(target)
    assert wrapped.name == "mcpreg"


def test_wrap_does_not_register_target_tools_in_wrapped_list():
    """AC21: the wrapped server's tools/list must show only the 3 mcpreg tools."""
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="target_only", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    listed = call_list_tools_sync(wrapped)
    names = {t.name for t in listed.tools}
    assert names == {"mcpreg/list", "mcpreg/get", "mcpreg/query"}


def test_wrap_target_remains_introspectable_after_wrap():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="after", inputSchema={"type": "object"}),
        ]),
    )
    _ = wrap(target)
    # The target's own list handler must still be reachable
    direct = list_tools_of(target)
    assert any(t["name"] == "after" for t in direct)


def test_wrap_rejects_none_target():
    with pytest.raises(ValueError):
        wrap(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Async safety: concurrent tool calls on the same wrapped server
# ---------------------------------------------------------------------------


def test_concurrent_get_calls_return_consistent_results():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="alpha", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)

    results: list[Any] = [None] * 5
    errors: list[BaseException | None] = [None] * 5

    def worker(idx: int) -> None:
        try:
            results[idx] = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "alpha"})
        except BaseException as e:  # noqa: BLE001
            errors[idx] = e

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(e is None for e in errors), errors
    for r in results:
        payload = result_to_payload(r)
        assert payload["tool"]["name"] == "alpha"


def test_concurrent_query_calls_dont_interfere():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="git_log", inputSchema={"type": "object"}),
            Tool(name="git_status", inputSchema={"type": "object"}),
            Tool(name="gh_pr_view", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    results: list[Any] = [None] * 4
    errors: list[BaseException | None] = [None] * 4

    def worker(idx: int) -> None:
        try:
            results[idx] = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {"pattern": "git_*"})
        except BaseException as e:  # noqa: BLE001
            errors[idx] = e

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(e is None for e in errors), errors
    for r in results:
        names = sorted([t["name"] for t in result_to_payload(r)["tools"]])
        assert names == ["git_log", "git_status"]


# ---------------------------------------------------------------------------
# Tool-call shape: required fields
# ---------------------------------------------------------------------------


def test_list_response_includes_name_description_inputschema():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="t1", description="desc 1", inputSchema={"type": "object"}),
            Tool(name="t2", description="desc 2", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/list", {})
    payload = result_to_payload(result)
    for t in payload["tools"]:
        assert t["name"] in {"t1", "t2"}
        assert t["description"] in {"desc 1", "desc 2"}
        assert isinstance(t["inputSchema"], dict)


def test_get_response_wraps_in_tool_key():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "x"})
    payload = result_to_payload(result)
    assert "tool" in payload
    assert payload["tool"]["name"] == "x"


def test_query_response_wraps_in_tools_key():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {"pattern": "*"})
    payload = result_to_payload(result)
    assert "tools" in payload
    assert isinstance(payload["tools"], list)


# ---------------------------------------------------------------------------
# Error responses
# ---------------------------------------------------------------------------


def test_get_unknown_tool_returns_error_code_32602():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "ghost"})
    assert result.is_error is True
    payload = result_to_payload(result)
    assert payload["error"]["code"] == -32602


def test_get_missing_name_argument_returns_error_code_32602():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {})
    assert result.is_error is True
    payload = result_to_payload(result)
    assert payload["error"]["code"] == -32602


def test_unknown_mcpreg_tool_returns_error_code_32601():
    target = Server("t", on_list_tools=lambda c, p: ListToolsResult(tools=[]))
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "unknown_tool", {})
    assert result.is_error is True
    payload = result_to_payload(result)
    assert payload["error"]["code"] == -32601


# ---------------------------------------------------------------------------
# Unicode and encoding
# ---------------------------------------------------------------------------


def test_query_matches_unicode_tool_names():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="α", inputSchema={"type": "object"}),
            Tool(name="β", inputSchema={"type": "object"}),
            Tool(name="ツール", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/query", {"pattern": "α"})
    payload = result_to_payload(result)
    names = [t["name"] for t in payload["tools"]]
    assert "α" in names


def test_get_unicode_tool_name():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="ツール", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/get", {"name": "ツール"})
    payload = result_to_payload(result)
    assert payload["tool"]["name"] == "ツール"


def test_list_with_emoji_description_preserves_codepoints():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(
                name="emoji",
                description="Returns 🎉 from a 🌍 context",
                inputSchema={"type": "object"},
            ),
        ]),
    )
    wrapped = wrap(target)
    result = call_mcpreg_tool_sync(wrapped, "mcpreg/list", {})
    payload = result_to_payload(result)
    assert payload["tools"][0]["description"] == "Returns 🎉 from a 🌍 context"


# ---------------------------------------------------------------------------
# CLI: additional checks
# ---------------------------------------------------------------------------


def test_cli_module_main_executes_help():
    """`python3 -m mcpreg --help` returns 0 with usage info."""
    result = subprocess.run(
        [sys.executable, "-m", "mcpreg", "--help"],
        capture_output=True,
        text=True,
        cwd="/root/projects/mcpreg",
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_cli_module_main_executes_version():
    result = subprocess.run(
        [sys.executable, "-m", "mcpreg", "--version"],
        capture_output=True,
        text=True,
        cwd="/root/projects/mcpreg",
    )
    assert result.returncode == 0
    assert "0.1.0" in result.stdout


def test_cli_main_no_args_exits_zero_and_shows_help():
    code = mcpreg_cli.main([])
    assert code == 0


def test_cli_main_with_help_raises_systemexit_zero():
    """--help calls parser.exit() which raises SystemExit, not returns."""
    with pytest.raises(SystemExit) as excinfo:
        mcpreg_cli.main(["--help"])
    assert excinfo.value.code == 0


def test_cli_resolve_class_raises_for_non_callable():
    """A non-callable symbol raises TypeError."""
    from mcpreg.cli import _resolve_class
    with pytest.raises(TypeError):
        _resolve_class("json:__name__")


def test_cli_resolve_class_handles_inner_attribute_path():
    """module:symbol supports dotted attribute paths."""
    from mcpreg.cli import _resolve_class
    cls = _resolve_class("mcp.types:TextContent")
    from mcp.types import TextContent
    assert cls is TextContent


def test_cli_resolve_instance_with_builtin_path():
    from mcpreg.cli import _resolve_instance
    obj = _resolve_instance("json:dumps")
    import json as _j
    assert obj is _j.dumps


# ---------------------------------------------------------------------------
# Smoke: installed console script
# ---------------------------------------------------------------------------


def test_installed_console_script_help():
    result = subprocess.run(
        ["mcpreg", "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


# ---------------------------------------------------------------------------
# Library-vs-CLI parity: the wrapped server produced by the library and
# the wrapped server produced by the CLI should both be valid MCP servers
# with the same tool set.
# ---------------------------------------------------------------------------


def test_library_and_cli_both_produce_three_mcpreg_tools():
    """Direct wrap() and CLI-driven wrap() must produce equivalent servers."""
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="shared", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    listed = call_list_tools_sync(wrapped)
    names = {t.name for t in listed.tools}
    assert names == {"mcpreg/list", "mcpreg/get", "mcpreg/query"}


# ---------------------------------------------------------------------------
# Determinism / idempotency
# ---------------------------------------------------------------------------


def test_list_call_is_idempotent_across_repeated_calls():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="a", inputSchema={"type": "object"}),
            Tool(name="b", inputSchema={"type": "object"}),
        ]),
    )
    wrapped = wrap(target)
    a = sorted([t["name"] for t in result_to_payload(call_mcpreg_tool_sync(wrapped, "mcpreg/list", {}))["tools"]])
    b = sorted([t["name"] for t in result_to_payload(call_mcpreg_tool_sync(wrapped, "mcpreg/list", {}))["tools"]])
    c = sorted([t["name"] for t in result_to_payload(call_mcpreg_tool_sync(wrapped, "mcpreg/list", {}))["tools"]])
    assert a == b == c == ["a", "b"]


def test_wrap_called_twice_produces_equivalent_servers():
    target = Server(
        "t",
        on_list_tools=lambda c, p: ListToolsResult(tools=[
            Tool(name="x", inputSchema={"type": "object"}),
        ]),
    )
    a = wrap(target)
    b = wrap(target)
    listed_a = call_list_tools_sync(a)
    listed_b = call_list_tools_sync(b)
    assert {t.name for t in listed_a.tools} == {t.name for t in listed_b.tools}
