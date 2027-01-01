"""Shared API / domain schemas (Pydantic v2)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Source(BaseModel):
    """A retrieved evidence chunk shown to the user as a citation."""

    tool: str
    title: str = ""
    snippet: str = ""
    score: float | None = None
    reference: str = ""  # doc id / table / ticket id depending on tool


class SecurityAlert(BaseModel):
    kind: Literal["pii_redacted", "prompt_injection_blocked", "ungrounded_claim", "schema_violation", "sql_blocked"]
    detail: str
    severity: Literal["info", "warning", "critical"] = "warning"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    user_id: str = "anonymous"
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    alerts: list[SecurityAlert] = []
    tools_used: list[str] = []
    trace_id: str | None = None
    grounded: bool = True
    latency_ms: float | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str
    tools: list[str] = []
    guardrails: dict[str, bool] = {}
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AuditRecord(BaseModel):
    """One immutable row per request persisted to PostgreSQL."""

    trace_id: str
    user_id: str
    sanitized_prompt: str
    tools_invoked: list[str] = []
    sources: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    token_usage: dict[str, int] = {}
    latency_ms: float | None = None
    blocked: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
