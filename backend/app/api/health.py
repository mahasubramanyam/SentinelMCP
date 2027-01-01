"""Liveness/readiness endpoint — reports which MCP tools + guardrails are live."""

import importlib.util

from fastapi import APIRouter, Request

from app.core.config import get_settings
from app.core.schemas import HealthResponse

router = APIRouter(tags=["health"])
settings = get_settings()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    tools = getattr(request.app.state, "tools", None)
    if not tools:  # serverless cold start may skip lifespan startup
        from app.mcp_server.registry import discover_tools

        tools = await discover_tools()
        request.app.state.tools = tools
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        tools=sorted(tools.keys()),
        guardrails={
            # Report what is actually available here, not just what is configured:
            # the Vercel serverless function runs without Presidio (regex fallback).
            "presidio": settings.presidio_enabled and importlib.util.find_spec("presidio_analyzer") is not None,
            "llama_guard": settings.llama_guard_enabled,
            "output_sanitizer": True,
        },
    )
