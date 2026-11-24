"""Repositorio de auditoria: logs de asistencia y alertas."""

from __future__ import annotations

from pymongo import DESCENDING

from src.database.connection import Document
from src.database.repositories.base import BaseRepository


class AccessLogRepository(BaseRepository):
    """Gestiona la coleccion ``access_logs``."""

    collection_name = "access_logs"

    def ensure_indexes(self) -> None:
        self.collection.create_index([("timestamp", DESCENDING)])
        self.collection.create_index("event_id", unique=True)

    def list_recent(
        self,
        limit: int = 50,
        status: str | None = None,
    ) -> list[Document]:
        query: Document = {"status": status} if status else {}
        cursor = (
            self.collection.find(query)
            .sort("timestamp", DESCENDING)
            .limit(limit)
        )
        return [doc for doc in map(self.serialize, cursor) if doc]

    def list_alerts(self, limit: int = 50) -> list[Document]:
        cursor = (
            self.collection.find({"is_alert": True})
            .sort("timestamp", DESCENDING)
            .limit(limit)
        )
        return [doc for doc in map(self.serialize, cursor) if doc]
