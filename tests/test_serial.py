"""Pruebas del protocolo serial y del controlador Arduino (mock)."""

from __future__ import annotations

import pytest

from src.config import Settings
from src.core.subscribers import ArduinoObserver
from src.iot.protocol import SerialCommand, encode_command, sanitize_lcd_text
from src.iot.serial_controller import SerialController
from src.iot.transports import (
    MockSerialTransport,
    SerialTransport,
    SerialTransportError,
)


class _FailingTransport(SerialTransport):
    """Transporte que siempre falla al abrir (simula Arduino desconectado)."""

    @property
    def is_open(self) -> bool:
        return False

    def open(self) -> None:
        raise SerialTransportError("Puerto COM8 no disponible")

    def close(self) -> None:
        pass

    def write(self, data: bytes) -> int:
        raise SerialTransportError("No abierto")

    def readline(self) -> bytes:
        return b""


@pytest.mark.parametrize(
    ("command", "message", "expected"),
    [
        (SerialCommand.IDLE, "", b"I\n"),
        (SerialCommand.WAITING, "Listo", b"W:Listo\n"),
        (SerialCommand.GRANTED, "Hola Angel", b"G:Hola Angel\n"),
        (SerialCommand.ALREADY_REGISTERED, "Angel", b"A:Angel\n"),
        (SerialCommand.THREE_FINGERS, "", b"3\n"),
        (SerialCommand.DENIED, "No reconocido", b"D:No reconocido\n"),
        (SerialCommand.PING, "", b"P\n"),
    ],
)
def test_encode_command(
    command: SerialCommand, message: str, expected: bytes
) -> None:
    assert encode_command(command, message) == expected


def test_sanitize_removes_accents_and_truncates() -> None:
    assert sanitize_lcd_text("Hola Núñez") == "Hola Nunez"
    assert sanitize_lcd_text("Áéíóú Ññ") == "Aeiou Nn"
    assert len(sanitize_lcd_text("x" * 40)) == 16


def test_sanitize_strips_frame_control_chars() -> None:
    assert sanitize_lcd_text("a:b\nc\r") == "abc"


def test_controller_is_singleton(
    serial_controller: SerialController,
) -> None:
    assert SerialController() is serial_controller


def test_controller_sends_frames(
    serial_controller: SerialController,
    mock_transport: MockSerialTransport,
) -> None:
    assert serial_controller.show_granted("Angel")
    assert serial_controller.show_spoof_alert()
    assert mock_transport.sent_frames == [
        b"G:Hola Angel\n",
        b"F:Fraude detectado\n",
    ]


def test_controller_falls_back_to_mock_when_port_fails(
    settings: Settings,
) -> None:
    controller = SerialController(
        transport=_FailingTransport(),
        settings=settings.model_copy(update={"serial_mock": False}),
        boot_delay_s=0.0,
    )
    assert controller.connect()
    assert controller.is_mock
    assert controller.show_waiting()
    assert isinstance(controller.transport, MockSerialTransport)
    assert controller.transport.sent_frames == [b"W:Listo\n"]


def test_arduino_observer_syncs_live_ui_states(
    serial_controller: SerialController,
    mock_transport: MockSerialTransport,
) -> None:
    observer = ArduinoObserver(serial_controller)
    observer.on_ui_state_change("three_fingers")
    observer.on_ui_state_change("already_registered", "Ángel Núñez")
    observer.on_ui_state_change("waiting")
    assert mock_transport.sent_frames == [
        b"3\n",
        b"A:Angel\n",
        b"W:Listo\n",
    ]


def test_ping_skips_previous_acks(
    serial_controller: SerialController,
) -> None:
    serial_controller.show_idle()
    assert serial_controller.ping()
