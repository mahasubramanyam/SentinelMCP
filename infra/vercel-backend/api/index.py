"""Vercel serverless entrypoint for the FastAPI backend.

Vercel Python runtime serves ``app`` from this file. Heavy deps (Presidio,
sentence-transformers) may exceed serverless limits — for the full stack
prefer a container host (Railway/Render/Fly) and point Vercel rewrites at it.
This entry exists so ``vercel deploy`` works out of the box for light demos.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.main import app  # noqa: E402,F401
