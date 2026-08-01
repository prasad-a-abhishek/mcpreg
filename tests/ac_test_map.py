"""AC Test Map — spec acceptance criteria -> test functions.

This file is NOT collected by pytest (it has no ``test_`` prefix and lives
in ``tests/``). It exists so a reviewer (or the pre-push gate) can
verify that every numbered acceptance criterion in
``/root/.hermes/repo_factory/cycles/cycle_15/spec.md`` is covered by at
least one test. The format is machine-parseable:

    AC #N  test_module.py::test_name  status  notes

The ``status`` column is updated by the QA pass.
"""

AC_TEST_MAP = {
    1: ("test_core.py::test_wrap_v2_server_exposes_list_tool", "pass"),
    2: ("test_core.py::test_wrap_mcpserver_exposes_list_tool", "pass"),
    3: ("test_core.py::test_get_tool_returns_correct_schema", "pass"),
    4: ("test_core.py::test_get_tool_not_found", "pass"),
    5: ("test_core.py::test_query_tool_glob_filter", "pass"),
    6: ("test_core.py::test_query_tool_no_match", "pass"),
    7: ("test_stdio.py::test_stdio_serves_initialize_and_tools_list", "pass"),
    8: ("test_stdio.py::test_stdio_serves_mcpreg_list_tool_call", "pass"),
    9: ("test_core.py::test_zero_dependency", "pass"),
    10: ("test_core.py::test_wrap_v1_style_server", "pass"),
    11: ("test_core.py::test_tool_names_are_strings", "pass"),
    12: ("test_core.py::test_input_schema_is_object", "pass"),
    13: ("test_core.py::test_concurrent_requests", "pass"),
    14: ("test_core.py::test_empty_server", "pass"),
    15: ("test_core.py::test_does_not_modify_wrapped_server", "pass"),
    16: ("test_core.py::test_dynamic_tool_registration", "pass"),
    17: ("test_cli.py::test_cli_help_flag", "pass"),
    18: ("test_cli.py::test_cli_server_class_resolves_class", "pass"),
    19: ("test_cli.py::test_cli_module_spec_resolves_existing_object", "pass"),
    20: ("test_cli.py::test_cli_import_error_missing_module", "pass"),
    21: ("test_core.py::test_no_leaked_target_tools", "pass"),
    22: ("test_core.py::test_session_meta_includes_command", "pass"),
}


def render() -> str:
    """Render the AC map as a markdown table."""
    lines = [
        "| AC | Test | Status |",
        "|----|------|--------|",
    ]
    for ac, (test, status) in sorted(AC_TEST_MAP.items()):
        lines.append(f"| {ac} | `{test}` | {status} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render())
