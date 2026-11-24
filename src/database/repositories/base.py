"""Repositorio base: encapsula el acceso a una coleccion."""

from __future__ import annotations

from abc import ABC
from typing import Any, ClassVar

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.collection import Collection

from src.database.connection import Document, MongoConnection


class BaseRepository(ABC):
    """Operaciones CRUD genericas.

    Las subclases solo definen ``collection_name`` y sus consultas de
    dominio (SRP). Dependen de :class:`MongoConnection` inyectada (DIP).
    """

    collection_name: ClassVar[str]

    def __init__(self, connection: MongoConnection | None = None) -> None:
        self._connection = connection or MongoConnection()

    @property
    def collection(self) -> Collection[Document]:
        return self._connection.get_collection(self.collection_name)

    def ensure_indexes(self) -> None:
        """Hook para crear indices. Por defecto no hace nada."""

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def to_object_id(document_id: str) -> ObjectId | None:
        try:
            return ObjectId(document_id)
        except (InvalidId, TypeError):
            return None

    @staticmethod
    def serialize(document: Document | None) -> Document | None:
        """Convierte ``_id`` (ObjectId) en ``id`` (str) para la API."""
        if document is None:
            return None
        data: dict[str, Any] = dict(document)
        data["id"] = str(data.pop("_id"))
        return data

    # ------------------------------------------------------------------
    # CRUD generico
    # ------------------------------------------------------------------
    def insert(self, document: Document) -> str:
        result = self.collection.insert_one(dict(document))
        return str(result.inserted_id)

    def find_by_id(self, document_id: str) -> Document | None:
        object_id = self.to_object_id(document_id)
        if object_id is None:
            return None
        return self.serialize(self.collection.find_one({"_id": object_id}))

    def delete_by_id(self, document_id: str) -> bool:
        object_id = self.to_object_id(document_id)
        if object_id is None:
            return False
        return self.collection.delete_one({"_id": object_id}).deleted_count > 0

    def count(self, query: Document | None = None) -> int:
        return self.collection.count_documents(query or {})
