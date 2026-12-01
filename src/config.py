"""Configuracion centralizada cargada desde variables de entorno (.env).

Todos los modulos reciben la configuracion por inyeccion de dependencias
(DIP) en lugar de leer ``os.environ`` directamente.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Parametros de ejecucion de BioAccess."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General ---
    app_env: str = "development"
    log_level: str = "INFO"

    # --- Vision ---
    camera_index: int = 0
    face_detector: str = "haar"
    liveness_strategy: str = "blink_then_fingers"
    face_encoder: str = "sface"
    similarity_metric: str = "cosine"
    # Coseno re-escalado a [0, 1]: 0.75 equivale a coseno 0.50. Calibrar
    # con el Golden Dataset (subir para menos falsos positivos).
    match_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    gallery_path: str = "data/gallery.json"
    event_cooldown_seconds: float = Field(default=3.0, ge=0.0)
    # Pausa tras validar un estudiante (4-5s o hasta que salga del cuadro).
    granted_pause_seconds: float = Field(default=4.5, ge=0.0)

    # --- IoT / Arduino ---
    serial_port: str = "COM8"
    serial_baudrate: int = 9600
    serial_timeout: float = 0.1
    serial_mock: bool = False

    # --- MongoDB ---
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "bioaccess"
    mongo_timeout_ms: int = 2000

    # --- API ---
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:8000"]
    )

    # --- Bus de eventos ---
    event_workers: int = Field(default=2, ge=1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuracion cacheada (una sola lectura del .env)."""
    return Settings()
