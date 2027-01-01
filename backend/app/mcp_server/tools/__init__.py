"""Importing this package registers every tool on the MCP server."""

from app.mcp_server.tools import sql_analytics, ticketing, vector_search  # noqa: F401
