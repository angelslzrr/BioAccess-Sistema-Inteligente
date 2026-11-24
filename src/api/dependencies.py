"""Proveedores de dependencias para FastAPI (``Depends``).

En pruebas se sustituyen con ``app.dependency_overrides``.
"""

from __future__ import annotations

from src.config import Settings, get_settings
from src.database.connection import MongoConnection
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.database.repositories.user_repository import UserRepository


def get_app_settings() -> Settings:
    return get_settings()


def get_mongo_connection() -> MongoConnection:
    return MongoConnection()


def get_user_repository() -> UserRepository:
    return UserRepository(get_mongo_connection())


def get_access_log_repository() -> AccessLogRepository:
    return AccessLogRepository(get_mongo_connection())
