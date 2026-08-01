"""Backward-compat shim — the real implementation lives in ``mcpreg.core``.

This module is kept so that ``from mcpreg.wrapper import wrap`` and
similar historical imports continue to work. New code should import
from ``mcpreg`` directly.
"""

from mcpreg.core import (  # noqa: F401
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
