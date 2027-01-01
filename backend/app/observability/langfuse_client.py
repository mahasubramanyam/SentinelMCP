"""Langfuse tracing — mirrors each chat trace (sanitized prompts only)."""

from __future__ import annotations

import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_client = None


def get_langfuse():
    global _client
    if _client is not None:
        return _client
    if not settings.langfuse_enabled or not settings.langfuse_public_key:
        return None
    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except Exception as exc:
        logger.warning("Langfuse init failed: %s", exc)
    return _client


def trace_chat(trace_id: str, user_id: str, sanitized_prompt: str, answer: str,
               tools_used: list[str], alerts: list, latency_ms: float | None) -> None:
    """Best-effort: observability must never break the request path."""
    client = get_langfuse()
    if client is None:
        return
    try:
        client.trace(
            id=trace_id,
            name="sentinel-chat",
            user_id=user_id,
            input={"prompt": sanitized_prompt},
            output={"answer": answer, "tools": tools_used, "alerts": [a.model_dump() if hasattr(a, "model_dump") else a for a in alerts]},
            metadata={"latency_ms": latency_ms},
        )
        client.flush()
    except Exception as exc:
        logger.warning("Langfuse trace failed: %s", exc)
