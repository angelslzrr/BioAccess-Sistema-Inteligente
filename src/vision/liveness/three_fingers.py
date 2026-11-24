"""Vitalidad por gesto de 3 dedos (desafio-respuesta, esqueleto)."""

from __future__ import annotations

from src.vision.interfaces import LivenessStrategy
from src.vision.models import FaceDetection, Frame, LivenessResult
from src.vision.registry import liveness_registry


@liveness_registry.register("three_fingers")
class ThreeFingerGestureStrategy(LivenessStrategy):
    """Se activa ante ambiguedad: pide mostrar 3 dedos a la camara.

    TODO(iteracion-2):
        * Usar ``mediapipe.solutions.hands`` (21 landmarks por mano).
        * Un dedo esta extendido si ``tip.y < pip.y`` (indice, medio,
          anular, menique) y, para el pulgar, comparando el eje x.
        * Aprobar cuando se cuenten exactamente 3 dedos durante
          ``required_frames`` frames consecutivos.
    """

    name = "three_fingers"

    def __init__(
        self,
        required_frames: int = 5,
        expected_fingers: int = 3,
    ) -> None:
        self._required_frames = required_frames
        self._expected_fingers = expected_fingers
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
        raise NotImplementedError(
            "Conteo de dedos con MediaPipe Hands pendiente: iteracion 2."
        )

    def reset(self) -> None:
        self._streak = 0
