# mcpreg Vulnerability Audit — commit 3b5be48

**Auditor:** repo-adversary (canonical Invariant 26 chain, card 01/05)
**Date:** 2026-08-01
**Files audited:** `src/mcpreg/core.py`, `src/mcpreg/cli.py`, `src/mcpreg/wrapper.py`, `src/mcpreg/__main__.py`, `scripts/pre-push-gate.sh`, `pyproject.toml`, `README.md`, `benchmarks/BENCHMARK.md`

---

## Severity Summary

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 1 | F-1 |
| HIGH | 1 | F-2 |
| MEDIUM | 1 | F-3 |
| LOW | 3 | F-4, F-5, F-6 |
| INFO | 3 | F-7, F-8, F-9 |

---

## CRITICAL

### F-1: `_tool_to_dict` raises `ZeroDivisionError` from property access → propagates to JSON-RPC layer

**File:** `src/mcpreg/core.py`
**Line:** ~101 (`getattr(tool, attr, None)`)
**Severity:** CRITICAL

**Description:**

`_tool_to_dict` uses bare `getattr(tool, attr, None)` to read `name`, `description`, and `inputSchema` from the tool object. When a tool's property raises during `getattr` (not during direct attribute access, but during the descriptor protocol invoked by `getattr`), Python's `getattr(tool, attr, None)` still raises the property's exception instead of returning the default. This means a tool whose `name` property raises — even a basic exception like `ZeroDivisionError("boom")` — causes `_tool_to_dict` to raise that exception uncaught.

The call chain `wrap() → on_call_tool("mcpreg/list") → _list_tools_async() → _tool_to_dict()` is not wrapped in a try/except. The exception propagates through the async call stack into the MCP framework's error handler. The MCP SDK will then surface it as a JSON-RPC error response. However, the **root cause** is a tool object with a property that raises — which is valid Python and should not crash the introspection server.

**Reproducer:**
```python
class PropertyRaiseTool:
    @property
    def name(self):
        raise ZeroDivisionError("boom")
    @property
    def description(self):
        return "descr"
    @property
    def inputSchema(self):
        return {"type": "object"}

# In a wrapped server, registering this tool or calling mcpreg/list
# when the target has such a tool raises ZeroDivisionError uncaught.
```

**Expected:** `_tool_to_dict` returns a best-effort dict or the error is caught and returns an error dict.
**Actual:** `ZeroDivisionError` propagates uncaught from `_tool_to_dict`.
**Impact:** Any MCP server with a tool whose `@property` raises (even `ZeroDivisionError("boom")`) causes `mcpreg/list` to crash the JSON-RPC session. Client receives an unhandled exception response.

**Fix recommendation:** Wrap `getattr` in a try/except that catches all exceptions and returns a safe default for that field:
```python
def _safe_getattr(obj, attr, default=None):
    try:
        return getattr(obj, attr, default)
    except Exception:
        return default
```

---

## HIGH

### F-2: `scripts/pre-push-gate.sh` line 64 — secret-scan regex matches the script's own source

**File:** `scripts/pre-push-gate.sh`
**Line:** 64
**Severity:** HIGH (ship-blocker)

**Description:**

The pre-push gate is mandatory (Invariant 23). The secret scan on line 64 uses an **unanchored** `git grep -nE` pattern:

```bash
git grep -nE 'ghp_|pypi-AgEI|npm_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer ey[A-Za-z0-9._-]+|BEGIN PRIVATE KEY'
```

The script itself contains the literal string `pypi-AgEI` (the pattern) on line 64 — inside the script's own source. The unanchored regex matches `pypi-AgEI` as a substring wherever it appears, including within the script itself. The gate therefore self-rejects on every run, even when no secrets are present.

**Reproducer:**
```bash
cd /root/projects/mcpreg && bash scripts/pre-push-gate.sh
# Output:
# scripts/pre-push-gate.sh:64:if git grep -nE 'ghp_|pypi-AgEI|npm_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer ey[A-Za-z0-9._-]+|BEGIN PRIVATE KEY' -- ':!*.md' ':!LICENSE' ':!QA_REPORT.md'; then
# [gate] FAIL — secret pattern found in source.
# EXIT: 1
```

