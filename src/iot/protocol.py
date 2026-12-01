"""Protocolo serial Python <-> Arduino.

Formato de trama (ASCII, terminada en ``\\n``)::

    <CMD>[:<MENSAJE>]\\n

* ``CMD``     -> 1 caracter (ver :class:`SerialCommand`).
* ``MENSAJE`` -> opcional, max. 16 caracteres ASCII (2da fila del LCD).

Ejemplos: ``G:Hola Angel\\n``, ``D:No registrado\\n``, ``I\\n``.
La primera fila del LCD la decide el Arduino segun el comando.
"""

from __future__ import annotations

import unicodedata
from enum import Enum

LCD_COLUMNS: int = 16
FRAME_TERMINATOR: str = "\n"
FRAME_SEPARATOR: str = ":"
_FORBIDDEN_CHARS: frozenset[str] = frozenset({"\n", "\r", FRAME_SEPARATOR})


class SerialCommand(str, Enum):
    """Comandos soportados por ``bioaccess_iot.ino``."""

    WAITING = "W"             # LED azul suave - listo / esperando
    IDLE = "I"                # Alias historico de espera
    GRANTED = "G"             # LED verde - acceso permitido
    ALREADY_REGISTERED = "A"  # LED celeste - ya registrado en sesion
    THREE_FINGERS = "3"       # LED amarillo - verificacion 3 dedos
    DENIED = "D"              # LED rojo - acceso denegado
    SPOOF = "F"               # LED rojo - alerta de fraude (parpadeo)
    PING = "P"                # Healthcheck -> el Arduino responde "PONG"


def sanitize_lcd_text(text: str, max_length: int = LCD_COLUMNS) -> str:
    """Normaliza texto para un LCD HD44780 (solo ASCII imprimible).

    Elimina tildes y enes (``"Núñez"`` -> ``"Nunez"``), caracteres de
    control y el separador de trama, y trunca a ``max_length``
    caracteres.
    """
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(
        ch for ch in ascii_text
        if ch.isprintable() and ch not in _FORBIDDEN_CHARS
    )
    return cleaned.strip()[:max_length]


def encode_command(command: SerialCommand, message: str = "") -> bytes:
    """Construye la trama binaria lista para ``serial.write``."""
    payload = sanitize_lcd_text(message)
    frame = command.value
    if payload:
        frame = f"{frame}{FRAME_SEPARATOR}{payload}"
    return f"{frame}{FRAME_TERMINATOR}".encode("ascii")
