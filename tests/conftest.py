"""Fixtures compartidas de pytest."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.config import Settings
from src.core.event_bus import EventBus
from src.core.singleton import SingletonMeta
from src.iot.serial_controller import SerialController
from src.iot.transports import MockSerialTransport


@pytest.fixture(autouse=True)
def _reset_singletons() -> Iterator[None]:
    """Aisla cada prueba: ningun Singleton sobrevive entre tests."""
    SingletonMeta._instances.clear()
    yield
    SingletonMeta._instances.clear()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        serial_mock=True,
        mongo_uri="mongodb://localhost:27017",
        mongo_db_name="bioaccess_test",
        mongo_timeout_ms=200,
    )


@pytest.fixture
def mock_transport() -> MockSerialTransport:
    return MockSerialTransport(echo_to_log=False)


@pytest.fixture
def serial_controller(
    mock_transport: MockSerialTransport, settings: Settings
) -> SerialController:
    return SerialController(transport=mock_transport, settings=settings)


@pytest.fixture
def event_bus() -> Iterator[EventBus]:
    bus = EventBus(max_workers=2)
    yield bus
    bus.shutdown(wait=True)


@pytest.fixture
def mongo_connection(settings: Settings):  # type: ignore[no-untyped-def]
    """Conexion Singleton respaldada por mongomock (sin servidor)."""
    mongomock = pytest.importorskip("mongomock")
    from src.database.connection import MongoConnection

    return MongoConnection(
        settings=settings,
        client_factory=lambda *a, **kw: mongomock.MongoClient(tz_aware=True),
    )
