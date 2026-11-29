"""Embeddings faciales ligeros con SFace (OpenCV) + alineacion Face Mesh.

SFace (``cv2.FaceRecognizerSF``) es una red MobileNet-like de ~37 MB que
produce vectores de 128 dimensiones y corre en CPU sin dependencias extra
(no requiere dlib ni compilar C++). Los 5 puntos de alineacion se derivan
de Face Mesh (ojos, nariz y comisuras de la boca).

Flujo: landmarks -> alineacion 112x112 -> normalizacion de iluminacion
(CLAHE sobre el canal L) -> embedding L2-normalizado.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from src.vision.interfaces import EncodingError, FaceEncoderStrategy
from src.vision.mediapipe_runtime import (
    LEFT_EYE_CORNERS,
    LEFT_MOUTH_IDX,
    NOSE_TIP_IDX,
    RIGHT_EYE_CORNERS,
    RIGHT_MOUTH_IDX,
    SFACE_MODEL,
    get_analyzer,
    model_path,
)
from src.vision.models import Embedding, FaceDetection, Frame
from src.vision.registry import encoder_registry

EMBEDDING_SIZE = 128


@encoder_registry.register("sface")
class SFaceEncoder(FaceEncoderStrategy):
    """Encoder SFace de 128 dimensiones, optimizado para CPU."""

    name = "sface"

    def __init__(self, models_dir: str | Path | None = None) -> None:
        import cv2  # import diferido

        self._cv2: Any = cv2
        self._models_dir = models_dir
        factory = getattr(cv2, "FaceRecognizerSF_create", None)
        if factory is None:
            factory = cv2.FaceRecognizerSF.create
        self._recognizer = factory(model_path(SFACE_MODEL, models_dir), "")
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))

    @property
    def embedding_size(self) -> int:
        return EMBEDDING_SIZE

    def encode(self, frame: Frame, face: FaceDetection) -> Embedding:
        mesh = get_analyzer(self._models_dir).face_mesh(frame)
        if mesh is None:
            raise EncodingError("Sin landmarks faciales para alinear.")
        if not self._mesh_inside_box(mesh, face):
            raise EncodingError("Landmarks de otro rostro.")

        aligned = self._recognizer.alignCrop(frame, self._face_row(mesh))
        aligned = self._normalize_illumination(aligned)
        vector = np.asarray(
            self._recognizer.feature(aligned), dtype=np.float32
        ).ravel()
        norm = float(np.linalg.norm(vector))
        if vector.size != EMBEDDING_SIZE or norm == 0.0:
            raise EncodingError("Embedding invalido.")
        return (vector / norm).astype(np.float32)

    # ------------------------------------------------------------------
    @staticmethod
    def _mesh_inside_box(mesh: np.ndarray, face: FaceDetection) -> bool:
        cx, cy = mesh.mean(axis=0)
        box = face.box
        margin_x, margin_y = box.width * 0.25, box.height * 0.25
        return bool(
            box.x - margin_x <= cx <= box.x + box.width + margin_x
            and box.y - margin_y <= cy <= box.y + box.height + margin_y
        )

    @staticmethod
    def _face_row(mesh: np.ndarray) -> np.ndarray:
        """Fila de 15 valores que espera ``alignCrop`` (formato YuNet)."""
        right_eye = mesh[list(RIGHT_EYE_CORNERS)].mean(axis=0)
        left_eye = mesh[list(LEFT_EYE_CORNERS)].mean(axis=0)
        x0, y0 = mesh.min(axis=0)
        x1, y1 = mesh.max(axis=0)
        row = np.array(
            [
                x0, y0, x1 - x0, y1 - y0,
                *right_eye, *left_eye,
                *mesh[NOSE_TIP_IDX],
                *mesh[RIGHT_MOUTH_IDX],
                *mesh[LEFT_MOUTH_IDX],
                1.0,
            ],
            dtype=np.float32,
        )
        return row.reshape(1, 15)

    def _normalize_illumination(self, aligned: Frame) -> Frame:
        cv2 = self._cv2
        lab = cv2.cvtColor(aligned, cv2.COLOR_BGR2LAB)
        lab[:, :, 0] = self._clahe.apply(lab[:, :, 0])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    def close(self) -> None:
        """SFace no mantiene recursos que requieran cierre explicito."""
