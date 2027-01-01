"""FastAPI entrypoint.

Wiring order matters:
  1. settings + observability (traces before anything else runs)
  2. MCP tool discovery (dynamic — tools are bound at startup, not hardcoded)
  3. routers

The heavy components (MCP tools, guardrails, audit store) are attached to
``app.state`` so routes stay thin and tests can swap them out.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, health
from app.core.config import get_settings
from app.observability.tracing import setup_tracing

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Dynamic MCP discovery: imports the tool registry and binds every tool
    # the MCP server exposes. Adding a tool = registering it in the server.
    from app.mcp_server.registry import discover_tools
    from app.services.audit import AuditStore

    app.state.tools = await discover_tools()
    app.state.audit_store = AuditStore(settings.effective_audit_url)
    yield
    # (connection pools are process-scoped; nothing to flush on shutdown yet)


app = FastAPI(
    title=settings.app_name,
    description="Enterprise guardrailed AI assistant over the Model Context Protocol.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

setup_tracing(app)

app.include_router(health.router)
app.include_router(chat.router)


@app.get("/")
async def root() -> dict:
    return {"service": settings.app_name, "docs": "/docs", "health": "/health"}
