"""Prueba rapida de hardware para el Arduino Uno (LED RGB + LCD 16x2).

Envia secuencialmente todos los estados del protocolo BioAccess con
2.5 segundos de pausa entre cada uno, sin necesidad de abrir la camara.

Uso::

    python scripts/test_arduino.py
    python scripts/test_arduino.py --port COM8 --baudrate 9600
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import get_settings  # noqa: E402
from src.iot.protocol import SerialCommand, encode_command  # noqa: E402
from src.iot.serial_controller import ARDUINO_BOOT_DELAY_S  # noqa: E402
from src.iot.transports import (  # noqa: E402
    PySerialTransport,
    SerialTransportError,
)

STEP_DELAY_SECONDS: float = 2.5

TEST_SEQUENCE: list[tuple[str, SerialCommand, str]] = [
    ("Espera / Listo (LED azul suave)", SerialCommand.WAITING, ""),
    ("Verificacion 3 dedos (LED amarillo)", SerialCommand.THREE_FINGERS, ""),
    ("Acceso concedido (LED verde)", SerialCommand.GRANTED, "Angel"),
    ("Ya registrado (LED celeste)", SerialCommand.ALREADY_REGISTERED, "Angel"),
    ("Acceso denegado (LED rojo)", SerialCommand.DENIED, "No registrado"),
    (
        "Fallo prueba de vida (LED rojo 3x + fijo)",
        SerialCommand.SPOOF,
        "Alerta",
    ),
    ("Retorno a espera (LED azul suave)", SerialCommand.WAITING, ""),
]


def parse_args() -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Prueba de LED RGB y LCD 16x2 en Arduino Uno."
    )
    parser.add_argument(
        "--port",
        default=settings.serial_port,
        help="Puerto serial del Arduino (por defecto el del .env).",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=settings.serial_baudrate,
        help="Velocidad en baudios (por defecto 9600).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=STEP_DELAY_SECONDS,
        help="Segundos entre cada estado (por defecto 2.5).",
    )
    return parser.parse_args()


def _format_frame(command: SerialCommand, message: str) -> bytes:
    """Construye la trama usando el protocolo oficial ``TIPO:MENSAJE``."""
    if not message:
        return f"{command.value}:\n".encode("ascii")
    return encode_command(command, message)


def main() -> int:
    args = parse_args()
    transport = PySerialTransport(
        port=args.port,
        baudrate=args.baudrate,
        timeout=0.5,
    )
    print(f"Conectando a Arduino en {args.port} ({args.baudrate} baudios)...")
    try:
        transport.open()
    except SerialTransportError as exc:
        print(f"[ERROR] No se pudo abrir {args.port}: {exc}")
        print(
            "Verifica que el Arduino este conectado, que el puerto sea "
            "correcto y que el Monitor Serial de Arduino IDE este cerrado."
        )
        return 1

    try:
        print(
            f"Esperando {ARDUINO_BOOT_DELAY_S:.1f}s al reinicio del "
            "Arduino Uno..."
        )
        time.sleep(ARDUINO_BOOT_DELAY_S)
        boot_line = transport.readline().decode("ascii", errors="ignore")
        if boot_line.strip():
            print(f"Arduino <- {boot_line.strip()}")

        for idx, (label, command, message) in enumerate(TEST_SEQUENCE, 1):
            frame = _format_frame(command, message)
            print(f"[{idx}/{len(TEST_SEQUENCE)}] {label} -> {frame!r}")
            transport.write(frame)
            ack = transport.readline().decode("ascii", errors="ignore").strip()
            if ack:
                print(f"        Arduino <- {ack}")
            if idx < len(TEST_SEQUENCE):
                time.sleep(args.delay)

        print("Prueba completada con exito.")
        return 0
    except KeyboardInterrupt:
        print("\nPrueba interrumpida por el usuario.")
        return 0
    finally:
        transport.close()
        print("Puerto serial cerrado.")


if __name__ == "__main__":
    raise SystemExit(main())
