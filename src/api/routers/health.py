"""Endpoint de salud del sistema."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from src import __version__
from src.api.dependencies import get_app_settings, get_mongo_connection
from src.api.schemas import HealthResponse
from src.config import Settings
from src.database.connection import MongoConnection

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(
    settings: Annotated[Settings, Depends(get_app_settings)],
    mongo: Annotated[MongoConnection, Depends(get_mongo_connection)],
) -> HealthResponse:
    mongo_ok = mongo.ping()
    return HealthResponse(
        status="ok" if mongo_ok else "degraded",
        version=__version__,
        mongo=mongo_ok,
        serial_mock=settings.serial_mock,
    )
