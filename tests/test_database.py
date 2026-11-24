"""Pruebas CRUD de repositorios usando mongomock (sin servidor)."""

from __future__ import annotations

from concurrent.futures import wait

from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus
from src.core.subscribers import MongoAccessLogObserver
from src.database.connection import MongoConnection
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.database.repositories.user_repository import UserRepository


def test_connection_is_singleton(mongo_connection: MongoConnection) -> None:
    assert MongoConnection() is mongo_connection
    assert mongo_connection.ping()


def test_user_crud(mongo_connection: MongoConnection) -> None:
    repo = UserRepository(mongo_connection)
    user_id = repo.create("20200001", "Ana Torres", embeddings=[[0.1, 0.2]])

    assert repo.find_by_id(user_id)["full_name"] == "Ana Torres"
    assert repo.find_by_student_code("20200001")["id"] == user_id
    assert "embeddings" not in repo.list_users()[0]
    assert len(repo.get_gallery()) == 1

    assert repo.add_embedding(user_id, [0.3, 0.4])
    assert repo.delete_by_id(user_id)
    assert repo.find_by_id(user_id) is None


def test_invalid_object_id(mongo_connection: MongoConnection) -> None:
    repo = UserRepository(mongo_connection)
    assert repo.find_by_id("no-es-un-objectid") is None
    assert not repo.delete_by_id("123")


def test_mongo_observer_persists_async(
    mongo_connection: MongoConnection, event_bus: EventBus
) -> None:
    repo = AccessLogRepository(mongo_connection)
    event_bus.subscribe(MongoAccessLogObserver(repo))

    futures = event_bus.publish(AccessEvent(status=AccessStatus.SCANNING))
    futures += event_bus.publish(
        AccessEvent(status=AccessStatus.SPOOF_DETECTED, reason="foto")
    )
    wait(futures, timeout=2)

    logs = repo.list_recent()
    assert len(logs) == 1  # SCANNING no se audita
    assert repo.list_alerts()[0]["reason"] == "foto"
