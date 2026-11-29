"""Acceso perezoso y compartido a MediaPipe (Tasks API) y a los modelos.

Se usa la *Tasks API* (``mediapipe.tasks``) porque la API legacy
``mp.solutions`` fue retirada en las versiones recientes. Los modelos
(``.tflite`` / ``.task`` / ``.onnx``) viven en ``models/`` y se bajan una
sola vez con ``python scripts/download_models.py``.

El :class:`MediaPipeAnalyzer` guarda en cache el resultado del ultimo
frame: la vitalidad (parpadeo), el encoder y el gesto de manos comparten
una sola inferencia de Face Landmarker por frame (latencia minima).
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np

from src.vision.models import Frame

MODELS_DIR: Path = Path(__file__).resolve().parents[2] / "models"

FACE_DETECTOR_MODEL = "blaze_face_short_range.tflite"
FACE_LANDMARKER_MODEL = "face_landmarker.task"
HAND_LANDMARKER_MODEL = "hand_landmarker.task"
SFACE_MODEL = "face_recognition_sface_2021dec.onnx"

# Indices de Face Mesh (orden p1..p6 del EAR: esquina externa, 2 puntos
# superiores, esquina interna, 2 puntos inferiores). "Derecho" e
# "izquierdo" se refieren al sujeto (el derecho aparece a la izquierda
# de la imagen sin espejar).
RIGHT_EYE_IDX: tuple[int, ...] = (33, 160, 158, 133, 153, 144)
LEFT_EYE_IDX: tuple[int, ...] = (362, 385, 387, 263, 373, 380)
RIGHT_EYE_CORNERS: tuple[int, int] = (33, 133)
LEFT_EYE_CORNERS: tuple[int, int] = (362, 263)
NOSE_TIP_IDX = 1
RIGHT_MOUTH_IDX = 61
LEFT_MOUTH_IDX = 291


class ModelNotFoundError(FileNotFoundError):
    """Falta un archivo de modelo en ``models/``."""


def model_path(filename: str, models_dir: str | Path | None = None) -> str:
    """Devuelve la ruta del modelo o explica como descargarlo."""
    path = Path(models_dir or MODELS_DIR) / filename
    if not path.is_file():
        raise ModelNotFoundError(
            f"Falta el modelo '{path}'. "
            "Ejecute: python scripts/download_models.py"
        )
    return str(path)


def to_mp_image(frame: Frame) -> Any:
    """Convierte un frame BGR de OpenCV en ``mediapipe.Image`` (RGB)."""
    import cv2
    import mediapipe as mp

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)


class MediaPipeAnalyzer:
    """Face Landmarker + Hand Landmarker con cache por frame."""

    def __init__(self, models_dir: str | Path | None = None) -> None:
        self._models_dir = models_dir
        self._face_landmarker: Any = None
        self._hand_landmarker: Any = None
        self._frame: Frame | None = None
        self._image: Any = None
        self._mesh: np.ndarray | None = None
        self._mesh_ready = False
        self._hands: list[np.ndarray] = []
        self._hands_ready = False

    # ------------------------------------------------------------------
    # Construccion perezosa de los modelos
    # ------------------------------------------------------------------
    def _build(self, task_cls: Any, options_cls: Any, filename: str,
               **options: Any) -> Any:
        from mediapipe.tasks import python as mp_python

        base = mp_python.BaseOptions(
            model_asset_path=model_path(filename, self._models_dir)
        )
        return task_cls.create_from_options(
            options_cls(base_options=base, **options)
        )

    def _get_face_landmarker(self) -> Any:
        if self._face_landmarker is None:
            from mediapipe.tasks.python import vision

            self._face_landmarker = self._build(
                vision.FaceLandmarker,
                vision.FaceLandmarkerOptions,
                FACE_LANDMARKER_MODEL,
                num_faces=1,
            )
        return self._face_landmarker

    def _get_hand_landmarker(self) -> Any:
        if self._hand_landmarker is None:
            from mediapipe.tasks.python import vision

            self._hand_landmarker = self._build(
                vision.HandLandmarker,
                vision.HandLandmarkerOptions,
                HAND_LANDMARKER_MODEL,
                num_hands=2,
            )
        return self._hand_landmarker

    # ------------------------------------------------------------------
    # Cache por frame
    # ------------------------------------------------------------------
    def _select(self, frame: Frame) -> Any:
        if frame is not self._frame:
            self._frame = frame
            self._image = to_mp_image(frame)
            self._mesh, self._mesh_ready = None, False
            self._hands, self._hands_ready = [], False
        return self._image

    @staticmethod
    def _to_pixels(points: Any, frame: Frame) -> np.ndarray:
        height, width = frame.shape[:2]
        return np.array(
            [(p.x * width, p.y * height) for p in points],
            dtype=np.float32,
        )

    def face_mesh(self, frame: Frame) -> np.ndarray | None:
        """Landmarks del rostro en pixeles, forma ``(N, 2)`` o ``None``."""
        image = self._select(frame)
        if not self._mesh_ready:
            result = self._get_face_landmarker().detect(image)
            if result.face_landmarks:
                self._mesh = self._to_pixels(result.face_landmarks[0], frame)
            self._mesh_ready = True
        return self._mesh

    def hands(self, frame: Frame) -> list[np.ndarray]:
        """Landmarks (21, 2) en pixeles de cada mano detectada."""
        image = self._select(frame)
        if not self._hands_ready:
            result = self._get_hand_landmarker().detect(image)
            self._hands = [
                self._to_pixels(hand, frame)
                for hand in result.hand_landmarks
            ]
            self._hands_ready = True
        return self._hands

    def close(self) -> None:
        for task in (self._face_landmarker, self._hand_landmarker):
            if task is not None:
                task.close()
        self._face_landmarker = self._hand_landmarker = None
        self._frame = self._image = None


_analyzer: MediaPipeAnalyzer | None = None
_analyzer_lock = threading.Lock()


def get_analyzer(
    models_dir: str | Path | None = None,
) -> MediaPipeAnalyzer:
    """Instancia compartida (una inferencia de landmarks por frame)."""
    global _analyzer
    with _analyzer_lock:
        if _analyzer is None:
            _analyzer = MediaPipeAnalyzer(models_dir)
        return _analyzer


def release_analyzer() -> None:
    """Libera los modelos nativos compartidos."""
    global _analyzer
    with _analyzer_lock:
        if _analyzer is not None:
            _analyzer.close()
            _analyzer = None
