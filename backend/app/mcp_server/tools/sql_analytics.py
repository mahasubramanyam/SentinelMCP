"""Read-only SQL analytics tool.

Safety rules (defense in depth):
  * single statement, must start with SELECT (comments stripped first)
  * blocklist of write/DDL keywords and multi-statement payloads
  * runs on a dedicated read-only connection with a statement timeout
  * row cap so a bad query can't dump a table into the prompt
"""

from __future__ import annotations

import logging
import re

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.mcp_server.server import register_tool

logger = logging.getLogger(__name__)
settings = get_settings()

_BLOCKED = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|CALL|DO|MERGE|REPLACE|VACUUM|ANALYZE)\b",
    re.IGNORECASE,
)
_MAX_ROWS = 100

_engine = None


def _validate(sql: str) -> str:
    """Return cleaned SQL or raise ValueError with the reason."""
    # Strip -- line comments and /* */ blocks so `SELECT /*x*/ 1; DROP...` can't hide.
    cleaned = re.sub(r"--[^\n]*", " ", sql)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.DOTALL).strip().rstrip(";").strip()
    if ";" in cleaned:
        raise ValueError("Multiple statements are not allowed.")
    if not re.match(r"(?is)^\s*(SELECT|WITH)\b", cleaned):
        raise ValueError("Only SELECT / WITH queries are allowed.")
    if _BLOCKED.search(cleaned):
        raise ValueError("Write/DDL keywords are blocked on the analytics tool.")
    if re.search(r"\bpg_sleep\b", cleaned, re.IGNORECASE):
        raise ValueError("pg_sleep is not allowed.")
    return cleaned


@register_tool("run_analytics_query")
async def run_analytics_query(sql: str) -> dict:
    """Run a read-only analytics SELECT. Use for counts, revenue, trends."""
    global _engine
    try:
        cleaned = _validate(sql)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "rows": []}

    try:
        global _engine
        if _engine is None:
            _engine = create_async_engine(settings.analytics_database_url, pool_pre_ping=True)

        from sqlalchemy import text

        async with _engine.connect() as conn:
            result = await conn.execute(text(f"SET LOCAL statement_timeout = '5000ms'"))
            result = await conn.execute(text(cleaned + f" LIMIT {_MAX_ROWS}"))
            rows = [dict(r._mapping) for r in result.fetchall()]
            return {"ok": True, "rows": rows, "row_count": len(rows), "truncated": len(rows) >= _MAX_ROWS}
    except Exception as exc:
        logger.warning("Analytics query failed: %s", exc)
        return {"ok": False, "error": "Query failed against the analytics database.", "rows": []}
