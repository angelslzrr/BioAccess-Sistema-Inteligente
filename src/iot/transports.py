"""Transportes seriales intercambiables (DIP).

``SerialController`` depende de la abstraccion :class:`SerialTransport`,
lo que permite usar el Arduino real (:class:`PySerialTransport`) o un
simulador en memoria (:class:`MockSerialTransport`) sin cambiar codigo.
"""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from collections import deque
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    import serial

logger = logging.getLogger(__name__)


class SerialTransportError(RuntimeError):
    """Error de E/S en el puerto serial."""


class SerialTransport(ABC):
    """Contrato minimo de un canal serial."""

    @property
    @abstractmethod
    def is_open(self) -> bool: ...

    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def write(self, data: bytes) -> int: ...

    @abstractmethod
    def readline(self) -> bytes: ...


class PySerialTransport(SerialTransport):
    """Transporte real basado en ``pyserial``."""

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        timeout: float = 0.1,
    ) -> None:
        self._port = port
        self._baudrate = baudrate
        self._timeout = timeout
        self._serial: serial.Serial | None = None

    @property
    def is_open(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def open(self) -> None:
        import serial  # import diferido: no requerido en modo mock

        try:
            self._serial = serial.Serial(
                port=self._port,
                baudrate=self._baudrate,
                timeout=self._timeout,
                write_timeout=self._timeout,
            )
        except (serial.SerialException, OSError) as exc:
            raise SerialTransportError(
                f"No se pudo abrir {self._port}: {exc}"
            ) from exc

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def write(self, data: bytes) -> int:
        if not self.is_open or self._serial is None:
            raise SerialTransportError("Puerto serial no abierto.")
        try:
            written = self._serial.write(data)
            self._serial.flush()
        except Exception as exc:  # noqa: BLE001 - SerialException/OSError
            raise SerialTransportError(str(exc)) from exc
        return int(written or 0)

    def readline(self) -> bytes:
        if not self.is_open or self._serial is None:
            return b""
        return bytes(self._serial.readline())


class MockSerialTransport(SerialTransport):
    """Simulador en memoria para desarrollo y pruebas sin Arduino.

    Registra cada trama enviada y responde ``PONG`` a los ``PING``.
    """

    def __init__(self, echo_to_log: bool = True) -> None:
        self._open = False
        self._echo = echo_to_log
        self._lock = threading.Lock()
        self.sent_frames: list[bytes] = []
        self._responses: deque[bytes] = deque()

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True
        logger.info("[MOCK SERIAL] Puerto simulado abierto.")

    def close(self) -> None:
        self._open = False
        logger.info("[MOCK SERIAL] Puerto simulado cerrado.")

    def write(self, data: bytes) -> int:
        if not self._open:
            raise SerialTransportError("Puerto simulado no abierto.")
        with self._lock:
            self.sent_frames.append(data)
            if data.startswith(b"P"):
                self._responses.append(b"PONG\n")
            else:
                self._responses.append(b"ACK:" + data[:1] + b"\n")
        if self._echo:
            logger.info("[MOCK SERIAL] -> %r", data)
        return len(data)

    def readline(self) -> bytes:
        with self._lock:
            return self._responses.popleft() if self._responses else b""

    def snapshot(self) -> dict[str, Any]:
        """Estado interno, util para depuracion."""
        with self._lock:
            return {"open": self._open, "frames": list(self.sent_frames)}
