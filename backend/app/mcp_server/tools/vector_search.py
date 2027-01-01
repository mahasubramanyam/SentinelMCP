"""Vector document search tool (Qdrant).

Embeddings use sentence-transformers locally. If Qdrant is unreachable we
fall back to a tiny in-memory keyword index so dev/demo mode still answers —
never silently returns nothing.
"""

from __future__ import annotations

import logging

from app.core.config import get_settings
from app.mcp_server.server import register_tool

logger = logging.getLogger(__name__)
settings = get_settings()

# --- demo corpus (seeded into Qdrant on first use when reachable) ----------
_DEMO_DOCS: list[dict] = [
    {
        "id": "handbook-remote-policy",
        "title": "Remote Work Policy",
        "text": "Employees may work remotely up to three days per week with manager approval. Core collaboration hours are 10:00-14:00 UTC. VPN access is required outside the office network.",
    },
    {
        "id": "handbook-leave",
        "title": "Leave Policy",
        "text": "Full-time employees receive 25 days of annual leave plus public holidays. Parental leave is 16 weeks at full pay. Sick leave requires a certificate after three consecutive days.",
    },
    {
        "id": "it-vpn-guide",
        "title": "VPN Setup Guide",
        "text": "Install the company VPN client from the IT portal, authenticate with MFA, and connect to the EU gateway. Troubleshooting: clear the DNS cache if internal sites fail to resolve.",
    },
    {
        "id": "security-incident",
        "title": "Security Incident Response",
        "text": "On discovering a suspected breach, notify the security team within one hour via the incident channel. Preserve logs, revoke compromised credentials, and do not wipe affected machines before forensics review.",
    },
]

_embedder = None
_qdrant = None
_qdrant_ready = False


def _get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer

        _embedder = SentenceTransformer(settings.embedding_model)
    return _embedder


def _embed(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _get_embedder().encode(texts, normalize_embeddings=True)]


def _get_qdrant():
    global _qdrant, _qdrant_ready
    if _qdrant is None:
        from qdrant_client import QdrantClient

        _qdrant = QdrantClient(url=settings.qdrant_url)
    if not _qdrant_ready:
        from qdrant_client.models import Distance, PayloadSchemaType, PointStruct, VectorParams

        try:
            if not _qdrant.collection_exists(settings.qdrant_collection):
                _qdrant.create_collection(
                    collection_name=settings.qdrant_collection,
                    vectors_config=VectorParams(size=settings.embedding_dim, distance=Distance.COSINE),
                )
                _qdrant.create_payload_index(
                    collection_name=settings.qdrant_collection,
                    field_name="title",
                    field_schema=PayloadSchemaType.KEYWORD,
                )
                vectors = _embed([d["text"] for d in _DEMO_DOCS])
                _qdrant.upsert(
                    collection_name=settings.qdrant_collection,
                    points=[
                        PointStruct(id=i, vector=v, payload={"doc_id": d["id"], "title": d["title"], "text": d["text"]})
                        for i, (d, v) in enumerate(zip(_DEMO_DOCS, vectors))
                    ],
                )
            _qdrant_ready = True
        except Exception as exc:  # unreachable in local dev — keyword fallback below
            logger.warning("Qdrant unavailable (%s); using keyword fallback", exc)
    return _qdrant


def _keyword_search(query: str, limit: int) -> list[dict]:
    """Token-overlap ranking over the demo corpus — honest fallback, not a fake vector hit."""
    q_tokens = set(query.lower().split())
    scored = []
    for doc in _DEMO_DOCS:
        text_tokens = set(doc["text"].lower().split())
        overlap = len(q_tokens & text_tokens) / max(len(q_tokens), 1)
        scored.append((overlap, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"doc_id": d["id"], "title": d["title"], "text": d["text"], "score": round(s, 4), "engine": "keyword-fallback"}
        for s, d in scored[:limit]
        if s > 0
    ]


@register_tool("search_documents")
async def search_documents(query: str, limit: int = 5) -> dict:
    """Search internal documents with vector similarity. Use for policy/handbook/how-to questions."""
    limit = max(1, min(limit, 10))
    try:
        client = _get_qdrant()
        if _qdrant_ready:
            vector = _embed([query])[0]
            hits = client.query_points(
                collection_name=settings.qdrant_collection,
                query=vector,
                limit=limit,
                with_payload=True,
            ).points
            return {
                "results": [
                    {
                        "doc_id": h.payload.get("doc_id", ""),
                        "title": h.payload.get("title", ""),
                        "text": h.payload.get("text", ""),
                        "score": round(float(h.score), 4),
                        "engine": "qdrant",
                    }
                    for h in hits
                ]
            }
    except Exception as exc:
        logger.warning("Vector search failed, falling back: %s", exc)
    return {"results": _keyword_search(query, limit)}
