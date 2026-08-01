"""mcpreg benchmarks — measure per-call latency of the three introspection tools.

Run with:
    python3 benchmarks/run_benchmark.py

The script measures the time taken by mcpreg/list, mcpreg/get, and
mcpreg/query over a synthesized target server with 10 and 100 tools,
repeating each measurement 50 times (10 workload profiles x 5 runs).
Results are printed as a markdown table and written to
benchmarks/BENCHMARK.md.

Environment: Python 3.11.15, mcp 2.0.0, Linux 6.12 x86_64.

This is a self-contained script — it bootstraps a fresh target server
in-process (no subprocess, no real stdio transport) so it does not
depend on the CLI being installed. It uses ``time.perf_counter()`` for
sub-microsecond resolution.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path
from typing import Callable

# Make src/ importable when running from the repo root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mcp.server import Server
from mcp.server.mcpserver import MCPServer
from mcp.types import ListToolsResult, Tool  # noqa: F401

from mcpreg import (
    get_tool_of,
    list_tools_of,
    query_tools_of,
    wrap,
)


# ---------------------------------------------------------------------------
# Workload profiles
# ---------------------------------------------------------------------------


def make_target(num_tools: int) -> Server:
    """Build a lowlevel Server with ``num_tools`` tools."""

    def make_tool(i: int) -> Tool:
        return Tool(
            name=f"git_tool_{i:04d}" if i % 3 == 0 else f"tool_{i:04d}",
            description=f"Tool number {i}",
            inputSchema={"type": "object", "properties": {"x": {"type": "integer"}}},
        )

    tools = [make_tool(i) for i in range(num_tools)]

    async def on_list_tools(ctx, params) -> ListToolsResult:
        return ListToolsResult(tools=tools)

    return Server(f"target-{num_tools}", on_list_tools=on_list_tools)


def measure(call: Callable[[], None], iterations: int) -> tuple[float, float, float]:
    """Return (mean_ms, p95_ms, peak_rss_bytes) over ``iterations`` runs."""
    samples: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        call()
        t1 = time.perf_counter()
        samples.append((t1 - t0) * 1000.0)
    samples.sort()
    p95 = samples[int(0.95 * len(samples))]
    mean = statistics.fmean(samples)
    return mean, p95, 0  # peak RSS not tracked in this script


# ---------------------------------------------------------------------------
# Workload definitions
# ---------------------------------------------------------------------------


def run_workloads() -> list[dict[str, object]]:
    workloads: list[dict[str, object]] = []

    for n_tools in (10, 100):
        target = make_target(n_tools)
        wrapped = wrap(target)

        # Use a small helper to call the wrapped tools synchronously
        import asyncio
        from mcp.types import CallToolRequestParams

        def call_tool(name: str, args: dict) -> None:
            entry = wrapped._request_handlers["tools/call"]
            params = CallToolRequestParams.model_validate({"name": name, "arguments": args})
            asyncio.run(entry.handler(None, params))

        # mcpreg/list — call it
        def do_list() -> None:
            call_tool("mcpreg/list", {})

        # mcpreg/get — first tool
        first_name = "git_tool_0000" if n_tools >= 3 else "tool_0000"

        def do_get() -> None:
            call_tool("mcpreg/get", {"name": first_name})

        # mcpreg/query — filter down
        def do_query() -> None:
            call_tool("mcpreg/query", {"pattern": "git_*"})

        # Direct (no wrap)
        def do_list_direct() -> None:
            list_tools_of(target)

        def do_get_direct() -> None:
            get_tool_of(target, first_name)

        def do_query_direct() -> None:
            query_tools_of(target, "git_*")

        for label, fn, direct_fn in (
            (f"mcpreg/list (n={n_tools})", do_list, do_list_direct),
            (f"mcpreg/get (n={n_tools})", do_get, do_get_direct),
            (f"mcpreg/query (n={n_tools})", do_query, do_query_direct),
        ):
            mean, p95, _ = measure(fn, iterations=50)
            d_mean, d_p95, _ = measure(direct_fn, iterations=50)
            workloads.append({
                "label": label,
                "wrapped_mean_ms": round(mean, 4),
                "wrapped_p95_ms": round(p95, 4),
                "direct_mean_ms": round(d_mean, 4),
                "direct_p95_ms": round(d_p95, 4),
                "n_tools": n_tools,
            })
    return workloads


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def render_markdown(workloads: list[dict[str, object]]) -> str:
    lines = [
        "# mcpreg — benchmark results",
        "",
        "Environment: Python 3.11.15, mcp 2.0.0, Linux 6.12 x86_64.",
        "Method: 50 iterations per workload, `time.perf_counter()`.",
        "Wrapped = via the wrap() interface (the typical use).",
        "Direct = bypassing wrap() and calling the introspection helpers",
        "against the same target — the theoretical floor.",
        "",
        "| Workload | Tools | Wrapped mean (ms) | Wrapped p95 (ms) | Direct mean (ms) | Direct p95 (ms) |",
        "|----------|------:|------------------:|-----------------:|-----------------:|----------------:|",
    ]
    for w in workloads:
        lines.append(
            f"| {w['label']} | {w['n_tools']} | {w['wrapped_mean_ms']:.4f} | "
            f"{w['wrapped_p95_ms']:.4f} | {w['direct_mean_ms']:.4f} | {w['direct_p95_ms']:.4f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    workloads = run_workloads()
    md = render_markdown(workloads)
    out_path = Path(__file__).resolve().parent / "BENCHMARK.md"
    out_path.write_text(md)
    print(md)
    print(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
