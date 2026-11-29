"""Patron Observer: bus de eventos de acceso.

Desacopla al productor del evento (motor de vision) de sus consumidores
(Arduino, MongoDB, websockets futuros...). Cada observador declara como
quiere ser notificado:

* ``DispatchMode.SYNC``  -> camino de tiempo real (Serial -> Arduino).
  Se ejecuta inline porque escribir unos bytes por USB toma < 5 ms.
* ``DispatchMode.ASYNC`` -> trabajo de E/S lento (MongoDB). Se delega a
  un ``ThreadPoolExecutor`` para no congelar los FPS de la camara.
"""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from enum import Enum
from types import TracebackType

from src.core.events import AccessEvent

logger = logging.getLogger(__name__)


class DispatchMode(Enum):
    """Forma en que el bus entrega el evento a un observador."""

    SYNC = "sync"
    ASYNC = "async"


class AccessEventObserver(ABC):
    """Interfaz de todo suscriptor de eventos de acceso."""

    dispatch_mode: DispatchMode = DispatchMode.ASYNC

    @property
    def name(self) -> str:
        return type(self).__name__

    @abstractmethod
    def on_access_event(self, event: AccessEvent) -> None:
        """Reacciona a un evento. No debe lanzar excepciones al bus."""


class EventBus:
    """Sujeto (Subject) del patron Observer."""

    def __init__(self, max_workers: int = 2) -> None:
        self._observers: list[AccessEventObserver] = []
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="bioaccess-event",
        )
        self._closed = False

    # ------------------------------------------------------------------
    # Gestion de suscriptores
    # ------------------------------------------------------------------
    def subscribe(self, observer: AccessEventObserver) -> None:
        with self._lock:
            if observer not in self._observers:
                self._observers.append(observer)
                logger.debug("Observer suscrito: %s", observer.name)

    def unsubscribe(self, observer: AccessEventObserver) -> None:
        with self._lock:
            if observer in self._observers:
                self._observers.remove(observer)

    @property
    def observers(self) -> tuple[AccessEventObserver, ...]:
        with self._lock:
            return tuple(self._observers)

    # ------------------------------------------------------------------
    # Publicacion
    # ------------------------------------------------------------------
    def publish(self, event: AccessEvent) -> list[Future[None]]:
        """Notifica a todos los observadores.

        Returns:
            Futures de los observadores asincronos (util en pruebas o
            para esperar el vaciado en un apagado ordenado).
        """
        if self._closed:
            raise RuntimeError("EventBus cerrado: no acepta eventos.")

        futures: list[Future[None]] = []
        for observer in self.observers:
            if observer.dispatch_mode is DispatchMode.SYNC:
                self._safe_notify(observer, event)
            else:
                futures.append(
                    self._executor.submit(self._safe_notify, observer, event)
                )
        return futures

    @staticmethod
    def _safe_notify(
        observer: AccessEventObserver, event: AccessEvent
    ) -> None:
        """Aisla fallos: un observador roto no afecta a los demas."""
        try:
            observer.on_access_event(event)
        except Exception:  # noqa: BLE001 - frontera de aislamiento
            logger.exception(
                "Error en observer %s procesando evento %s",
                observer.name,
                event.event_id,
            )

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def shutdown(self, wait: bool = True) -> None:
        self._closed = True
        self._executor.shutdown(wait=wait)

    def __enter__(self) -> EventBus:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.shutdown(wait=True)
