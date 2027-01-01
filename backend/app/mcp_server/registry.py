"""Dynamic tool discovery.

The FastAPI app never hardcodes tool names. At startup it imports the MCP
server registry and binds whatever tools are registered there — adding a
tool is a one-line registration in ``server.py``.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

ToolFn = Callable[..., Awaitable[Any]]


async def discover_tools() -> dict[str, ToolFn]:
    """Return {tool_name: callable} for every tool the MCP server exposes."""
    import app.mcp_server.tools  # noqa: F401  (side effect: registers all tools)
    from app.mcp_server.server import TOOL_REGISTRY

    return dict(TOOL_REGISTRY)
