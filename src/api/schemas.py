"""Esquemas Pydantic (contratos de entrada/salida de la API)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    version: str
    mongo: bool
    serial_mock: bool


class UserOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    student_code: str
    full_name: str
    email: str | None = None
    is_active: bool = True
    created_at: datetime | None = None
    embeddings_count: int = 0


class AccessStatsOut(BaseModel):
    total: int
    granted: int
    denied: int
    spoof: int
    alerts: int
    avg_latency_ms: float | None = None
    sessions: list[str] = Field(default_factory=list)


class EnrollmentResponse(BaseModel):
    user_id: str
    embeddings_stored: int = Field(ge=0)
    message: str


class AccessLogOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    event_id: str
    status: str
    user_id: str | None = None
    full_name: str | None = None
    similarity: float | None = None
    liveness_score: float | None = None
    reason: str | None = None
    latency_ms: float | None = None
    is_alert: bool = False
    session_week: int | None = None
    session_type: str | None = None
    session_label: str | None = None
    timestamp: datetime
