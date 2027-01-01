"""MCP server definition.

Uses the official ``mcp`` Python SDK ``FastMCP`` so the same handlers can be
served over stdio/HTTP for external MCP clients, and imported in-process by
the FastAPI app for low-latency local calls.

Step 2 registers the three production tools here.
"""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SentinelMCP")

# name -> async callable. Populated by @register_tool below / Step 2 tools.
TOOL_REGISTRY: dict = {}


def register_tool(name: str):
    """Decorator: register a handler on both FastMCP and the in-process registry."""

    def wrap(fn):
        TOOL_REGISTRY[name] = fn
        mcp.tool(name=name)(fn)
        return fn

    return wrap