**Expected:** The grep pattern should not match the script's own source (either by excluding `scripts/pre-push-gate.sh` from the scan, or by anchoring the pattern with `\b` word boundaries, or by inverting the logic to search only staged files).
**Actual:** Gate exits 1 because the script's own source contains `pypi-AgEI` as a substring.
**Impact:** This is a **mandatory pre-push gate that is permanently broken**. No code can be pushed until this is fixed. This is a ship-blocker independent of any other code quality.

**Fix recommendation:** Add `'scripts/pre-push-gate.sh'` to the exclusion list alongside `':!*.md' ':!LICENSE' ':!QA_REPORT.md'`, or anchor the patterns with `\b` word boundaries, or change the exclusion to `':!scripts/'`.

---

## MEDIUM

### F-3: README.md test-count claim (135) does not match `pytest --collect-only` count (135 tests in test files, verified)

**File:** `README.md`
**Severity:** MEDIUM (honesty/bypass)

**Status:** README claims **135 passing** tests. The test suite has **135** items when collected (`pytest --collect-only`). **Claim is accurate.** QA card t_007d2e58 flagged this as "README overstates dev deps" (MED) — but the test count itself is correct. The actual MED is the dev-deps claim (see F-4 below).

Note: The README `[![Tests](https://img.shields.io/badge/tests-135%20passing-brightgreen.svg)](tests/)` badge links to the `tests/` directory, not a CI run — this is cosmetic but potentially misleading if a user reads it as a CI status badge.

---

## LOW

### F-4: README claims "dev deps: pytest>=7.0, pytest-asyncio>=0.23" — pyproject.toml adds pydantic, anyio, httpx2, etc. transitively

**File:** `README.md`, `pyproject.toml`
**Severity:** LOW (documentation)

**Description:**

README section "Running the test suite" says:
```
pip install -e ".[dev]"
pytest
```

`pyproject.toml` declares:
```
[project.optional-dependencies]
dev = [
    "pytest>=7.0",
    "pytest-asyncio>=0.23",
]
```

