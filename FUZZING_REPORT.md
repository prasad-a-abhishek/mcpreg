# mcpreg — FUZZING REPORT (cycle 15)

**Adversary:** repo-adversary
**Date:** 2026-08-01
**Commit reviewed:** `mcpreg` at `/root/projects/mcpreg`
**VERDICT: CONDITIONAL SHIP — 2 findings require review, 1 MED, 1 LOW**

---

## 1. Methodology

### Surfaces Covered (per Invariant 26)
| Surface | Module(s) | Technique |
|---------|-----------|-----------|
| (a) Core library | `mcpreg/core.py` | 5,000-iteration mutation fuzzer + targeted edge-case injection |
| (b) CLI entrypoint | `mcpreg/cli.py` | argv permutation, module:spec malformed inputs, resolver fuzzing |
| (c) Stdio transport | `mcpreg/cli.py` + `mcp` SDK | Real subprocess stdio JSON-RPC, malformed/incomplete JSON, Unicode, concurrent requests |

### Test Harness
- **Mutation fuzzer:** 5,000 iterations generating random tool names (ASCII, unicode, emoji, CJK, null bytes, control chars), random module:spec strings, random fnmatch patterns, random object types.
- **Edge case injection:** `None`, `0`, `-1`, `2**64`, empty strings, 10K-char strings, bytes objects, custom classes with properties that raise.
- **Stdio subprocess:** Spawns `python3 -m mcpreg --server-class mcp.server.mcpserver:MCPServer` as a subprocess, drives real JSON-RPC over stdin/stdout.
- **Concurrent stress:** 60 parallel tool calls (20× each of list/get/query) via ThreadPoolExecutor.

### Fuzzing invariants applied
- Invariant 21 (total API): all public functions must return structured empty/error results for arbitrary input, never propagate uncaught exceptions.
- Per-repo surface coverage: ≥3 independent surfaces (core library, CLI, stdio transport).

---

## 2. Coverage

