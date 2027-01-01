"""LLM client — Anthropic primary, OpenAI-compatible fallback.

Kept behind a tiny interface so the orchestrator doesn't care which provider
answered, and so tests can inject a fake.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class LLMResult:
    def __init__(self, text: str, input_tokens: int = 0, output_tokens: int = 0, model: str = "") -> None:
        self.text = text
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.model = model


async def complete(system: str, user: str, max_tokens: int = 1024) -> LLMResult:
    """Single-turn completion. Raises RuntimeError if no provider is configured."""
    if settings.anthropic_api_key:
        return await _anthropic(system, user, max_tokens)
    if settings.llm_fallback_base_url and settings.llm_fallback_api_key:
        return await _openai_compat(system, user, max_tokens)
    raise RuntimeError(
        "No LLM provider configured. Set ANTHROPIC_API_KEY or LLM_FALLBACK_BASE_URL + LLM_FALLBACK_API_KEY."
    )


async def _anthropic(system: str, user: str, max_tokens: int) -> LLMResult:
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    resp = await client.messages.create(
        model=settings.llm_model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    text = "".join(block.text for block in resp.content if getattr(block, "type", "") == "text")
    return LLMResult(
        text=text,
        input_tokens=resp.usage.input_tokens if resp.usage else 0,
        output_tokens=resp.usage.output_tokens if resp.usage else 0,
        model=settings.llm_model,
    )


async def _openai_compat(system: str, user: str, max_tokens: int) -> LLMResult:
    url = settings.llm_fallback_base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": settings.llm_fallback_model,
        "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    headers = {"Authorization": f"Bearer {settings.llm_fallback_api_key}"}
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    return LLMResult(
        text=(choice.get("message") or {}).get("content", ""),
        input_tokens=usage.get("prompt_tokens", 0),
        output_tokens=usage.get("completion_tokens", 0),
        model=settings.llm_fallback_model,
    )
