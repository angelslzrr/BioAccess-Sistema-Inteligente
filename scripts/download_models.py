"""Descarga los modelos ligeros (CPU) a ``models/``. Ejecutar una vez.

    python scripts/download_models.py
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
_GOOGLE = "https://storage.googleapis.com/mediapipe-models"
MODELS: dict[str, str] = {
    "blaze_face_short_range.tflite": (
        f"{_GOOGLE}/face_detector/blaze_face_short_range/float16/1/"
        "blaze_face_short_range.tflite"
    ),
    "face_landmarker.task": (
        f"{_GOOGLE}/face_landmarker/face_landmarker/float16/1/"
        "face_landmarker.task"
    ),
    "hand_landmarker.task": (
        f"{_GOOGLE}/hand_landmarker/hand_landmarker/float16/1/"
        "hand_landmarker.task"
    ),
    "face_recognition_sface_2021dec.onnx": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_recognition_sface/face_recognition_sface_2021dec.onnx"
    ),
}


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for filename, url in MODELS.items():
        target = MODELS_DIR / filename
        if target.is_file():
            print(f"[ok]   {filename} (ya existe)")
            continue
        print(f"[down] {filename} ...")
        urllib.request.urlretrieve(url, target)
    print(f"Listo. Modelos en {MODELS_DIR}")


if __name__ == "__main__":
    main()
