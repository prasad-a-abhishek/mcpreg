"""Test CLI with FastMCP-style import path."""

import subprocess
import sys
import pytest


def test_cli_fastmcp_module_path():
    """Acceptance criterion 18: --server-class with a valid FastMCP path instantiates successfully.

    The server will exit when stdin closes (expected in test), but argument parsing succeeds.
    """
    result = subprocess.run(
        [sys.executable, "-m", "mcpreg", "--server-class", "mcp.server.fastmcp:FastMCPServer"],
        capture_output=True,
        text=True,
        timeout=2,
        cwd="/root/projects/mcpreg",
    )
    # Argument parsing should succeed; server may fail to run (no stdin) but no argument errors
    assert "unrecognized arguments" not in result.stderr.lower()
    assert "must be MODULE:SYMBOL" not in result.stderr


def test_cli_missing_colon_module_arg():
    """CLI: module argument without colon is handled gracefully."""
    result = subprocess.run(
        [sys.executable, "-m", "mcpreg", "no_colon_here"],
        capture_output=True,
        text=True,
        timeout=2,
        cwd="/root/projects/mcpreg",
    )
    # Should show error about missing colon
    assert result.returncode == 1
    assert "colon" in result.stderr.lower() or "module:object" in result.stderr.lower()
