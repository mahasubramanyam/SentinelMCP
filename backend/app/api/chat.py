"""Chat endpoint — full pipeline (firewall -> MCP tools -> sanitizer) lands in steps 2-3."""

from fastapi import APIRouter, Request

from app.core.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, payload: ChatRequest) -> ChatResponse:
    # Replaced by the orchestrator in Step 2/3; kept minimal so the skeleton runs.
    return ChatResponse(
        answer="SentinelMCP backend is running. The guardrailed chat pipeline is being wired up next.",
        tools_used=[],
    )
