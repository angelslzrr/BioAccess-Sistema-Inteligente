"""Proveedores de dependencias para FastAPI (``Depends``).

En pruebas se sustituyen con ``app.dependency_overrides``.
"""

from __future__ import annotations

import threading

from src.api.enrollment import EnrollmentService
from src.api.scanner_service import ScannerService, get_scanner_service
from src.config import Settings, get_settings
from src.database.connection import MongoConnection
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.database.repositories.user_repository import UserRepository

_enrollment_lock = threading.Lock()
_enrollment_service: EnrollmentService | None = None


def get_app_settings() -> Settings:
    return get_settings()


def get_mongo_connection() -> MongoConnection:
    return MongoConnection()


def get_user_repository() -> UserRepository:
    return UserRepository(get_mongo_connection())


def get_access_log_repository() -> AccessLogRepository:
    return AccessLogRepository(get_mongo_connection())


def get_scanner() -> ScannerService:
    return get_scanner_service(get_settings())


def get_enrollment_service() -> EnrollmentService:
    """Crea (una sola vez) el servicio con los modelos de vision."""
    global _enrollment_service
    with _enrollment_lock:
        if _enrollment_service is None:
            _enrollment_service = EnrollmentService.from_settings(
                get_settings()
            )
        return _enrollment_service


def close_enrollment_service() -> None:
    global _enrollment_service
    with _enrollment_lock:
        if _enrollment_service is not None:
            _enrollment_service.close()
            _enrollment_service = None
