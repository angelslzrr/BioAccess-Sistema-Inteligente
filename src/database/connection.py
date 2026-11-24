"""Conexion Singleton a MongoDB (pymongo)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from src.config import Settings, get_settings
from src.core.singleton import SingletonMeta

logger = logging.getLogger(__name__)

Document = dict[str, Any]
ClientFactory = Callable[..., "MongoClient[Document]"]


class MongoConnection(metaclass=SingletonMeta):
    """Punto unico de acceso a MongoDB (patron Singleton).

    ``MongoClient`` ya es thread-safe y gestiona un pool interno, por lo
    que debe existir uno solo por proceso. La conexion es *lazy*: no se
    abre ningun socket hasta el primer uso.

    Args:
        settings: configuracion (por defecto, la global).
        client_factory: permite inyectar ``mongomock.MongoClient`` en
            pruebas sin modificar esta clase (DIP).
    """

    def __init__(
        self,
        settings: Settings | None = None,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client_factory: ClientFactory = client_factory or MongoClient
        self._client: MongoClient[Document] | None = None
        self._lock = threading.Lock()

    @property
    def client(self) -> MongoClient[Document]:
        if self._client is None:
            with self._lock:
                if self._client is None:
                    self._client = self._client_factory(
                        self._settings.mongo_uri,
                        serverSelectionTimeoutMS=(
                            self._settings.mongo_timeout_ms
                        ),
                        tz_aware=True,
                    )
                    logger.info(
                        "Cliente MongoDB creado (db=%s).",
                        self._settings.mongo_db_name,
                    )
        return self._client

    @property
    def database(self) -> Database[Document]:
        return self.client[self._settings.mongo_db_name]

    def get_collection(self, name: str) -> Collection[Document]:
        return self.database[name]

    def ping(self) -> bool:
        """Healthcheck sin lanzar excepciones."""
        try:
            self.client.admin.command("ping")
            return True
        except PyMongoError as exc:
            logger.warning("MongoDB no disponible: %s", exc)
            return False

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None
