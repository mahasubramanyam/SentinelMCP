# SentinelMCP

Enterprise-grade, guardrailed AI assistant that connects to internal data
sources using Anthropic's **Model Context Protocol (MCP)**.

Every prompt passes an input firewall (PII redaction + prompt-injection
blocking), is answered with grounded tool calls — vector search (Qdrant),
read-only SQL analytics, and ticket creation — and every response is checked
for factual grounding and JSON-schema compliance before it reaches the user.
Full execution traces land in PostgreSQL via OpenTelemetry + Langfuse.

## Architecture

```
User ──► Frontend ──► FastAPI ──► Input Firewall (Presidio + Llama Guard)
                         │
                         ├──► MCP Server ──► Qdrant (vector search)
                         │                ├─► Read-only SQL analytics
                         │                └─► Ticket-creation API
                         ├──► LLM (Anthropic, OpenAI-compatible fallback)
                         ├──► Output Sanitizer (grounding + schema)
                         └──► Audit Store (PostgreSQL) + Langfuse / OTel
```

## Stack

Python 3.11+ · FastAPI · MCP Python SDK · Qdrant · PostgreSQL · Presidio ·
Llama Guard · OpenTelemetry · Langfuse · DeepEval · Docker · Vercel

## Quick start

```bash
cp .env.example .env        # fill in keys
docker compose up --build   # backend + qdrant + postgres (Step 6)
```

## Development log

Built incrementally, one logical commit at a time:

1. Project scaffold + FastAPI skeleton
2. MCP server + three tools + dynamic discovery
3. Input firewall + output sanitizer
4. Audit logging, observability, evaluation pipeline
5. Frontend UI
6. Docker + Vercel deployment config