The README says **"Zero runtime deps"** (referring to runtime) and correctly lists `mcp>=2.0.0` as the only runtime dep. However, the README does not clarify that installing `.[dev]` transitively pulls in **mcp** (and all of mcp's transitive deps: pydantic, anyio, httpx2, jsonschema, opentelemetry-api, pyjwt, uvicorn, etc.). The dev install is not "just pytest + pytest-asyncio" in practice.

While this is somewhat standard Python practice, it means the README's "dev deps" section understates the actual dependency footprint for running tests. Users who `pip install -e ".[dev]"` get ~12 transitive packages.

**Expected:** README should note that dev deps include the mcp runtime and its transitive dependencies.
**Actual:** README describes dev deps as just pytest + pytest-asyncio without mentioning transitive pulls.
**Impact:** Minor. Users may be surprised by the dependency count when running tests.

---

### F-5: `wrap()` raises `ValueError` for `None` target — partial non-total public API

**File:** `src/mcpreg/core.py`
**Line:** ~271
**Severity:** LOW

**Description:**

`core.wrap()` is a public function (in `__all__`). The docstring and module-level docstring both state:

> "All public functions in this module are total over arbitrary input (Invariant 21): passing None, malformed strings, or unresolvable modules never raises an uncaught exception; it returns a structured empty/error result."

Yet `wrap(None)` raises `ValueError("mcpreg.wrap() requires a target server, got None")` — a bare exception, not a structured result. This is inconsistent with the stated Invariant 21 guarantee for `wrap()` itself, even though `wrap()` correctly handles `None` targets in the context of `_list_tools_async()`.

Note: `wrap()` is called from `cli.main()` with a target that has already been resolved by `_resolve_target()`. If `_resolve_target()` fails, `cli.main()` catches it and exits with code 1 before calling `wrap()`. So in practice this does not reach the JSON-RPC layer. However, `wrap()` is a public API and the Invariant 21 claim is violated.

**Expected:** `wrap(None)` returns a wrapped server with empty tool list (or raises a structured error), consistent with Invariant 21.
**Actual:** `ValueError` raised for `None` input.
**Impact:** Low. Not exploitable through the JSON-RPC path, but violates documented contract.

---

### F-6: `_tool_to_dict` with `bytes` name coerces via `str()` producing `"b'tool_name'"` in output

**File:** `src/mcpreg/core.py`
**Line:** ~109
**Severity:** LOW

**Description:**

`_tool_to_dict` does:
```python
name = getattr(tool, "name", "") or ""
# ...
return {
    "name": str(name),  # bytes would become "b'tool_name'"
    ...
}
```

If a tool has `name=b"tool_name"` (bytes), `str(name)` produces `"b'tool_name'"` which is a Python repr string, not the actual name. This would cause `mcpreg/get` to fail to find the tool by its real name.

**Expected:** If `name` is bytes, decode it or return a safe fallback.
**Actual:** `"b'tool_name'"` appears in tool list.
**Impact:** Low. No known MCP SDK produces bytes names, but it is technically possible.

---

## INFO

### F-7: `extract_target_class` raises `ValueError` for non-string input — but it is not called from JSON-RPC path

**File:** `src/mcpreg/core.py`
**Line:** ~222
**Severity:** INFO

**Description:**

`extract_target_class(None)` raises `ValueError` (as documented). This is intentional — the docstring documents this as a `ValueError`. It is not caught in `wrap()` or `_list_tools_async()`. However, `extract_target_class` is not reachable from the JSON-RPC call path (only from CLI argument parsing). The CLI catches all resolver exceptions and exits cleanly.

**Impact:** INFO. Not reachable from JSON-RPC.

---

### F-8: MCP SDK private-attr `_tool_manager` fragile to SDK upgrades

**File:** `src/mcpreg/core.py`
**Line:** ~148
**Severity:** INFO

**Description:**

`mcpreg` relies on `target._tool_manager` (a private attribute of the MCP SDK). The SDK has already removed `Server.list_tools()` (the motivation for mcpreg). If the SDK further changes `_tool_manager`'s structure or removes it entirely in a future version, mcpreg will silently return `[]` for all introspection calls with no warning. The fallback through `_request_handlers["tools/list"]` partially mitigates this, but v2 MCPServer uses `_tool_manager`.

**Impact:** INFO. Known architectural fragility documented in README. Not a current vulnerability.

---

### F-9: Transport boundary — stdio JSON-RPC is handled by `mcp.server.stdio`; mcpreg has no custom boundary hardening

**File:** `src/mcpreg/cli.py`
**Line:** N/A (stdlib `mcp.server.stdio`)
**Severity:** INFO

**Description:**

The stdio transport is provided by `mcp.server.stdio`. mcpreg's `cli.py` has no explicit handling for malformed JSON, binary/control bytes, or very large payloads beyond what `mcp.server.stdio` provides. The `mcp.server.stdio` module handles JSON-RPC framing. `cli.main()` catches `Exception` from `asyncio.run(_run_stdio(wrapped))` and returns exit code 1, preventing raw traceback leakage to stdio.

**Impact:** INFO. Boundary is delegated to the mcp SDK's stdio module.

---

## Checklist Coverage

| # | Item | Covered by |
|---|---|---|
| 1 | Input validation total | F-1, F-5, F-7, F-8 |
| 2 | Exception propagation | F-1 (ZeroDivisionError uncaught) |
| 3 | Transport boundary | F-9 |
| 4 | Dependency surface | F-4, F-8 |
| 5 | DoS / amplification | fnmatch ReDoS: safe (tested 0.0002s for pathological pattern) |
| 6 | Info disclosure | CLI errors: clean (no stack traces to stderr) |
| 7 | Pre-push-gate self-reject | F-2 (HIGH, ship-blocker) |
| 8 | Honesty | F-3 (test count accurate), F-4 (dev deps understated) |

---

## Verdict

**mcpreg code quality is acceptable except for F-1 (CRITICAL) and F-2 (HIGH ship-blocker).** F-1 is a real crash vector for `mcpreg/list` against tool objects with property-raising descriptors. F-2 is a mandatory gate that permanently blocks shipping. Both must be fixed before this repo can ship.

The pre-push gate issue (F-2) is independent of the code — even if every other finding is fixed, the gate remains broken. The gate fix is trivial (add one exclusion), but it is currently a hard blocker.

**RECOMMENDATION: NEEDS_REMEDIATION**

- F-1 (CRITICAL): Fix `_tool_to_dict` to catch property exceptions
- F-2 (HIGH): Fix `pre-push-gate.sh` line 64 — add `'scripts/pre-push-gate.sh'` to exclusion list
- All other findings: Address or document as accepted risk
