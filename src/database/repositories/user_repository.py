"""Repositorio de usuarios enrolados y sus embeddings faciales."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from pymongo import ASCENDING

from src.database.connection import Document
from src.database.repositories.base import BaseRepository


class UserRepository(BaseRepository):
    """Gestiona la coleccion ``users``.

    Por privacidad se guardan **vectores** (embeddings) y no fotos.
    """

    collection_name = "users"

    def ensure_indexes(self) -> None:
        self.collection.create_index(
            [("student_code", ASCENDING)], unique=True
        )

    def create(
        self,
        student_code: str,
        full_name: str,
        email: str | None = None,
        embeddings: Sequence[Sequence[float]] | None = None,
    ) -> str:
        document: Document = {
            "student_code": student_code,
            "full_name": full_name,
            "email": email,
            "embeddings": [list(map(float, e)) for e in embeddings or []],
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
        }
        return self.insert(document)

    def find_by_student_code(self, student_code: str) -> Document | None:
        return self.serialize(
            self.collection.find_one({"student_code": student_code})
        )

    def list_users(self, skip: int = 0, limit: int = 50) -> list[Document]:
        """Lista usuarios sin vectores, con ``embeddings_count``."""
        cursor = self.collection.aggregate(
            [
                {"$sort": {"full_name": ASCENDING}},
                {"$skip": skip},
                {"$limit": limit},
                {
                    "$addFields": {
                        "embeddings_count": {
                            "$size": {"$ifNull": ["$embeddings", []]}
                        }
                    }
                },
                {"$project": {"embeddings": 0}},
            ]
        )
        return [doc for doc in map(self.serialize, cursor) if doc]

    def add_embedding(self, user_id: str, embedding: Sequence[float]) -> bool:
        object_id = self.to_object_id(user_id)
        if object_id is None:
            return False
        result = self.collection.update_one(
            {"_id": object_id},
            {"$push": {"embeddings": list(map(float, embedding))}},
        )
        return result.modified_count > 0

    def get_gallery(self) -> list[Document]:
        """Usuarios activos con embeddings (para el matcher de vision)."""
        cursor = self.collection.find(
            {"is_active": True, "embeddings.0": {"$exists": True}},
            {"full_name": 1, "embeddings": 1},
        )
        return [doc for doc in map(self.serialize, cursor) if doc]
