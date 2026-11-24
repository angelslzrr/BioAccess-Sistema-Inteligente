"""Eventos de dominio emitidos por el motor de acceso."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


class AccessStatus(str, Enum):
    """Resultado de un intento de acceso (mapea a los estados del LED)."""

    SCANNING = "scanning"          # LED azul
    GRANTED = "granted"            # LED verde
    DENIED = "denied"              # LED rojo
    SPOOF_DETECTED = "spoof"       # LED rojo + alerta de suplantacion


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid4().hex


@dataclass(frozen=True, slots=True)
class AccessEvent:
    """Evento inmutable "rostro validado / rechazado".

    Es el mensaje que viaja por el :class:`~src.core.event_bus.EventBus`
    hacia sus suscriptores (Arduino, logger de MongoDB, etc.).
    """

    status: AccessStatus
    user_id: str | None = None
    full_name: str | None = None
    similarity: float | None = None
    liveness_score: float | None = None
    reason: str | None = None
    latency_ms: float | None = None
    event_id: str = field(default_factory=_new_id)
    timestamp: datetime = field(default_factory=_utc_now)

    @property
    def is_granted(self) -> bool:
        return self.status is AccessStatus.GRANTED

    @property
    def is_alert(self) -> bool:
        return self.status is AccessStatus.SPOOF_DETECTED

    def to_document(self) -> dict[str, Any]:
        """Serializa el evento para persistirlo en MongoDB."""
        return {
            "event_id": self.event_id,
            "status": self.status.value,
            "user_id": self.user_id,
            "full_name": self.full_name,
            "similarity": self.similarity,
            "liveness_score": self.liveness_score,
            "reason": self.reason,
            "latency_ms": self.latency_ms,
            "is_alert": self.is_alert,
            "timestamp": self.timestamp,
        }
