"""Immutable audit log -> PostgreSQL.

One row per request: trace id, user, SANITIZED prompt (raw PII never stored),
tools invoked, sources, guardrail alerts, token usage, latency. Writes are
fire-and-forget from the request path — a DB hiccup must never fail a chat,
but failures are logged loudly.
"""

from __future__ import annotations

import logging

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.schemas import AuditRecord

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class AuditLogRow(Base):
    __tablename__ = "audit_logs"

    id = Column(String, primary_key=True)
    trace_id = Column(String, index=True, nullable=False)
    user_id = Column(String, index=True, nullable=False)
    sanitized_prompt = Column(Text, nullable=False)
    tools_invoked = Column(JSON().with_variant(JSONB, "postgresql"), default=list)
    sources = Column(JSON().with_variant(JSONB, "postgresql"), default=list)
    alerts = Column(JSON().with_variant(JSONB, "postgresql"), default=list)
    token_usage = Column(JSON().with_variant(JSONB, "postgresql"), default=dict)
    latency_ms = Column(Float)
    blocked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), index=True)


class AuditStore:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._session_factory: async_sessionmaker[AsyncSession] | None = None
        self._buffer: list[AuditRecord] = []  # retained for tests / outage replay

    def _factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            engine = create_async_engine(self.database_url, pool_pre_ping=True)
            self._session_factory = async_sessionmaker(engine, expire_on_commit=False)
        return self._session_factory

    async def init_schema(self) -> None:
        engine = self._factory().bind
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def record(self, entry: AuditRecord) -> None:
        self._buffer.append(entry)
        try:
            async with self._factory()() as session:
                session.add(
                    AuditLogRow(
                        id=f"audit-{entry.trace_id}",
                        trace_id=entry.trace_id,
                        user_id=entry.user_id,
                        sanitized_prompt=entry.sanitized_prompt,
                        tools_invoked=entry.tools_invoked,
                        sources=entry.sources,
                        alerts=entry.alerts,
                        token_usage=entry.token_usage,
                        latency_ms=entry.latency_ms,
                        blocked=entry.blocked,
                        created_at=entry.created_at,
                    )
                )
                await session.commit()
        except Exception as exc:
            # Never fail the request because of logging — but never hide it either.
            logger.warning("Audit write failed for trace %s: %s", entry.trace_id, exc)
