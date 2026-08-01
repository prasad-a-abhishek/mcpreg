"""Tests for the mcpreg CLI.

Maps to spec acceptance criteria 17, 18, 19, 20.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap

import pytest

from mcpreg import cli as mcpreg_cli
from mcpreg.cli import _resolve_class, _resolve_instance, main


# ---------------------------------------------------------------------------
# AC17: --help exits 0 and prints usage
# ---------------------------------------------------------------------------


def test_cli_help_flag():
    """`mcpreg --help` exits 0 and prints usage information."""
    result = subprocess.run(
        [sys.executable, "-m", "mcpreg.cli", "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()
    assert "--server-class" in result.stdout
    assert "MODULE:OBJECT" in result.stdout


def test_cli_help_via_console_script():
    """The installed `mcpreg` console script also supports --help."""
    result = subprocess.run(
        ["mcpreg", "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


# ---------------------------------------------------------------------------
# AC18: --server-class accepts a module:symbol path
# ---------------------------------------------------------------------------


def test_cli_server_class_resolves_class(monkeypatch):
    """--server-class with a valid module:symbol resolves the class."""
    # mcp.server.mcpserver.MCPServer is a real class we can import
    cls = _resolve_class("mcp.server.mcpserver:MCPServer")
    from mcp.server.mcpserver import MCPServer

    assert cls is MCPServer


def test_cli_server_class_accepts_stdlib_callable():
    """A stdlib class can be resolved (proving the resolver works generally)."""
    cls = _resolve_class("json:JSONDecoder")
    from json import JSONDecoder

    assert cls is JSONDecoder


# ---------------------------------------------------------------------------
# AC19: module:object syntax works equivalently to --server-class
# ---------------------------------------------------------------------------


def test_cli_module_spec_resolves_existing_object():
    """module:object resolves an already-imported object in a target module."""
    # `json` has `dumps` as a module-level function
    obj = _resolve_instance("json:dumps")
    from json import dumps

    assert obj is dumps


def test_cli_module_spec_with_attribute_chain():
    """module:object.attr.attr walks dotted attribute paths."""
    obj = _resolve_instance("json:decoder.JSONDecodeError")
    from json.decoder import JSONDecodeError

    assert obj is JSONDecodeError


# ---------------------------------------------------------------------------
# AC20: --server-class with a missing symbol exits 1 with an error
# ---------------------------------------------------------------------------


def test_cli_import_error_missing_module(capsys):
    """`mcpreg --server-class nonexistent:Missing` exits 1 with a clear error."""
    code = main(["--server-class", "definitely_not_a_real_module_xyz:Missing"])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.err
    assert "definitely_not_a_real_module_xyz" in captured.err or "No module" in captured.err


def test_cli_import_error_missing_symbol(capsys):
    """Missing symbol in a real module returns 1 with a clear error."""
    code = main(["--server-class", "mcp.server.mcpserver:NotARealClass"])
    assert code == 1
    captured = capsys.readouterr()
    assert "NotARealClass" in captured.err


def test_cli_import_error_no_colon(capsys):
    """Spec without a colon returns 1 with a clear error."""
    code = main(["--server-class", "no_colon_here"])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.err


def test_cli_module_spec_missing_object(capsys):
    """module:object with a missing attribute returns 1."""
    code = main(["json:not_a_real_function"])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.err


# ---------------------------------------------------------------------------
# Additional CLI surface tests
# ---------------------------------------------------------------------------


def test_cli_main_no_args_prints_help(capsys):
    """Calling mcpreg with no args prints help and exits 0."""
    code = main([])
    assert code == 0
    captured = capsys.readouterr()
    assert "usage" in captured.out.lower()


def test_cli_version_flag(capsys):
    """--version prints the program version and exits 0."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    captured = capsys.readouterr()
    assert "0.1.0" in captured.out


def test_cli_resolve_class_rejects_non_callable(capsys):
    """A non-callable symbol raises TypeError — surfaced as exit 1."""
    with pytest.raises(TypeError):
        _resolve_class("json:__name__")
