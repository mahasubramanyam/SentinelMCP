"""Ticket-creation tool.

Calls the configured internal ticketing API when ``TICKET_API_URL`` is set.
Otherwise creates a clearly-labelled local stub ticket so the flow is demoable
end-to-end without silently pretending a real ticket exists.
"""

from __future__ import annotations

import logging
import uuid

import httpx

from app.core.config import get_settings
from app.mcp_server.server import register_tool

logger = logging.getLogger(__name__)
settings = get_settings()


@register_tool("create_ticket")
async def create_ticket(title: str, description: str, priority: str = "medium") -> dict:
    """Create a support/IT ticket. Use when the user asks for help or reports a problem."""
    priority = priority if priority in {"low", "medium", "high", "critical"} else "medium"
    payload = {"title": title[:200], "description": description[:4000], "priority": priority}

    if settings.ticket_api_url:
        try:
            headers = {"Authorization": f"Bearer {settings.ticket_api_key}"} if settings.ticket_api_key else {}
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(settings.ticket_api_url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return {"ok": True, "ticket_id": str(data.get("id", "")), "status": data.get("status", "open"), "stub": False}
        except Exception as exc:
            logger.warning("Ticket API failed: %s", exc)
            return {"ok": False, "error": "Ticket API unavailable.", "stub": False}

    # Local stub — honest labelling, never presented as a real ticket downstream.
    return {
        "ok": True,
        "ticket_id": f"LOCAL-{uuid.uuid4().hex[:8].upper()}",
        "status": "open (local stub — set TICKET_API_URL for real ticketing)",
        "stub": True,
        "title": payload["title"],
        "priority": priority,
    }
