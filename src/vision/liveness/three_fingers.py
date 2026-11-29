"""Vitalidad por gesto de 3 dedos (desafio-respuesta, MediaPipe Hands)."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import numpy as np

from src.vision.interfaces import LivenessStrategy
from src.vision.mediapipe_runtime import get_analyzer
from src.vision.models import FaceDetection, Frame, LivenessResult, Point
from src.vision.registry import liveness_registry

# (punta, PIP) de indice, medio, anular y menique en Hand Landmarks.
_FINGER_JOINTS: tuple[tuple[int, int], ...] = (
    (8, 6), (12, 10), (16, 14), (20, 18),
)
_THUMB_TIP, _THUMB_IP, _PINKY_MCP, _WRIST = 4, 3, 17, 0


def count_extended_fingers(hand: Sequence[Point]) -> int:
    """Cuenta dedos extendidos a partir de los 21 landmarks de una mano.

    Usa distancias (muneca -> punta vs. muneca -> PIP) en lugar de
    comparar ejes, asi funciona con la mano rotada. El pulgar se compara
    contra la base del menique.
    """
    if len(hand) != 21:
        raise ValueError("Se requieren 21 landmarks por mano.")
    p = np.asarray(hand, dtype=np.float64)
    count = 0
    for tip, pip in _FINGER_JOINTS:
        reach_tip = np.linalg.norm(p[tip] - p[_WRIST])
        reach_pip = np.linalg.norm(p[pip] - p[_WRIST])
        if reach_tip > reach_pip:
            count += 1
    thumb_tip = np.linalg.norm(p[_THUMB_TIP] - p[_PINKY_MCP])
    thumb_ip = np.linalg.norm(p[_THUMB_IP] - p[_PINKY_MCP])
    if thumb_tip > thumb_ip:
        count += 1
    return count


@liveness_registry.register("three_fingers")
class ThreeFingerGestureStrategy(LivenessStrategy):
    """Se activa ante ambiguedad: pide mostrar 3 dedos a la camara.

    Aprueba cuando se cuentan exactamente ``expected_fingers`` durante
    ``required_frames`` frames consecutivos; si pasa ``timeout_s`` sin
    lograrlo, el resultado es concluyente y negativo.
    """

    name = "three_fingers"

    def __init__(
        self,
        required_frames: int = 5,
        expected_fingers: int = 3,
        timeout_s: float = 6.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._required_frames = required_frames
        self._expected_fingers = expected_fingers
        self._timeout_s = timeout_s
        self._clock = clock
        self._started: float | None = None
        self._streak = 0

    def register_finger_count(self, fingers: int) -> LivenessResult:
        """Logica de decision desacoplada de MediaPipe (testeable)."""
        if fingers == self._expected_fingers:
            self._streak += 1
        else:
            self._streak = 0
        is_live = self._streak >= self._required_frames
        return LivenessResult(
            is_live=is_live,
            score=min(self._streak / self._required_frames, 1.0),
            strategy=self.name,
            reason=None if is_live else "Muestre 3 dedos",
            is_conclusive=is_live,
        )

    def evaluate(self, frame: Frame, face: FaceDetection) -> LivenessResult:
        now = self._clock()
        if self._started is None:
            self._started = now
        hands = get_analyzer().hands(frame)
        fingers = max(
            (count_extended_fingers(hand) for hand in hands), default=0
        )
        result = self.register_finger_count(fingers)
        if result.is_live or now - self._started < self._timeout_s:
            return result
        return LivenessResult(
            is_live=False,
            score=result.score,
            strategy=self.name,
            reason="Gesto de 3 dedos no verificado",
            is_conclusive=True,
        )

    def reset(self) -> None:
        self._streak = 0
        self._started = None
