"""Liveness/readiness endpoint — reports which MCP tools + guardrails are live."""

from fastapi import APIRouter, Request

from app.core.config import get_settings
from app.core.schemas import HealthResponse

router = APIRouter(tags=["health"])
settings = get_settings()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    tools = getattr(request.app.state, "tools", {})
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        tools=sorted(tools.keys()),
        guardrails={
            "presidio": settings.presidio_enabled,
            "llama_guard": settings.llama_guard_enabled,
            "output_sanitizer": True,
        },
    )
