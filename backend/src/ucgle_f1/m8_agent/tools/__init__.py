"""M8 tool surface.

Each file defines typed, idempotent tool functions, a ``TOOL_SPECS`` list
and ``TOOL_INPUTS``, the model of each tool's arguments (the schema a spec
advertises is that model's). This module assembles both for ``list_tools`` /
``describe_tool`` / ``get_capabilities`` and the dispatcher.
"""

from __future__ import annotations

from . import introspection, patch, research, simulator

ALL_TOOL_SPECS = simulator.TOOL_SPECS + research.TOOL_SPECS + patch.TOOL_SPECS + introspection.TOOL_SPECS
TOOL_INPUTS = {
    **simulator.TOOL_INPUTS, **research.TOOL_INPUTS, **patch.TOOL_INPUTS, **introspection.TOOL_INPUTS,
}

__all__ = ["ALL_TOOL_SPECS", "TOOL_INPUTS"]
