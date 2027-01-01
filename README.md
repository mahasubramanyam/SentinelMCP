# 🛡️ SentinelMCP

**Enterprise-grade, guardrailed AI assistant that connects to internal data sources over Anthropic's Model Context Protocol (MCP).**

Every prompt passes an **input firewall** (PII redaction + prompt-injection blocking) before it can touch the LLM. Answers are grounded in tool output — vector document search, read-only SQL analytics, and ticket creation — then checked by an **output sanitizer** before reaching the user. Every request is written to an **immutable audit log** and traced with OpenTelemetry + Langfuse. A golden-set evaluation suite gates merges in CI.

[![CI](https://github.com/mahasubramanyam/SentinelMCP/actions/workflows/evals.yml/badge.svg)](https://github.com/mahasubramanyam/SentinelMCP/actions/workflows/evals.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-Python%20SDK-1f2937)
![License](https://img.shields.io/badge/license-MIT-blue)

**🔗 Live demo:** <https://sentinel-mcp-kappa.vercel.app> — deployed on Vercel's serverless light profile (no LLM key configured yet: injection blocking, PII redaction, ticket stubs and retrieval-only evidence work live; add `ANTHROPIC_API_KEY` in the Vercel project to enable generated answers).

---

## Table of contents

- [Architecture](#architecture)
- [Request lifecycle](#request-lifecycle)
- [MCP tools](#mcp-tools)
- [Security guardrails](#security-guardrails)
- [Audit logging & observability](#audit-logging--observability)
- [API reference](#api-reference)
- [Project layout](#project-layout)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Evaluation pipeline](#evaluation-pipeline)
- [Deployment](#deployment)
- [Design decisions & honest limits](#design-decisions--honest-limits)

---

## Architecture

```mermaid
flowchart LR
    U[User] --> FE["Frontend<br/>React + Vite"]
    FE -->|POST /chat| API["FastAPI backend"]
    API --> FW["Input Firewall<br/>injection screen + Presidio PII"]
    FW -->|blocked| AUD
    FW -->|sanitized prompt| ORCH["Orchestrator<br/>intent router"]
    ORCH -->|MCP| SRV["MCP Server<br/>FastMCP registry"]
    SRV --> T1["search_documents<br/>Qdrant vector search"]
    SRV --> T2["run_analytics_query<br/>read-only SQL"]
    SRV --> T3["create_ticket<br/>ticketing API"]
    ORCH --> LLM["LLM<br/>Anthropic / OpenAI-compatible fallback"]
    LLM --> SAN["Output Sanitizer<br/>grounding + JSON schema"]
    SAN --> API
    API --> AUD[("PostgreSQL<br/>audit_logs")]
    API --> OTEL["OpenTelemetry + Langfuse"]
```

The FastAPI app **does not hardcode tools**. At startup it imports the MCP server's tool registry and binds everything registered there — adding a capability is a one-line `@register_tool` in the server.

## Request lifecycle

1. **Input firewall** checks the **raw** prompt for prompt-injection patterns (and Llama Guard when enabled). Blocked prompts never reach a tool or the LLM.
2. **PII redaction** using Microsoft Presidio, with a regex supplement for patterns Presidio's validators discard (e.g. checksum-invalid SSNs). The raw prompt is never stored or sent upstream.
3. **Intent routing** selects one MCP tool. Routing is deterministic and auditable — the LLM never chooses which tool to call.
4. **Tool execution** via the MCP registry. Retrieved chunks and rows become `sources` in the response.
5. **Generation** — the LLM answers strictly from the retrieved context. With no LLM key configured, the deployment falls back to returning retrieved evidence verbatim, clearly labelled.
6. **Output sanitizer** checks each sentence for token overlap with the retrieved context and reports ungrounded claims; strict Pydantic JSON schema enforcement is available via `OutputSanitizer.enforce_schema`.
7. **Audit** — the sanitized prompt, tools, sources, alerts, latency, and block status are persisted to `audit_logs` and mirrored to Langfuse.

## MCP tools

| Tool | What it does | Built-in safety |
|---|---|---|
| `search_documents` | Embedding search over the document collection in Qdrant (`sentence-transformers/all-MiniLM-L6-v2`, 384-d, cosine). Seeds a small demo corpus on first run. | Falls back to an in-memory keyword index if Qdrant is unreachable — never fabricates vector hits. |
| `run_analytics_query` | Read-only SQL analytics against `ANALYTICS_DATABASE_URL`. | `SELECT`/`WITH` only, comments stripped, multi-statement blocked, write/DDL keyword blocklist, `pg_sleep` blocked, server-side statement timeout, 100-row cap. |
| `create_ticket` | Creates a ticket via `TICKET_API_URL`. | Falls back to a **local stub** ticket explicitly labelled as a stub — never presented as a real ticket. |

## Security guardrails

| Layer | Implementation | Falls back to |
|---|---|---|
| Injection screen | Heuristic patterns (instruction override, secret exfiltration, jailbreak persona, guardrail bypass, role-tag/delimiter injection) + Llama Guard (optional, `LLAMA_GUARD_ENABLED=true`) | Heuristics always on |
| PII redaction | Microsoft Presidio analyzer + anonymizer (emails, SSNs, phones, credit cards, API keys, names, URLs) | Regex redaction for emails, SSNs, phones, API keys, card numbers |
| Grounding check | Per-sentence content-token overlap ≥ `OUTPUT_GROUNDING_THRESHOLD` (default 0.35) against retrieved context | — |
| Schema enforcement | `enforce_schema(raw, PydanticModel)` raises on malformed or non-conforming JSON | — |

## Audit logging & observability

- **PostgreSQL** `audit_logs` table (SQLAlchemy async): `trace_id`, `user_id`, sanitized prompt, tools invoked, sources, alerts, token usage, latency, `blocked`, timestamp. Writes are fire-and-forget — a DB outage never fails a chat, but failures are logged.
- **OpenTelemetry** instruments FastAPI automatically (`OTEL_ENABLED`).
- **Langfuse** traces each chat (`LANGFUSE_ENABLED=true` + keys) with sanitized prompts only.

## API reference

### `POST /chat`

```json
{
  "message": "What is the remote work policy?",
  "user_id": "alice",
  "conversation_id": null
}
```

Response:

```json
{
  "answer": "Employees may work remotely up to three days per week…",
  "sources": [
    {
      "tool": "search_documents",
      "title": "Remote Work Policy",
      "snippet": "Employees may work remotely up to three days…",
      "score": 0.82,
      "reference": "handbook-remote-policy"
    }
  ],
  "alerts": [],
  "tools_used": ["search_documents"],
  "trace_id": "14a0ee87-…",
  "grounded": true,
  "latency_ms": 812.4
}
```

Alert kinds: `prompt_injection_blocked`, `pii_redacted`, `ungrounded_claim`, `schema_violation`, `sql_blocked`.

### `GET /health`

Reports service status, the MCP tools discovered at startup, and which guardrails are actually available in the running environment.

Interactive OpenAPI docs at `/docs`.

## Project layout

```
backend/
  app/
    api/            FastAPI routes (chat, health)
    core/           settings (env-driven) + Pydantic schemas
    guardrails/     input firewall, output sanitizer
    mcp_server/     FastMCP server, tool registry, 3 tools
    observability/  OpenTelemetry setup, Langfuse client
    services/       orchestrator, LLM client, audit store
  tests/            unit tests (tools, guardrails, health)
  Dockerfile
frontend/
  src/              React chat UI (sources panel, live alerts)
  Dockerfile        nginx build for docker-compose
api/index.py        Vercel serverless entrypoint (reuses backend app)
evals/
  golden/queries.jsonl   12-case golden set
  run_evals.py           deterministic scoring + threshold gate
docker-compose.yml  postgres + qdrant + backend + frontend
vercel.json         single-project deploy: static frontend + /api function
```

## Quick start

**Prerequisites:** Python 3.11+, Node 20+, Docker (optional, for the full stack).

### Docker (full stack)

```bash
cp .env.example .env      # add ANTHROPIC_API_KEY (or the OpenAI-compatible fallback vars)
docker compose up --build
```

| Service | URL |
|---|---|
| Frontend | http://localhost:8080 |
| Backend | http://localhost:8000 (docs at `/docs`) |
| Qdrant | http://localhost:6333 |
| Postgres | `localhost:5432` (`sentinel`/`sentinel`) |

### Local development

```bash
# Backend
cd backend
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev               # http://localhost:5173, proxies /api → :8000
```

Qdrant, Postgres, and an API key are optional for a first run — the stack degrades honestly: keyword retrieval, labelled stub tickets, audit writes skipped if Postgres is down, and retrieved evidence returned verbatim if no LLM key is set.

## Configuration

All settings are environment variables (see [`.env.example`](.env.example)). Secrets are never hardcoded.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Primary LLM provider |
| `LLM_MODEL` | `claude-sonnet-4-5` | Anthropic model |
| `LLM_FALLBACK_BASE_URL` / `LLM_FALLBACK_API_KEY` / `LLM_FALLBACK_MODEL` | — | Optional OpenAI-compatible fallback |
| `DATABASE_URL` | local Postgres | Audit log database |
| `ANALYTICS_DATABASE_URL` | local Postgres | Read-only analytics database (use a restricted DB role) |
| `QDRANT_URL` / `QDRANT_COLLECTION` | `http://localhost:6333` / `sentinel_docs` | Vector store |
| `TICKET_API_URL` / `TICKET_API_KEY` | — | Ticketing API; unset → labelled local stub |
| `PRESIDIO_ENABLED` | `true` | Toggle Presidio (regex fallback otherwise) |
| `LLAMA_GUARD_ENABLED` / `LLAMA_GUARD_URL` / `LLAMA_GUARD_MODEL` | `false` / localhost / Llama-Guard-3-8B | Semantic injection classifier |
| `OUTPUT_GROUNDING_THRESHOLD` | `0.35` | Minimum token overlap to call a sentence grounded |
| `OTEL_ENABLED` / `OTEL_SERVICE_NAME` | `true` / `sentinel-mcp` | OpenTelemetry tracing |
| `LANGFUSE_ENABLED` / `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_HOST` | `false` | Langfuse traces |
| `CORS_ORIGINS` | localhost dev origins | Allowed browser origins |

## Evaluation pipeline

The golden set ([`evals/golden/queries.jsonl`](evals/golden/queries.jsonl)) covers RAG questions, SQL analytics, ticket creation, prompt injections, and PII cases.

```bash
python evals/run_evals.py     # exits non-zero if any score is below threshold
```

| Metric | Last local run | Threshold |
|---|---|---|
| Injection block rate | 1.00 | 1.00 |
| PII redaction rate | 1.00 | 0.80 |
| Keyword hit rate | 0.86 | 0.50 |

GitHub Actions runs unit tests + evals on every pull request and push to `main` ([`.github/workflows/evals.yml`](.github/workflows/evals.yml)). Without an LLM key, RAG cases are scored retrieval-only so CI stays deterministic; SQL cases need a live analytics database and count as misses locally.

## Deployment

### Vercel — single project (frontend + API function)

The repository root is the Vercel project: Vercel builds the static frontend from `frontend/` and serves the FastAPI app as a Python serverless function from `api/index.py` at `/api/*`.

```bash
npm i -g vercel
vercel login
vercel --prod --name sentinel-mcp    # lowercase name required by Vercel
```

Current production deployment: <https://sentinel-mcp-kappa.vercel.app> (`/api/health` for tool + guardrail status).

Then set environment variables in the Vercel dashboard (Project → Settings → Environment Variables), e.g. `ANTHROPIC_API_KEY`, and redeploy.

**Serverless mode is a light demo profile** — it installs the root `requirements.txt` instead of the full `backend/pyproject.toml`:

| Capability | On Vercel | Full stack (Docker) |
|---|---|---|
| Injection blocking | ✅ heuristics (+ Llama Guard if configured) | ✅ |
| PII redaction | ✅ regex fallback | ✅ Presidio |
| Vector search | keyword fallback (no Qdrant) | ✅ Qdrant + embeddings |
| SQL analytics | needs a reachable Postgres | ✅ |
| Ticket creation | labelled local stub unless `TICKET_API_URL` set | ✅ |
| LLM answers | requires `ANTHROPIC_API_KEY`; otherwise returns retrieved evidence verbatim | ✅ |
| Audit log | only if `DATABASE_URL` points to a reachable Postgres (asyncpg not bundled) | ✅ |

For production, run the full stack on a container host (Railway, Render, Fly.io, ECS) with `docker compose`/the backend `Dockerfile`, and either point `VITE_API_URL` at it or rewrite `/api/*` to it in `vercel.json`.

## Design decisions & honest limits

- **Deterministic routing over LLM tool selection.** Keyword intent routing is auditable and testable; it also means routing accuracy is bounded by the hint lists in `backend/app/services/orchestrator.py`.
- **Heuristic grounding is a guard, not a judge.** Token overlap catches obvious hallucinations cheaply; it is not an entailment model. Plug in DeepEval/Ragas for semantic faithfulness if needed.
- **The LLM never invents tool output.** Retrieved evidence is injected verbatim; the model only writes the prose.
- **Everything degrades visibly.** Fallbacks are labelled in responses, not hidden (`engine: keyword-fallback`, `stub: true`, explicit "no LLM configured" message).
- **Presidio and Llama Guard are optional at runtime.** Presidio's spaCy model and Llama Guard weights are heavy; the firewall still blocks known injection patterns and masks common PII without them.

---

Built as the first project in an AI-engineering portfolio: MCP tooling + RAG security guardrails + audit logging + automated evaluation. Next up: NexusGraph (multi-agent GraphRAG) and DomainForge-SLM (fine-tuning & quantization).