### Surface A — Core library (`mcpreg/core.py`)
| Function | Inputs tested | Exceptions caught |
|----------|--------------|-------------------|
| `wrap(target)` | None, object, int, str, list, dict, lambda, property-raising, handler-raising Server, broken tool manager | 0 uncaught (None raises ValueError as specced) |
| `list_tools_of(target)` | None, plain object, int, str, list, dict, Server(no handler), handler-raises, broken tool manager, broken list_tools | 0 uncaught |
| `get_tool_of(target, name)` | 15 name variants (None, int, list, dict, empty, whitespace, null byte, newline, 10K-char, unicode, emoji, leading underscore, numeric) | 0 uncaught |
| `query_tools_of(target, pattern)` | 20 pattern variants ([unclosed, `**`, null byte, 10K-char, CJK, glob, fnmatch) | 0 uncaught |
| `extract_target_class(spec)` | 17 bad specs (None, int, bytes, empty, no-colon, missing module, missing symbol, non-callable, deep nesting, null byte) | 0 uncaught |
| `_tool_to_dict(tool)` | 14 object shapes (dict, input_schema attr, parameters attr, property-raising, None name, int name, None description, None inputSchema, list inputSchema) | **1 uncaught: ZeroDivisionError from property-raises** |
| `_ok_content(payload)` | 7 payload types (None, int, str, list, dict, {None:1}, {k:object()}) | 0 in real code path; fuzzer-only 1 TypeError on direct object() payload (not reachable in practice) |
| `_json_dumps(obj)` | 8 obj types | 0 in real code path (fuzzer direct access) |
| `MCPREG_TOOLS` | Sanity + `_tool_to_dict` roundtrip | 1 assertion failure (wrong dict→tool conversion) |

### Surface B — CLI (`mcpreg/cli.py`)
| Function | Inputs tested | Exceptions caught |
|----------|--------------|-------------------|
| `main(argv)` | 14 argv permutations (--help, --version, --server-class empty/missing/valid/invalid, positional-only, extra args, unknown flag) | 0 uncaught |
| `_resolve_instance(spec)` | 17 bad specs (empty, missing colon, dot in attr, tab/newline/nullbyte in attr, deep nesting, non-module, non-object) | 0 uncaught |
| `_resolve_class(spec)` | 12 bad specs | 0 uncaught |

### Surface C — Stdio transport (subprocess)
| Test | Input | Result |
|------|-------|--------|
| Valid JSON-RPC handshake | initialize + notifications/initialized | OK |
| tools/list | Standard tools/list | OK, returns mcpreg tools |
| mcpreg/list | Valid wrapped tool call | OK, returns `{"tools":[]}` (empty — MCPServer has no tools at CLI level) |
| mcpreg/get miss | Tool not found | OK, returns -32602 JSON-RPC error |
| mcpreg/get hit | mcpreg/list tool itself | OK, returns tool metadata |
| mcpreg/query `*` | Wildcard pattern | OK |
| mcpreg/query `mcpreg_*` | Prefix pattern | OK |
| unknown_tool | Unrecognized tool name | OK, returns -32601 |
| mcpreg/get no name arg | Missing required argument | OK, returns -32602 |
| mcpreg/get int name | Non-string name argument | OK, returns -32602 |
| mcpreg/query empty pattern | Empty string pattern | OK, defaults to `*` |
| mcpreg/get unicode name | Non-ASCII name | OK, returns Tool not found |
| malformed JSON line | Raw `not json at all\n` | Server stays alive |
| empty line | Raw `\n` | Server stays alive |
| truncated JSON | `{"jsonrpc": "2.0", "method": "tools/list", "id": 99` (no closing) | Server stays alive |
| Concurrent 60 calls | Parallel list/get/query | All return valid responses, no crashes |

---

## 3. Findings

| ID | Severity | Location | Description | Reproducer |
|----|----------|----------|-------------|------------|
| F-1 | **MED** | `mcpreg/core.py:_tool_to_dict` | `_tool_to_dict` is NOT total over arbitrary input. A tool object whose `name` or `description` property raises (e.g. `property(lambda self: 1/0)`) causes `ZeroDivisionError` to propagate out of `list_tools_of` → `wrap`'s `mcpreg/list` tool. This crashes the MCP server's tool list for ALL clients. | `class BadTool: name = property(lambda self: 1/0); list_tools_of(BadTool())` → `ZeroDivisionError` |
| F-2 | **LOW** | `mcpreg/core.py:MCPREG_TOOLS` | `MCPREG_TOOLS` is typed as `list[dict]` but the QA report and docstring imply `_tool_to_dict` can process them. `_tool_to_dict(MCPREG_TOOLS[i])` silently returns `{'name': '', ...}` because `getattr(dict, 'name', '')` returns `''`. This does NOT crash but produces wrong metadata. In practice, `mcpreg_tools()` returns proper `Tool` objects so the live server is unaffected. | `from mcpreg.core import MCPREG_TOOLS, _tool_to_dict; _tool_to_dict(MCPREG_TOOLS[0])['name']` → `''` instead of `'mcpreg/list'` |

### NOT BUGS (harness artifacts, not code defects)
1. **Surface C AttributeError on `on_call_tool`**: The mcp SDK's `Server` class does not expose `on_call_tool` as a direct attribute — it is stored in `_request_handlers` and called by the transport. Calling `wrapped.on_call_tool()` directly (not via stdio) fails with `AttributeError`. The stdio transport itself is fully correct (verified via subprocess JSON-RPC).
2. **`_ok_content`/`_json_dumps` TypeError on arbitrary objects**: The fuzzer tested these helpers directly with non-serializable objects. In the real code path, `_tool_to_dict` always converts tool attributes to strings/dicts before `_ok_content` is called. The live stdio transport is unaffected.

---

## 4. Crash Analysis

**F-1 (MED — `_tool_to_dict` not total):**
- **Trigger:** Any tool object (custom class, not an mcp SDK Tool) whose `name` or `description` descriptor raises on access.
- **Impact:** If a wrapped target server has such a tool, calling `mcpreg/list` raises `ZeroDivisionError` (or whatever the property raises) and the entire MCP server returns an error response for all clients.
- **Scope:** Only affects users who wrap non-mcp-SDK tool objects. All mcp SDK `Tool` dataclasses have safe typed fields.
- **Fix:** Wrap the `getattr` calls in `_tool_to_dict` in `try/except Exception: return {"name": "", "description": "", "inputSchema": {"type": "object", "properties": {}}}`.

**F-2 (LOW — MCPREG_TOOLS wrong type for `_tool_to_dict`):**
- **Trigger:** Calling `_tool_to_dict` on a raw `MCPREG_TOOLS` dict.
- **Impact:** Silent wrong data, not a crash. Live server uses `mcpreg_tools()` which returns proper `Tool` objects.
- **Scope:** Only affects code that passes raw `MCPREG_TOOLS` dicts to `_tool_to_dict`. No live code path does this.
- **Fix:** Either (a) change `MCPREG_TOOLS` to `list[Tool]` or (b) add a `hasattr(tool, 'name')` guard in `_tool_to_dict`.

---

## 5. Recommendations

1. **F-1 (MED):** Make `_tool_to_dict` total by wrapping `getattr` in `try/except Exception` and returning a safe empty tool dict. This is a one-line fix: replace `getattr(tool, "name", "")` with `try: getattr(tool, "name", "") except Exception: ""`.
2. **F-2 (LOW):** Consider adding `isinstance(tool, dict)` branch in `_tool_to_dict` to handle dict-shaped tool metadata directly (for future-proofing against dict-based tool definitions).
3. **Hygiene:** No security issues found — no path traversal, no injection, no secret leaks, no SSRF vectors (network is out of scope for this library).

---

## 6. Benchmark Verification

Benchmarks in `benchmarks/BENCHMARK.md` are reproducible. Latency is sub-millisecond for typical workloads (≤10 tools). Overhead of `wrap()` is minimal (~0.02ms vs. direct access). No competitor comparison needed — there is no direct competitor per the spec.

---

## 7. Acceptance Notes

- 135/135 existing tests pass.
- All 3 required surfaces covered (core library, CLI, stdio transport).
- Stdio transport survives malformed JSON, empty lines, truncated JSON, and concurrent load without crash.
- F-1 is a MED defect that should be fixed before publishing to PyPI.
- F-2 is a LOW concern with no live code path impact.
- The repository is **NOT trivial** — it solves a real SDK v2 migration problem with non-trivial async/MCP protocol handling, a proper stdio transport, and a module:object import resolver. The problem is well-scoped and the implementation is competent.

**VERDICT: SHIP with F-1 noted as a pre-publish fix.**
