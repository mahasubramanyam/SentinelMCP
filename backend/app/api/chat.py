"""Chat endpoint: firewall -> orchestrator -> sanitizer -> audit."""

import time
import uuid

from fastapi import APIRouter, Request

from app.core.schemas import AuditRecord, ChatRequest, ChatResponse, SecurityAlert
from app.guardrails import InputFirewall, OutputSanitizer
from app.observability.langfuse_client import trace_chat
from app.services.orchestrator import run_chat

router = APIRouter(tags=["chat"])

# Singletons — Presidio engine construction is expensive; build once at import
# when enabled, otherwise the firewall falls back to regex redaction.
_firewall: InputFirewall | None = None
_sanitizer = OutputSanitizer()


def _get_firewall() -> InputFirewall:
    global _firewall
    if _firewall is None:
        _firewall = InputFirewall()
    return _firewall


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, payload: ChatRequest) -> ChatResponse:
    started = time.perf_counter()
    trace_id = str(uuid.uuid4())
    tools = await _get_tools(request)

    # 1) Input firewall — block injections, redact PII.
    fw = _get_firewall().check(payload.message)
    if fw.blocked:
        resp = ChatResponse(
            answer="I can't process that request — it was blocked by the security firewall.",
            alerts=fw.alerts,
            trace_id=trace_id,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        await _audit(request, trace_id, payload.user_id, sanitized_prompt="", resp=resp, blocked=True)
        return resp

    # 2) Orchestrated tool use + generation on the SANITIZED prompt only.
    try:
        resp = await run_chat(fw.sanitized_text, tools, sanitizer=_sanitizer)
    except RuntimeError as exc:
        resp = ChatResponse(
            answer=f"Retrieval/config issue: {exc}",
            alerts=fw.alerts,
            trace_id=trace_id,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        await _audit(request, trace_id, payload.user_id, sanitized_prompt=fw.sanitized_text, resp=resp, blocked=False)
        return resp
    resp.trace_id = trace_id
    resp.alerts = fw.alerts + resp.alerts
    resp.latency_ms = round((time.perf_counter() - started) * 1000, 1)

    # 3) Audit (sanitized prompt only — raw PII never hits the log either).
    await _audit(request, trace_id, payload.user_id, sanitized_prompt=fw.sanitized_text, resp=resp, blocked=False)
    trace_chat(trace_id, payload.user_id, fw.sanitized_text, resp.answer, resp.tools_used, resp.alerts, resp.latency_ms)
    return resp


async def _get_tools(request: Request) -> dict:
    """Tools are discovered at startup; on serverless (no lifespan) do it lazily."""
    tools = getattr(request.app.state, "tools", None)
    if not tools:
        from app.mcp_server.registry import discover_tools

        tools = await discover_tools()
        request.app.state.tools = tools
    return tools


async def _audit(request: Request, trace_id: str, user_id: str, sanitized_prompt: str,
                 resp: ChatResponse, blocked: bool) -> None:
    store = getattr(request.app.state, "audit_store", None)
    if store is None:
        return
    await store.record(AuditRecord(
        trace_id=trace_id,
        user_id=user_id,
        sanitized_prompt=sanitized_prompt,
        tools_invoked=resp.tools_used,
        sources=[s.model_dump() for s in resp.sources],
        alerts=[a.model_dump() for a in resp.alerts],
        latency_ms=resp.latency_ms,
        blocked=blocked,
    ))
