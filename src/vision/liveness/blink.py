"""Vitalidad por parpadeo usando el Eye Aspect Ratio (EAR).

Referencia: Soukupova & Cech (2016), "Real-Time Eye Blink Detection
using Facial Landmarks".

    EAR = (||p2 - p6|| + ||p3 - p5||) / (2 * ||p1 - p4||)

Una foto impresa mantiene el EAR constante; un rostro real lo hace caer
por debajo del umbral durante algunos frames al parpadear.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import numpy as np

from src.vision.interfaces import LivenessStrategy
from src.vision.mediapipe_runtime import (
    LEFT_EYE_IDX,
    RIGHT_EYE_IDX,
    get_analyzer,
)
from src.vision.models import FaceDetection, Frame, LivenessResult, Point
from src.vision.registry import liveness_registry


def eye_aspect_ratio(eye: Sequence[Point]) -> float:
    """Calcula el EAR a partir de 6 puntos (p1..p6) de un ojo."""
    if len(eye) != 6:
        raise ValueError("Se requieren exactamente 6 landmarks por ojo.")
    p = np.asarray(eye, dtype=np.float64)
    vertical = np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])
    horizontal = np.linalg.norm(p[0] - p[3])
    if horizontal == 0:
        return 0.0
    return float(vertical / (2.0 * horizontal))


class BlinkCounter:
    """Maquina de estados que cuenta parpadeos a partir de valores EAR."""

    def __init__(
        self,
        ear_threshold: float = 0.21,
        consecutive_frames: int = 2,
    ) -> None:
        self.ear_threshold = ear_threshold
        self.consecutive_frames = consecutive_frames
        self._closed_frames = 0
        self.blinks = 0

    def update(self, ear: float) -> int:
        if ear < self.ear_threshold:
            self._closed_frames += 1
        else:
            if self._closed_frames >= self.consecutive_frames:
                self.blinks += 1
            self._closed_frames = 0
        return self.blinks

    def reset(self) -> None:
        self._closed_frames = 0
        self.blinks = 0


@liveness_registry.register("blink")
class BlinkLivenessStrategy(LivenessStrategy):
    """Aprueba la vitalidad tras detectar ``required_blinks`` parpadeos.

    Los 6 landmarks de cada ojo salen de MediaPipe Face Mesh. Si no se
    detecta ningun parpadeo dentro de ``timeout_s`` el resultado pasa a
    ser concluyente y negativo (foto impresa o pantalla estatica).
    """

    name = "blink"

    def __init__(
        self,
        required_blinks: int = 1,
        ear_threshold: float = 0.21,
        consecutive_frames: int = 2,
        timeout_s: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._required_blinks = required_blinks
        self._counter = BlinkCounter(ear_threshold, consecutive_frames)
        self._timeout_s = timeout_s
        self._clock = clock
        self._started: float | None = None
        self.last_ear: float | None = None

    def update_with_eyes(
        self,
        left_eye: Sequence[Point],
        right_eye: Sequence[Point],
    ) -> LivenessResult:
        """Logica matematica ya testeable sin camara."""
        ear = (eye_aspect_ratio(left_eye) + eye_aspect_ratio(right_eye)) / 2
        self.last_ear = ear
        blinks = self._counter.update(ear)
        is_live = blinks >= self._required_blinks
        return LivenessResult(
            is_live=is_live,
            score=min(blinks / self._required_blinks, 1.0),
            strategy=self.name,
            reason=None if is_live else "Esperando parpadeo",
            is_conclusive=is_live,
        )

    def evaluate(self, frame: Frame, face: FaceDetection) -> LivenessResult:
        now = self._clock()
        if self._started is None:
            self._started = now
        mesh = get_analyzer().face_mesh(frame)
        if mesh is None:
            result = LivenessResult(
                is_live=False,
                score=0.0,
                strategy=self.name,
                reason="Ojos no visibles",
                is_conclusive=False,
            )
        else:
            result = self.update_with_eyes(
                mesh[list(LEFT_EYE_IDX)], mesh[list(RIGHT_EYE_IDX)]
            )
        if result.is_live or now - self._started < self._timeout_s:
            return result
        return LivenessResult(
            is_live=False,
            score=result.score,
            strategy=self.name,
            reason="Sin parpadeo (posible foto)",
            is_conclusive=True,
        )

    def reset(self) -> None:
        self._counter.reset()
        self._started = None
