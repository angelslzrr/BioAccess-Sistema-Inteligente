"""Suscriptores concretos del bus de eventos (patron Observer)."""

from __future__ import annotations

import logging

from src.core.event_bus import AccessEventObserver, DispatchMode
from src.core.events import AccessEvent, AccessStatus
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.iot.serial_controller import SerialController

logger = logging.getLogger(__name__)


class ArduinoObserver(AccessEventObserver):
    """Traduce eventos de acceso a comandos seriales (LED + LCD).

    Es ``SYNC`` porque pertenece al camino de tiempo real
    (meta: < 1000 ms desde la captura hasta el LED).
    """

    dispatch_mode = DispatchMode.SYNC

    def __init__(self, controller: SerialController | None = None) -> None:
        self._controller = controller or SerialController()

    def on_access_event(self, event: AccessEvent) -> None:
        if event.status is AccessStatus.GRANTED:
            first_name = (event.full_name or "").split(" ")[0]
            self._controller.show_granted(first_name or "Bienvenido")
        elif event.status is AccessStatus.SPOOF_DETECTED:
            self._controller.show_spoof_alert()
        elif event.status is AccessStatus.DENIED:
            self._controller.show_denied(event.reason or "No reconocido")
        else:
            self._controller.show_idle()

    def on_ui_state_change(
        self, ui_state: str, user_name: str | None = None
    ) -> None:
        """Sincroniza estados en vivo (espera, 3 dedos, duplicado)."""
        if ui_state == "waiting":
            self._controller.show_waiting()
        elif ui_state == "three_fingers":
            self._controller.show_three_fingers()
        elif ui_state == "already_registered":
            first_name = (user_name or "").split(" ")[0]
            self._controller.show_already_registered(
                first_name or "Registrado"
            )


class MongoAccessLogObserver(AccessEventObserver):
    """Persiste cada evento en ``access_logs`` sin bloquear la camara."""

    dispatch_mode = DispatchMode.ASYNC

    def __init__(self, repository: AccessLogRepository | None = None) -> None:
        self._repository = repository or AccessLogRepository()

    def on_access_event(self, event: AccessEvent) -> None:
        if event.status is AccessStatus.SCANNING:
            return  # los estados transitorios no se auditan
        self._repository.insert(event.to_document())


class LoggingObserver(AccessEventObserver):
    """Observador de diagnostico: escribe cada evento en el log."""

    dispatch_mode = DispatchMode.ASYNC

    def on_access_event(self, event: AccessEvent) -> None:
        logger.info(
            "Evento %s | usuario=%s | similitud=%s | motivo=%s",
            event.status.value,
            event.full_name,
            event.similarity,
            event.reason,
        )
