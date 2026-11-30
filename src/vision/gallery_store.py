"""Galeria local de embeddings en JSON (sin fotos crudas, privacidad).

Sirve para probar con la camara sin depender de MongoDB. Cada usuario
puede tener varios embeddings (distintas poses / luces).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from src.vision.models import Embedding, GalleryEntry


class GalleryRepository(Protocol):
    def get_gallery(self) -> list[dict[str, Any]]: ...


class LocalGalleryStore:
    """Lee y escribe ``GalleryEntry`` en un archivo JSON."""

    def __init__(self, path: str | Path = "data/gallery.json") -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> list[GalleryEntry]:
        if not self._path.is_file():
            return []
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        return [
            GalleryEntry(
                user_id=item["user_id"],
                full_name=item["full_name"],
                embedding=np.asarray(item["embedding"], dtype=np.float32),
            )
            for item in raw
        ]

    def add_samples(
        self,
        user_id: str,
        full_name: str,
        embeddings: Sequence[Embedding],
    ) -> int:
        """Agrega embeddings de un usuario. Devuelve el total guardado."""
        entries = self.load()
        entries.extend(
            GalleryEntry(user_id, full_name, np.asarray(e, np.float32))
            for e in embeddings
        )
        self._save(entries)
        return len(entries)

    def _save(self, entries: Sequence[GalleryEntry]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = [
            {
                "user_id": e.user_id,
                "full_name": e.full_name,
                "embedding": [float(v) for v in e.embedding],
            }
            for e in entries
        ]
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )


class MongoGalleryStore:
    """Carga la galeria desde MongoDB (fuente principal del motor).

    Depende solo del metodo ``get_gallery`` del repositorio de usuarios
    (DIP), por lo que no importa ``pymongo`` directamente.
    """

    def __init__(self, repository: GalleryRepository) -> None:
        self._repository = repository

    def load(self) -> list[GalleryEntry]:
        entries: list[GalleryEntry] = []
        for user in self._repository.get_gallery():
            for vector in user.get("embeddings", []):
                entries.append(
                    GalleryEntry(
                        user_id=str(user["id"]),
                        full_name=str(user["full_name"]),
                        embedding=np.asarray(vector, dtype=np.float32),
                    )
                )
        return entries
