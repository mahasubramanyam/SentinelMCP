"""Output sanitizer: factual grounding + strict JSON-schema compliance.

Grounding check is a transparent token-overlap heuristic (not an opaque
score): each sentence must share enough content words with the retrieved
context, otherwise it's flagged and, if the whole answer is ungrounded,
replaced with a safe "I don't have evidence for that" response.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.schemas import SecurityAlert

settings = get_settings()
_STOPWORDS = set(
    "the a an and or of to in is are was were be been being for on with as by at from that this it its "
    "you your we our they their he she his her has have had will would can could should may might must do does did".split()
)


def _content_tokens(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9\-]+", text.lower())
    return {t for t in tokens if t not in _STOPWORDS and len(t) > 2}


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p.strip()]


class OutputSanitizer:
    def check(self, answer: str, context: str) -> tuple[bool, list[SecurityAlert]]:
        """Return (grounded, alerts). Ungrounded answers are replaced, not shipped."""
        alerts: list[SecurityAlert] = []
        if not context.strip():
            alerts.append(SecurityAlert(
                kind="ungrounded_claim",
                detail="Answer produced with no retrieved context available.",
                severity="warning",
            ))
            return False, alerts

        ctx_tokens = _content_tokens(context)
        sentences = _sentences(answer)
        if not sentences:
            return True, alerts

        ungrounded: list[str] = []
        for sentence in sentences:
            tokens = _content_tokens(sentence)
            if not tokens:
                continue
            overlap = len(tokens & ctx_tokens) / len(tokens)
            if overlap < settings.output_grounding_threshold:
                ungrounded.append(sentence)

        if ungrounded:
            alerts.append(SecurityAlert(
                kind="ungrounded_claim",
                detail=f"{len(ungrounded)} sentence(s) not grounded in retrieved context and were withheld.",
                severity="warning",
            ))

        grounded_ratio = 1.0 - (len(ungrounded) / max(len(sentences), 1))
        return grounded_ratio >= 0.5, alerts

    @staticmethod
    def enforce_schema(raw: str, schema: type[BaseModel]) -> BaseModel:
        """Parse JSON and validate against a Pydantic schema. Raises on violation."""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Output is not valid JSON: {exc}") from exc
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            raise ValueError(f"Output violates schema {schema.__name__}: {exc}") from exc
