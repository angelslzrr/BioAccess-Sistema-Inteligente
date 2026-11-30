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

    def stats(self) -> Document:
        """Metricas rapidas: totales por estado y latencia promedio."""
        by_status: dict[str, int] = {}
        for row in self.collection.aggregate(
            [{"$group": {"_id": "$status", "n": {"$sum": 1}}}]
        ):
            by_status[str(row["_id"])] = int(row["n"])
        latency = list(
            self.collection.aggregate(
                [
                    {"$match": {"latency_ms": {"$ne": None}}},
                    {
                        "$group": {
                            "_id": None,
                            "avg": {"$avg": "$latency_ms"},
                        }
                    },
                ]
            )
        )
        return {
            "total": sum(by_status.values()),
            "granted": by_status.get("granted", 0),
            "denied": by_status.get("denied", 0),
            "spoof": by_status.get("spoof", 0),
            "alerts": self.count({"is_alert": True}),
            "avg_latency_ms": (
                round(float(latency[0]["avg"]), 1) if latency else None
            ),
        }

    def delete_all(self) -> int:
        """Vacia el historial. Devuelve cuantos registros borro."""
        return self.collection.delete_many({}).deleted_count

    def delete_by_event_id(self, event_id: str) -> bool:
        result = self.collection.delete_one({"event_id": event_id})
        return result.deleted_count > 0

    def list_alerts(self, limit: int = 50) -> list[Document]:
        cursor = (
            self.collection.find({"is_alert": True})
            .sort("timestamp", DESCENDING)
            .limit(limit)
        )
        return [doc for doc in map(self.serialize, cursor) if doc]
