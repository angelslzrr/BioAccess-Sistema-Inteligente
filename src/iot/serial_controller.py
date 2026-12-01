"""Controlador Singleton del Arduino Uno."""

from __future__ import annotations

import logging
import threading
import time

from src.config import Settings, get_settings
from src.core.singleton import SingletonMeta
from src.iot.protocol import SerialCommand, encode_command
from src.iot.transports import (
    MockSerialTransport,
    PySerialTransport,
    SerialTransport,
    SerialTransportError,
)

logger = logging.getLogger(__name__)

# El Arduino Uno se reinicia (DTR) al abrir el puerto; el bootloader
# necesita ~2 s antes de poder recibir datos.
ARDUINO_BOOT_DELAY_S: float = 2.0


def build_transport(settings: Settings) -> SerialTransport:
    """Fabrica el transporte segun ``SERIAL_MOCK`` y ``SERIAL_PORT``."""
    if settings.serial_mock or not settings.serial_port.strip():
        return MockSerialTransport()
    return PySerialTransport(
        port=settings.serial_port,
        baudrate=settings.serial_baudrate,
        timeout=settings.serial_timeout,
    )


class SerialController(metaclass=SingletonMeta):
    """Punto unico de acceso al puerto serial (patron Singleton).

    Evita que dos componentes abran el mismo puerto COM (lo cual falla
    en Windows con "Access is denied") y serializa las escrituras con un
    lock para que las tramas nunca se entremezclen.
    """

    def __init__(
        self,
        transport: SerialTransport | None = None,
        settings: Settings | None = None,
        boot_delay_s: float | None = None,
        fallback_to_mock: bool = True,
    ) -> None:
        self._settings = settings or get_settings()
        self._transport = transport or build_transport(self._settings)
        self._fallback_to_mock = fallback_to_mock
        is_mock = isinstance(self._transport, MockSerialTransport)
        default_delay = 0.0 if is_mock else ARDUINO_BOOT_DELAY_S
        self._boot_delay_s = (
            default_delay if boot_delay_s is None else boot_delay_s
        )
        self._lock = threading.Lock()

    @property
    def is_connected(self) -> bool:
        return self._transport.is_open

    @property
    def is_mock(self) -> bool:
        return isinstance(self._transport, MockSerialTransport)

    @property
    def transport(self) -> SerialTransport:
        return self._transport

    # ------------------------------------------------------------------
    # Conexion
    # ------------------------------------------------------------------
    def connect(self) -> bool:
        """Abre el puerto. Si falla el real, cae a MockSerialTransport."""
        with self._lock:
            if self._transport.is_open:
                return True
            try:
                self._transport.open()
            except SerialTransportError as exc:
                if self._fallback_to_mock and not self.is_mock:
                    logger.warning(
                        "Arduino no disponible en %s (%s). "
                        "Usando transporte simulado (MockSerialTransport).",
                        self._settings.serial_port,
                        exc,
                    )
                    self._transport = MockSerialTransport()
                    self._transport.open()
                    self._boot_delay_s = 0.0
                    return True
                logger.error("Conexion serial fallida: %s", exc)
                return False
            if self._boot_delay_s > 0:
                time.sleep(self._boot_delay_s)
            if not self.is_mock:
                self._send_boot_ready_locked()
            logger.info("Arduino conectado (mock=%s).", self.is_mock)
            return True

    def _send_boot_ready_locked(self) -> None:
        """Envia el estado inicial ``W:Listo`` tras el reinicio DTR."""
        frame = encode_command(SerialCommand.WAITING, "Listo")
        try:
            self._transport.write(frame)
        except SerialTransportError as exc:
            logger.warning(
                "No se pudo enviar estado inicial W:Listo: %s", exc
            )

    def disconnect(self) -> None:
        with self._lock:
            if self._transport.is_open:
                self._transport.close()

    # ------------------------------------------------------------------
    # Envio de comandos
    # ------------------------------------------------------------------
    def send(self, command: SerialCommand, message: str = "") -> bool:
        """Envia una trama. Reintenta reconectar una vez si falla."""
        frame = encode_command(command, message)
        if not self.is_connected and not self.connect():
            return False
        with self._lock:
            try:
                self._transport.write(frame)
                return True
            except SerialTransportError as exc:
                logger.warning("Fallo de escritura serial: %s", exc)
                self._transport.close()
                return False

    def show_waiting(self, message: str = "Listo") -> bool:
        return self.send(SerialCommand.WAITING, message)

    def show_idle(self) -> bool:
        return self.send(SerialCommand.IDLE)

    def show_granted(self, display_name: str) -> bool:
        return self.send(SerialCommand.GRANTED, f"Hola {display_name}")

    def show_already_registered(self, display_name: str) -> bool:
        return self.send(SerialCommand.ALREADY_REGISTERED, display_name)

    def show_three_fingers(self) -> bool:
        return self.send(SerialCommand.THREE_FINGERS)

    def show_denied(self, reason: str = "No reconocido") -> bool:
        return self.send(SerialCommand.DENIED, reason)

    def show_spoof_alert(self) -> bool:
        return self.send(SerialCommand.SPOOF, "Fraude detectado")

    def ping(self, max_lines: int = 5) -> bool:
        """Healthcheck: envia PING y espera PONG.

        Descarta lineas previas (p. ej. ``ACK:G``) hasta ``max_lines``.
        """
        if not self.send(SerialCommand.PING):
            return False
        with self._lock:
            for _ in range(max_lines):
                response = self._transport.readline().strip()
                if response == b"PONG":
                    return True
                if not response:
                    break
        return False
