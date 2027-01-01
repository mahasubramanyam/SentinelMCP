"""Central settings — every secret comes from the environment, never hardcoded."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    app_name: str = "SentinelMCP"
    environment: str = "development"
    debug: bool = False
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    # LLM
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-4-5"
    llm_fallback_base_url: str = ""  # OpenAI-compatible endpoint, optional
    llm_fallback_api_key: str = ""
    llm_fallback_model: str = ""

    # MCP server (in-process by default; set mcp_server_url to use remote stdio/HTTP)
    mcp_server_url: str = ""  # e.g. http://localhost:8001/mcp — empty = in-process discovery

    # Qdrant
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "sentinel_docs"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    # Databases
    database_url: str = "postgresql+asyncpg://sentinel:sentinel@localhost:5432/sentinel"
    analytics_database_url: str = "postgresql+asyncpg://sentinel_ro:sentinel_ro@localhost:5432/sentinel_analytics"
    audit_database_url: str = ""  # defaults to database_url when empty

    # Ticket API (stubbed internally when unset)
    ticket_api_url: str = ""
    ticket_api_key: str = ""

    # Guardrails
    presidio_enabled: bool = True
    llama_guard_enabled: bool = False  # needs a local/GPU endpoint; heuristic fallback runs otherwise
    llama_guard_url: str = "http://localhost:8000/v1/chat/completions"
    llama_guard_model: str = "meta-llama/Llama-Guard-3-8B"
    output_grounding_threshold: float = 0.35  # min token-overlap to call a sentence "grounded"

    # Observability
    otel_enabled: bool = True
    otel_service_name: str = "sentinel-mcp"
    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_audit_url(self) -> str:
        return self.audit_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
