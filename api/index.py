"""Vercel serverless entrypoint (deployed at /api).

Reuses the exact FastAPI app from ``backend/`` — same routers, same MCP tool
registry — with the routes also mounted under ``/api`` so the static frontend
can call ``/api/chat`` and ``/api/health`` on the same origin.

Serverless runs the light dependency set (see root ``requirements.txt``):
Presidio, sentence-transformers and Qdrant fall back cleanly (regex PII
redaction, keyword retrieval) because those imports are lazy.
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "backend"))

from app.api import chat, health  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402

# Same handlers, prefixed for the /api function URL.
fastapi_app.include_router(health.router, prefix="/api")
fastapi_app.include_router(chat.router, prefix="/api")

app = fastapi_app
