"""Pruebas de umbrales matematicos y estrategias de vision."""

from __future__ import annotations

import numpy as np
import pytest

from src.vision.liveness.blink import (
    BlinkCounter,
    BlinkLivenessStrategy,
    eye_aspect_ratio,
)
from src.vision.liveness.three_fingers import ThreeFingerGestureStrategy
from src.vision.matcher import EmbeddingMatcher
from src.vision.models import GalleryEntry
from src.vision.registry import (
    detector_registry,
    liveness_registry,
    load_builtin_strategies,
)
from src.vision.similarity import CosineSimilarity, EuclideanSimilarity

OPEN_EYE = [(0, 0), (1, -1), (2, -1), (3, 0), (2, 1), (1, 1)]
CLOSED_EYE = [(0, 0), (1, -0.1), (2, -0.1), (3, 0), (2, 0.1), (1, 0.1)]


def _vec(*values: float) -> np.ndarray:
    return np.asarray(values, dtype=np.float32)


# ---------------------------- Similitud --------------------------------
def test_cosine_identical_and_opposite() -> None:
    metric = CosineSimilarity()
    assert metric.similarity(_vec(1, 2, 3), _vec(1, 2, 3)) == pytest.approx(1)
    assert metric.similarity(_vec(1, 0), _vec(-1, 0)) == pytest.approx(0)


def test_euclidean_similarity_range() -> None:
    metric = EuclideanSimilarity()
    assert metric.similarity(_vec(0, 0), _vec(0, 0)) == pytest.approx(1)
    assert metric.similarity(_vec(0, 0), _vec(3, 4)) == pytest.approx(1 / 6)


def test_dimension_mismatch_raises() -> None:
    with pytest.raises(ValueError):
        CosineSimilarity().similarity(_vec(1, 2), _vec(1, 2, 3))


def test_matcher_respects_threshold() -> None:
    gallery = [
        GalleryEntry("u1", "Ana", _vec(1, 0, 0)),
        GalleryEntry("u2", "Luis", _vec(0, 1, 0)),
    ]
    matcher = EmbeddingMatcher(threshold=0.95)
    hit = matcher.match(_vec(0.99, 0.05, 0), gallery)
    miss = matcher.match(_vec(0.5, 0.5, 0.5), gallery)
    assert hit.is_match and hit.user_id == "u1"
    assert not miss.is_match and miss.user_id is None


def test_matcher_rejects_invalid_threshold() -> None:
    with pytest.raises(ValueError):
        EmbeddingMatcher(threshold=1.5)


# ---------------------------- Vitalidad --------------------------------
def test_eye_aspect_ratio_open_vs_closed() -> None:
    assert eye_aspect_ratio(OPEN_EYE) > 0.6
    assert eye_aspect_ratio(CLOSED_EYE) < 0.1


def test_blink_counter_requires_consecutive_frames() -> None:
    counter = BlinkCounter(ear_threshold=0.2, consecutive_frames=2)
    for ear in (0.3, 0.1, 0.3):  # 1 frame cerrado: ruido
        counter.update(ear)
    assert counter.blinks == 0
    for ear in (0.1, 0.1, 0.3):  # 2 frames cerrados: parpadeo
        counter.update(ear)
    assert counter.blinks == 1


def test_blink_strategy_detects_liveness() -> None:
    strategy = BlinkLivenessStrategy(required_blinks=1)
    for eye in (OPEN_EYE, CLOSED_EYE, CLOSED_EYE):
        assert not strategy.update_with_eyes(eye, eye).is_live
    assert strategy.update_with_eyes(OPEN_EYE, OPEN_EYE).is_live


def test_static_photo_never_passes() -> None:
    strategy = BlinkLivenessStrategy(required_blinks=1)
    results = [strategy.update_with_eyes(OPEN_EYE, OPEN_EYE)
               for _ in range(50)]
    assert not any(r.is_live for r in results)


def test_three_finger_gesture_streak() -> None:
    strategy = ThreeFingerGestureStrategy(required_frames=3)
    outcomes = [strategy.register_finger_count(n) for n in (3, 3, 2, 3, 3, 3)]
    assert [o.is_live for o in outcomes] == [
        False, False, False, False, False, True
    ]


# ---------------------------- Registro ---------------------------------
def test_registry_lists_builtin_strategies() -> None:
    load_builtin_strategies()
    assert {"haar", "mediapipe"} <= set(detector_registry.available)
    assert {"blink", "three_fingers"} <= set(liveness_registry.available)


def test_registry_unknown_name() -> None:
    load_builtin_strategies()
    with pytest.raises(ValueError, match="desconocido"):
        liveness_registry.create("iris")
