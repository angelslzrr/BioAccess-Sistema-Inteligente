"""Pruebas de la API FastAPI con dependencias sustituidas."""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from src.api import dependencies  # noqa: E402
from src.api.main import create_app  # noqa: E402
from src.config import Settings  # noqa: E402
from src.database.connection import MongoConnection  # noqa: E402
from src.database.repositories.user_repository import (  # noqa: E402
    UserRepository,
)


class _FakeEnroller:
    """Sustituye al pipeline de vision (sin modelos en pruebas)."""

    def extract_embedding(self, image_bytes: bytes) -> np.ndarray:
        return np.full(128, 0.0884, dtype=np.float32)


@pytest.fixture
def client(
    settings: Settings, mongo_connection: MongoConnection
) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[dependencies.get_enrollment_service] = (
        _FakeEnroller
    )
    app.dependency_overrides[dependencies.get_app_settings] = (
        lambda: settings
    )
    app.dependency_overrides[dependencies.get_mongo_connection] = (
        lambda: mongo_connection
    )
    app.dependency_overrides[dependencies.get_user_repository] = (
        lambda: UserRepository(mongo_connection)
    )
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_enroll_and_list_users(client: TestClient) -> None:
    response = client.post(
        "/api/users/enroll",
        data={"student_code": "20200001", "full_name": "Ana Torres"},
        files={"photo": ("ana.jpg", b"\xff\xd8\xff fake", "image/jpeg")},
    )
    assert response.status_code == 201

    users = client.get("/api/users").json()
    assert [u["full_name"] for u in users] == ["Ana Torres"]


def test_enroll_rejects_non_images(client: TestClient) -> None:
    response = client.post(
        "/api/users/enroll",
        data={"student_code": "20200002", "full_name": "Luis Paz"},
        files={"photo": ("x.txt", b"hola", "text/plain")},
    )
    assert response.status_code == 415
