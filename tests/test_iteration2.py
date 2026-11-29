"""Pruebas de la iteracion 2 (sin camara ni modelos nativos)."""

from __future__ import annotations

import numpy as np
import pytest

from src.core.engine import FrameReport
from src.core.events import AccessEvent, AccessStatus
from src.ui.preview import StatusTracker, to_ascii
from src.vision.gallery_store import LocalGalleryStore
from src.vision.liveness import blink as blink_module
from src.vision.liveness.blink import BlinkLivenessStrategy
from src.vision.liveness.sequential import BlinkThenFingersStrategy
from src.vision.liveness.three_fingers import count_extended_fingers
from src.vision.matcher import EmbeddingMatcher
from src.vision.models import (
    BoundingBox,
    FaceDetection,
    GalleryEntry,
    VisionResult,
)
from src.vision.similarity import create_metric

FACE = FaceDetection(box=BoundingBox(0, 0, 10, 10))
FRAME = np.zeros((4, 4, 3), dtype=np.uint8)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeAnalyzer:
    """Devuelve siempre los ojos abiertos (como una foto estatica)."""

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


def _hand(extended: set[int]) -> list[tuple[float, float]]:
    """Mano sintetica: muneca en el origen, dedos hacia arriba."""
    pts = [(0.0, 0.0)] * 21
    pts[17] = (3.0, -1.0)  # base del menique
    pts[3], pts[4] = (-1.0, -1.0), (
        (-3.0, -1.0) if 4 in extended else (0.0, -1.0)
    )
    for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)):
        pts[pip] = (float(tip), -2.0)
        pts[tip] = (float(tip), -4.0 if tip in extended else -1.0)
    return pts


def test_count_fingers_three_and_fist() -> None:
    assert count_extended_fingers(_hand({8, 12, 16})) == 3
    assert count_extended_fingers(_hand(set())) == 0
    assert count_extended_fingers(_hand({4, 8, 12, 16, 20})) == 5


def test_count_fingers_requires_21_points() -> None:
    with pytest.raises(ValueError):
        count_extended_fingers([(0.0, 0.0)] * 5)


def test_blink_times_out_as_spoof(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blink_module, "get_analyzer", FakeAnalyzer)
    clock = FakeClock()
    strategy = BlinkLivenessStrategy(timeout_s=5.0, clock=clock)
    assert not strategy.evaluate(FRAME, FACE).is_conclusive
    clock.now = 5.1
    result = strategy.evaluate(FRAME, FACE)
    assert result.is_conclusive and not result.is_live
    strategy.reset()
    assert not strategy.evaluate(FRAME, FACE).is_conclusive


def test_blink_then_fingers_escalates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(blink_module, "get_analyzer", FakeAnalyzer)
    clock = FakeClock()
    primary = BlinkLivenessStrategy(timeout_s=1.0, clock=clock)
    strategy = BlinkThenFingersStrategy(primary=primary)
    strategy.evaluate(FRAME, FACE)
    clock.now = 2.0
    result = strategy.evaluate(FRAME, FACE)
    assert not result.is_conclusive
    assert result.reason == "Muestre 3 dedos"


def test_create_metric_by_name() -> None:
    assert create_metric("Cosine").name == "cosine"
    assert create_metric("euclidean").name == "euclidean"
    with pytest.raises(ValueError):
        create_metric("manhattan")


def test_matcher_margin_rejects_ambiguous_identity() -> None:
    gallery = [
        GalleryEntry("u1", "Ana", np.array([1.0, 0.0], np.float32)),
        GalleryEntry("u2", "Luis", np.array([0.99, 0.14], np.float32)),
    ]
    probe = np.array([1.0, 0.05], np.float32)
    assert EmbeddingMatcher(0.5).match(probe, gallery).is_match
    strict = EmbeddingMatcher(0.5, min_margin=0.1)
    assert not strict.match(probe, gallery).is_match


def test_gallery_store_roundtrip(tmp_path) -> None:
    store = LocalGalleryStore(tmp_path / "sub" / "gallery.json")
    assert store.load() == []
    vector = np.arange(4, dtype=np.float32)
    assert store.add_samples("u1", "Ana Perez", [vector, vector]) == 2
    loaded = store.load()
    assert len(loaded) == 2 and loaded[0].full_name == "Ana Perez"
    np.testing.assert_allclose(loaded[0].embedding, vector)


def test_status_tracker_holds_final_state() -> None:
    clock = FakeClock()
    tracker = StatusTracker(hold_seconds=2.0, clock=clock)
    empty = FrameReport(VisionResult(face=None), 12.0)
    assert tracker.update(empty).status is AccessStatus.SCANNING
    event = AccessEvent(status=AccessStatus.SPOOF_DETECTED, reason="Foto")
    held = FrameReport(VisionResult(face=FACE), 30.0, event)
    assert tracker.update(held).status is AccessStatus.SPOOF_DETECTED
    clock.now = 1.0
    assert tracker.update(empty).status is AccessStatus.SPOOF_DETECTED
    clock.now = 2.5
    assert tracker.update(empty).status is AccessStatus.SCANNING


def test_to_ascii_strips_accents() -> None:
    assert to_ascii("Ángel Peña") == "Angel Pena"
