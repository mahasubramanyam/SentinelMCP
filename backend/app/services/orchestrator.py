"""Chat orchestration: route -> retrieve -> generate -> sanitise.

Routing is intentionally simple and auditable (keyword intent + tool
availability), not an LLM guessing which tool to call. The LLM only writes
the final answer from retrieved evidence — it never invents tool results.
"""

from __future__ import annotations

import re
import time

from app.core.config import get_settings
from app.core.schemas import ChatResponse, SecurityAlert, Source
from app.services import llm

settings = get_settings()

_SQL_HINTS = ("how many", "revenue", "count", "total", "sales", "orders", "trend", "analytics", "top ")
_TICKET_HINTS = ("create a ticket", "open a ticket", "report a problem", "help me", "broken", "issue with")
_SEARCH_HINTS = ("policy", "leave", "vpn", "remote", "handbook", "procedure", "how do i", "what is the")


def _route(message: str) -> str:
    low = message.lower()
    if any(h in low for h in _TICKET_HINTS):
        return "create_ticket"
    if any(h in low for h in _SQL_HINTS):
        return "run_analytics_query"
    if any(h in low for h in _SEARCH_HINTS):
        return "search_documents"
    return "search_documents"


async def run_chat(message: str, tools: dict, sanitizer=None) -> ChatResponse:
    started = time.perf_counter()
    tool_name = _route(message)
    fn = tools.get(tool_name)
    sources: list[Source] = []
    context_parts: list[str] = []
    tools_used: list[str] = []

    if fn is None:
        answer = f"The '{tool_name}' tool is not available right now."
        return ChatResponse(answer=answer, tools_used=tools_used, latency_ms=_ms(started))

    tools_used.append(tool_name)
    if tool_name == "search_documents":
        result = await fn(query=message, limit=5)
        for hit in result.get("results", []):
            sources.append(
                Source(tool=tool_name, title=hit.get("title", ""), snippet=hit.get("text", "")[:400],
                       score=hit.get("score"), reference=hit.get("doc_id", ""))
            )
            context_parts.append(f"[{hit.get('title','')}] {hit.get('text','')}")
    elif tool_name == "run_analytics_query":
        # The LLM normally drafts SQL; here we ask it to, then validate+run.
        sql_draft = await _draft_sql(message)
        result = await fn(sql=sql_draft)
        if not result.get("ok"):
            answer = f"I couldn't run that analytics query: {result.get('error', 'unknown error')}"
            return ChatResponse(answer=answer, sources=sources, tools_used=tools_used, latency_ms=_ms(started))
        rows = result.get("rows", [])
        sources.append(Source(tool=tool_name, title="Analytics query result", snippet=str(rows[0]) if rows else "no rows",
                              reference=sql_draft))
        context_parts.append(f"Query: {sql_draft}\nRows: {rows}")
    elif tool_name == "create_ticket":
        result = await fn(title=_ticket_title(message), description=message, priority="medium")
        label = "created (local stub)" if result.get("stub") else "created"
        answer = f"Ticket {result.get('ticket_id', '')} {label}: {result.get('status', '')}."
        sources.append(Source(tool=tool_name, title="Ticket", snippet=answer, reference=str(result.get("ticket_id", ""))))
        return ChatResponse(answer=answer, sources=sources, tools_used=tools_used, latency_ms=_ms(started))

    context = "\n\n".join(context_parts)
    if not context:
        answer = "I couldn't find anything relevant in the internal sources for that question."
        return ChatResponse(answer=answer, sources=sources, tools_used=tools_used, grounded=False, latency_ms=_ms(started))

    # Degraded-but-honest mode: no LLM credential configured (e.g. a preview
    # deployment). Show the retrieved evidence verbatim instead of erroring.
    if not (settings.anthropic_api_key or (settings.llm_fallback_base_url and settings.llm_fallback_api_key)):
        bullets = "\n".join(f"- {s.title}: {s.snippet[:220]}" for s in sources[:3])
        answer = (
            "No LLM provider is configured on this deployment, so no answer was generated. "
            "Retrieved evidence:\n" + bullets
        )
        return ChatResponse(answer=answer, sources=sources, tools_used=tools_used, latency_ms=_ms(started))

    result = await llm.complete(
        system=(
            "You are SentinelMCP, an internal enterprise assistant. Answer ONLY from the provided context. "
            "If the context doesn't answer the question, say so plainly. Be concise and cite document titles."
        ),
        user=f"Context:\n{context}\n\nQuestion: {message}\n\nAnswer:",
    )

    # Output sanitizer hooks in here (Step 3 swaps in the real one).
    grounded = True
    alerts: list[SecurityAlert] = []
    if sanitizer is not None:
        grounded, alerts = sanitizer.check(result.text, context)

    return ChatResponse(
        answer=result.text, sources=sources, alerts=alerts, tools_used=tools_used,
        grounded=grounded, latency_ms=_ms(started),
    )


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def _ticket_title(message: str) -> str:
    cleaned = re.sub(r"\s+", " ", message).strip()
    return cleaned[:80] or "Support request"


async def _draft_sql(message: str) -> str:
    """Ask the LLM for a single SELECT against analytics.orders; falls back to a safe count."""
    try:
        result = await llm.complete(
            system="You write ONE read-only PostgreSQL SELECT. Table: analytics.orders(id, created_at, total_cents, status). Output ONLY the SQL.",
            user=message,
            max_tokens=200,
        )
        sql = result.text.strip().strip("`").strip()
        if sql.upper().startswith("SELECT") or sql.upper().startswith("WITH"):
            return sql.split(";")[0]
    except Exception:
        pass
    return "SELECT count(*) AS n FROM analytics.orders"
