"""Capa IoT: comunicacion serial USB con el Arduino Uno."""

from src.iot.protocol import SerialCommand, encode_command
from src.iot.serial_controller import SerialController, build_transport
from src.iot.transports import (
    MockSerialTransport,
    PySerialTransport,
    SerialTransport,
)

__all__ = [
    "MockSerialTransport",
    "PySerialTransport",
    "SerialCommand",
    "SerialController",
    "SerialTransport",
    "build_transport",
    "encode_command",
]
