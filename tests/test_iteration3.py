"""Pruebas de la iteracion 3: sesiones, deduplicacion y HUD 2 pasos."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from src.core.engine import AccessEngine
from src.core.event_bus import AccessEventObserver, DispatchMode, EventBus
from src.core.events import AccessEvent, AccessStatus, ClassSession
from src.database.connection import MongoConnection
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.vision.liveness import blink as blink_module
from src.vision.liveness import three_fingers as fingers_module
from src.vision.liveness.blink import BlinkLivenessStrategy
from src.vision.liveness.sequential import BlinkThenFingersStrategy
from src.vision.liveness.three_fingers import ThreeFingerGestureStrategy
from src.vision.models import (
    BoundingBox,
    FaceDetection,
    LivenessResult,
    MatchResult,
    VisionResult,
)

FACE = FaceDetection(box=BoundingBox(0, 0, 100, 100))
FRAME = np.zeros((4, 4, 3), dtype=np.uint8)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class _Recorder(AccessEventObserver):
    dispatch_mode = DispatchMode.SYNC

    def __init__(self) -> None:
        self.events: list[AccessEvent] = []

    def on_access_event(self, event: AccessEvent) -> None:
        self.events.append(event)


class _FakePipeline:
    """Pipeline configurable para probar AccessEngine sin camara."""

    def __init__(self) -> None:
        self.next_result = VisionResult(face=None)
        self.face_present = True
        self.resets = 0

    def process(self, frame: np.ndarray) -> VisionResult:
        return self.next_result

    def has_face(self, frame: np.ndarray) -> bool:
        return self.face_present

    def reset_liveness(self) -> None:
        self.resets += 1

    def close(self) -> None:
        pass


class _StaticAnalyzer:
    """Sin parpadeo y sin manos visibles (simula foto impresa)."""

    def face_mesh(self, frame: np.ndarray) -> np.ndarray:
        mesh = np.zeros((478, 2), dtype=np.float32)
        open_eye = [(0, 0), (1, -1), (2, -1), (3, 0), (2, 1), (1, 1)]
        for idx_group in (
            blink_module.LEFT_EYE_IDX,
            blink_module.RIGHT_EYE_IDX,
        ):
            for idx, point in zip(idx_group, open_eye):
                mesh[idx] = point
        return mesh

    def hands(self, frame: np.ndarray) -> list[Any]:
        return []


def test_session_label_and_repository_queries(
    mongo_connection: MongoConnection,
) -> None:
    repo = AccessLogRepository(mongo_connection)
    s12 = ClassSession(week=12, session_type="Práctica")
    s11 = ClassSession(week=11, session_type="Teoría")
    assert s12.label == "S12 · Práctica"

    # Registro antiguo sin campos de sesion (compatibilidad hacia atras)
    repo.insert(
        AccessEvent(
            status=AccessStatus.GRANTED, user_id="u0", full_name="Legacy"
        ).to_document()
    )
    repo.insert(
        AccessEvent(
            status=AccessStatus.GRANTED,
            user_id="u1",
            full_name="Ana Torres",
            session_week=s12.week,
            session_type=s12.session_type,
            session_label=s12.label,
        ).to_document()
    )
    repo.insert(
        AccessEvent(
            status=AccessStatus.DENIED,
            session_week=s11.week,
            session_type=s11.session_type,
            session_label=s11.label,
        ).to_document()
    )

    assert len(repo.list_recent(session_label=s12.label)) == 1
    assert repo.get_registered_user_ids(s12.label) == {"u1"}
    assert repo.list_sessions() == ["S12 · Práctica", "S11 · Teoría"]
    assert repo.stats()["sessions"] == ["S12 · Práctica", "S11 · Teoría"]


def test_engine_deduplicates_per_session_and_transitions(
    event_bus: EventBus,
) -> None:
    clock = _Clock()
    pipeline = _FakePipeline()
    recorder = _Recorder()
    event_bus.subscribe(recorder)

    session = ClassSession(week=12, session_type="Práctica")
    engine = AccessEngine(
        pipeline,  # type: ignore[arg-type]
        event_bus,
        granted_pause_seconds=4.5,
        session=session,
        clock=clock,
        no_face_release_frames=2,
        min_pause_seconds=1.0,
    )

    live = LivenessResult(is_live=True, score=1.0, strategy="blink")
    match = MatchResult(
        is_match=True, similarity=0.95, user_id="u1", full_name="Ana Torres"
    )
    pipeline.next_result = VisionResult(face=FACE, liveness=live, match=match)

    # 1. Primera validacion: registra y entra en estado granted
    report1 = engine.process_frame_report(FRAME)
    assert report1.event is not None and report1.event.is_granted
    assert report1.event.session_label == "S12 · Práctica"
    assert len(recorder.events) == 1
    assert engine.ui_snapshot()["ui_state"] == "granted"
    assert engine.ui_snapshot()["user_name"] == "Ana Torres"

    # 2. Rostro sale del cuadro tras min_pause_seconds -> vuelve a waiting
    clock.now = 1.2
    pipeline.face_present = False
    engine.process_frame_report(FRAME)
    engine.process_frame_report(FRAME)
    assert engine.ui_snapshot()["ui_state"] == "waiting"

    # 3. Mismo estudiante vuelve en la misma sesion -> already_registered
    clock.now = 2.0
    pipeline.face_present = True
    report2 = engine.process_frame_report(FRAME)
    assert report2.event is None
    assert report2.already_registered_name == "Ana Torres"
    assert len(recorder.events) == 1  # sin duplicar en MongoDB
    assert engine.ui_snapshot()["ui_state"] == "already_registered"

    # 4. skip_to_next vuelve a waiting de inmediato
    engine.skip_to_next()
    assert engine.ui_snapshot()["ui_state"] == "waiting"


def test_blink_then_fingers_both_fail_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analyzer = _StaticAnalyzer()
    monkeypatch.setattr(blink_module, "get_analyzer", lambda: analyzer)
    monkeypatch.setattr(fingers_module, "get_analyzer", lambda: analyzer)
    clock = _Clock()
    strategy = BlinkThenFingersStrategy(
        primary=BlinkLivenessStrategy(timeout_s=1.0, clock=clock),
        fallback=ThreeFingerGestureStrategy(timeout_s=1.0, clock=clock),
    )

    strategy.evaluate(FRAME, FACE)
    clock.now = 1.5
    step2 = strategy.evaluate(FRAME, FACE)
    assert not step2.is_conclusive
    assert step2.reason == "Muestre 3 dedos"

    strategy.evaluate(FRAME, FACE)
    clock.now = 3.0
    final = strategy.evaluate(FRAME, FACE)
    assert final.is_conclusive and not final.is_live
    assert final.reason == "Posible suplantación (falló prueba de vida)"


def test_api_session_filter_and_scanner_next(
    settings, mongo_connection: MongoConnection
) -> None:
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from src.api import dependencies
    from src.api.main import create_app

    class _FakeScanner:
        def __init__(self) -> None:
            self.session: ClassSession | None = None
            self.active = False
            self.ui_state = "waiting"

        def start(self, session: ClassSession | None = None) -> dict[str, Any]:
            self.session = session
            self.active = True
            return self.status()

        def stop(self) -> dict[str, Any]:
            self.active = False
            self.session = None
            return self.status()

        def next_student(self) -> dict[str, Any]:
            self.ui_state = "waiting"
            return self.status()

        def status(self) -> dict[str, Any]:
            return {
                "state": "active" if self.active else "stopped",
                "active": self.active,
                "paused": False,
                "error": None,
                "detector": "mediapipe",
                "ui_state": self.ui_state,
                "user_name": None,
                "countdown": None,
                "session_week": self.session.week if self.session else None,
                "session_type": (
                    self.session.session_type if self.session else None
                ),
                "session_label": self.session.label if self.session else None,
            }

    fake_scanner = _FakeScanner()
    app = create_app(settings)
    app.dependency_overrides[dependencies.get_app_settings] = lambda: settings
    app.dependency_overrides[dependencies.get_mongo_connection] = (
        lambda: mongo_connection
    )
    app.dependency_overrides[dependencies.get_access_log_repository] = (
        lambda: AccessLogRepository(mongo_connection)
    )
    app.dependency_overrides[dependencies.get_scanner] = lambda: fake_scanner

    with TestClient(app) as client:
        res = client.post(
            "/api/scanner/start",
            json={"week": 12, "session_type": "Práctica"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["session_label"] == "S12 · Práctica"
        assert body["ui_state"] == "waiting"

        res_next = client.post("/api/scanner/next")
        assert res_next.status_code == 200
        assert res_next.json()["ui_state"] == "waiting"

        repo = AccessLogRepository(mongo_connection)
        repo.insert(
            AccessEvent(
                status=AccessStatus.GRANTED,
                user_id="u1",
                full_name="Ana",
                session_week=12,
                session_type="Práctica",
                session_label="S12 · Práctica",
            ).to_document()
        )
        logs = client.get(
            "/api/access-logs", params={"session": "S12 · Práctica"}
        ).json()
        assert len(logs) == 1
        assert logs[0]["session_label"] == "S12 · Práctica"
        assert client.get("/api/access-logs/sessions").json() == [
            "S12 · Práctica"
        ]
