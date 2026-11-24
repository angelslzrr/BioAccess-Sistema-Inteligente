"""Vitalidad por parpadeo usando el Eye Aspect Ratio (EAR).

Referencia: Soukupova & Cech (2016), "Real-Time Eye Blink Detection
using Facial Landmarks".

    EAR = (||p2 - p6|| + ||p3 - p5||) / (2 * ||p1 - p4||)

Una foto impresa mantiene el EAR constante; un rostro real lo hace caer
por debajo del umbral durante algunos frames al parpadear.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from src.vision.interfaces import LivenessStrategy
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

    TODO(iteracion-2): obtener los 6 landmarks de cada ojo con
    MediaPipe Face Mesh (indices 33,160,158,133,153,144 y
    362,385,387,263,373,380) y alimentar :meth:`update_with_eyes`.
    """

    name = "blink"

    def __init__(
        self,
        required_blinks: int = 1,
        ear_threshold: float = 0.21,
        consecutive_frames: int = 2,
    ) -> None:
        self._required_blinks = required_blinks
        self._counter = BlinkCounter(ear_threshold, consecutive_frames)

    def update_with_eyes(
        self,
        left_eye: Sequence[Point],
        right_eye: Sequence[Point],
    ) -> LivenessResult:
        """Logica matematica ya testeable sin camara."""
        ear = (eye_aspect_ratio(left_eye) + eye_aspect_ratio(right_eye)) / 2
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
        raise NotImplementedError(
            "Extraccion de landmarks (Face Mesh) pendiente: iteracion 2."
        )

    def reset(self) -> None:
        self._counter.reset()
