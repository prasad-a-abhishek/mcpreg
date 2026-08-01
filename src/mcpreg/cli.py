"""mcpreg CLI — stdio MCP server that wraps another MCP server for introspection.

Usage:

    mcpreg --help
    mcpreg --server-class mcp.server.mcpserver:MCPServer
    mcpreg --server-class my_pkg:MyServerClass
    mcpreg my_pkg.server:app

The CLI resolves the target server class or instance, wraps it via
:func:`mcpreg.wrap`, and runs the resulting wrapped server on stdio.
A non-zero exit code with a clear stderr message is returned for any
import or resolution error so the user can debug their setup.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import sys
from typing import Any

from mcpreg import wrap as _wrap


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcpreg",
        description=(
            "MCP tool registry introspection server. Wraps an existing MCP "
            "server and exposes its tools via the three mcpreg/* tools over "
            "stdio JSON-RPC."
        ),
    )
    parser.add_argument(
        "--server-class",
        metavar="MODULE:SYMBOL",
        help=(
            "Dotlish 'module:symbol' path to the server class to "
            "instantiate (no arguments). Example: "
            "mcp.server.mcpserver:MCPServer."
        ),
    )
    parser.add_argument(
        "module_spec",
        metavar="MODULE:OBJECT",
        nargs="?",
        help=(
            "Optional 'module:object' path to an existing server instance "
            "(e.g. my_server:app). Takes precedence over --server-class "
            "if both are provided."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 0.1.0",
    )
    return parser


def _resolve_instance(spec: str) -> Any:
    """Resolve a ``module:object`` spec to an existing object.

    Walks dotted attribute paths. Raises ``ModuleNotFoundError``,
    ``AttributeError``, or ``ValueError`` (missing colon) — the
    caller maps these to clean stderr messages.
    """
    if ":" not in spec:
        raise ValueError(
            f"Invalid module:object spec {spec!r}. Expected 'module:object' "
            "form (e.g. my_server:app)."
        )
    module_path, _, object_path = spec.partition(":")
    if not object_path:
        raise ValueError(
            f"Invalid module:object spec {spec!r}. Expected 'module:object'."
        )
    module = importlib.import_module(module_path)
    obj: Any = module
    for attr in object_path.split("."):
        obj = getattr(obj, attr)  # raises AttributeError on miss
    return obj


def _resolve_class(spec: str) -> Any:
    """Resolve a ``module:symbol`` spec to a callable class."""
    if ":" not in spec:
        raise ValueError(
            f"Invalid module:symbol spec {spec!r}. Expected 'module:symbol' "
            "form (e.g. mcp.server.mcpserver:MCPServer)."
        )
    module_path, _, symbol_name = spec.partition(":")
    if not symbol_name:
        raise ValueError(
            f"Invalid module:symbol spec {spec!r}. Expected 'module:symbol'."
        )
    module = importlib.import_module(module_path)
    cls = getattr(module, symbol_name, None)
    if cls is None:
        raise ImportError(
            f"Cannot find {symbol_name!r} in module {module_path!r}."
        )
    if not callable(cls):
        raise TypeError(
            f"{symbol_name!r} in module {module_path!r} is not callable."
        )
    return cls


def _resolve_target(args: argparse.Namespace) -> Any:
    """Pick the right resolver based on parsed args."""
    if args.module_spec:
        return _resolve_instance(args.module_spec)
    if args.server_class:
        cls = _resolve_class(args.server_class)
        return cls()
    raise SystemExit(0)


async def _run_stdio(wrapped: Any) -> None:
    """Run the wrapped server over stdio MCP transport."""
    from mcp.server.stdio import stdio_server

    async with stdio_server() as (read_stream, write_stream):
        await wrapped.run(
            read_stream,
            write_stream,
            wrapped.create_initialization_options(),
        )


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.server_class and not args.module_spec:
        parser.print_help()
        return 0

    try:
        target = _resolve_target(args)
    except (ValueError, ImportError, AttributeError, TypeError, ModuleNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    try:
        wrapped = _wrap(target)
    except Exception as exc:  # noqa: BLE001
        print(f"error: failed to wrap target server: {exc}", file=sys.stderr)
        return 1

    try:
        asyncio.run(_run_stdio(wrapped))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"error: stdio server crashed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
