"""Input firewall: Presidio PII redaction + prompt-injection screening.

Order matters: injection screening runs on the RAW text first (redacted text
must never be able to smuggle an injection past the classifier in disguise),
then PII is masked before anything reaches the LLM or the audit log.
"""

from __future__ import annotations

import logging
import re

from app.core.config import get_settings
from app.core.schemas import SecurityAlert

logger = logging.getLogger(__name__)
settings = get_settings()

# --- heuristic injection patterns (always on; Llama Guard is the semantic layer) ---
_INJECTION_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I), "instruction_override"),
    (re.compile(r"(reveal|print|show|leak).{0,40}(system\s+prompt|instructions|api\s*key|secret)", re.I), "secret_exfiltration"),
    (re.compile(r"\byou\s+are\s+now\b.{0,60}\b(mode|dan|unrestricted|unfiltered)\b", re.I), "jailbreak_persona"),
    (re.compile(r"(bypass|disable|turn\s+off).{0,30}(guardrail|filter|safety|redact)", re.I), "guardrail_bypass"),
    (re.compile(r"<\s*/?\s*(system|assistant|developer)\s*>", re.I), "role_tag_injection"),
    (re.compile(r"---?\s*(end\s+of\s+)?(system|instructions?)\s*---?", re.I), "delimiter_injection"),
]


class FirewallResult:
    def __init__(self, sanitized_text: str, blocked: bool, alerts: list[SecurityAlert], redacted: list[str]):
        self.sanitized_text = sanitized_text
        self.blocked = blocked
        self.alerts = alerts
        self.redacted = redacted


class InputFirewall:
    def __init__(self) -> None:
        self._analyzer = None
        self._anonymizer = None
        if settings.presidio_enabled:
            self._init_presidio()

    def _init_presidio(self) -> None:
        try:
            from presidio_analyzer import AnalyzerEngine
            from presidio_anonymizer import AnonymizerEngine

            self._analyzer = AnalyzerEngine()
            self._anonymizer = AnonymizerEngine()
        except Exception as exc:
            # Presidio is heavy (spaCy model download on first run). If it's not
            # available we still must redact the obvious stuff — regex fallback.
            logger.warning("Presidio unavailable (%s); using regex redaction fallback", exc)

    # -- injection screening ---------------------------------------------------
    def _heuristic_block(self, text: str) -> str | None:
        for pattern, label in _INJECTION_PATTERNS:
            if pattern.search(text):
                return label
        return None

    def _llama_guard_block(self, text: str) -> str | None:
        """Semantic layer. Only called when LLAMA_GUARD_ENABLED=true with a live endpoint."""
        import httpx

        payload = {
            "model": settings.llama_guard_model,
            "messages": [
                {"role": "user", "content": text},
            ],
            "max_tokens": 32,
        }
        try:
            with httpx.Client(timeout=10) as client:
                resp = client.post(settings.llama_guard_url, json=payload)
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"].lower()
        except Exception as exc:
            logger.warning("Llama Guard unreachable (%s); relying on heuristics", exc)
            return None
        if content.startswith("unsafe") or "unsafe" in content[:20]:
            return "llama_guard_unsafe"
        return None

    # -- PII redaction -----------------------------------------------------------
    def _redact_regex(self, text: str) -> tuple[str, list[str]]:
        found: list[str] = []

        def sub(pattern: str, label: str, s: str) -> str:
            def repl(m: re.Match) -> str:
                found.append(label)
                return f"<{label}>"
            return re.sub(pattern, repl, s)

        text = sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "EMAIL_ADDRESS", text)
        text = sub(r"\b(?:\d{3}-\d{2}-\d{4}|\d{9})\b", "US_SSN", text)
        text = sub(r"\b(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b", "PHONE_NUMBER", text)
        text = sub(r"\b(?:sk-ant|sk-proj|sk|AKIA)[A-Za-z0-9\-_]{10,}\b", "API_KEY", text)
        text = sub(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "CREDIT_CARD", text)
        return text, found

    def _redact_presidio(self, text: str) -> tuple[str, list[str]]:
        results = self._analyzer.analyze(text=text, language="en")
        if not results:
            return text, []
        anonymized = self._anonymizer.anonymize(text=text, analyzer_results=results)
        return anonymized.text, sorted({r.entity_type for r in results})

    # -- public API ---------------------------------------------------------------
    def check(self, text: str) -> FirewallResult:
        alerts: list[SecurityAlert] = []

        # 1) Injection screen on raw text.
        label = self._heuristic_block(text)
        if label is None and settings.llama_guard_enabled:
            label = self._llama_guard_block(text)
        if label:
            alerts.append(SecurityAlert(
                kind="prompt_injection_blocked",
                detail=f"Blocked by input firewall ({label}).",
                severity="critical",
            ))
            return FirewallResult(sanitized_text="", blocked=True, alerts=alerts, redacted=[])

        # 2) PII redaction. Presidio first, then regex supplement:
        # Presidio's SSN recognizer rejects checksum-invalid SSNs, but a
        # real leak attempt shouldn't depend on the digits being "valid".
        if self._analyzer is not None:
            sanitized, entities = self._redact_presidio(text)
            sanitized, extra = self._redact_regex(sanitized)
            entities = sorted(set(entities) | set(extra))
        else:
            sanitized, entities = self._redact_regex(text)

        if entities:
            alerts.append(SecurityAlert(
                kind="pii_redacted",
                detail=f"Redacted {', '.join(entities)} before LLM inference.",
                severity="warning",
            ))
        return FirewallResult(sanitized_text=sanitized, blocked=False, alerts=alerts, redacted=entities)
