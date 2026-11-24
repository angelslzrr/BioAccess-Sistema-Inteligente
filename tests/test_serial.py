"""Pruebas del protocolo serial y del controlador Arduino (mock)."""

from __future__ import annotations

import pytest

from src.iot.protocol import SerialCommand, encode_command, sanitize_lcd_text
from src.iot.serial_controller import SerialController
from src.iot.transports import MockSerialTransport


@pytest.mark.parametrize(
    ("command", "message", "expected"),
    [
        (SerialCommand.IDLE, "", b"I\n"),
        (SerialCommand.GRANTED, "Hola Angel", b"G:Hola Angel\n"),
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


def test_ping_skips_previous_acks(
    serial_controller: SerialController,
) -> None:
    serial_controller.show_idle()
    assert serial_controller.ping()
