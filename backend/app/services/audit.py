"""Audit store — PostgreSQL persistence lands in Step 4; this stub keeps the interface stable."""

from app.core.schemas import AuditRecord


class AuditStore:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._buffer: list[AuditRecord] = []

    async def record(self, entry: AuditRecord) -> None:
        self._buffer.append(entry)  # TODO(step-4): INSERT into audit_logs
