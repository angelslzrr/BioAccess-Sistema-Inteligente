"""Ventana OpenCV: recuadro facial, estado y latencia en pantalla.

Estados mostrados: Scanning / Granted / Denied / Spoof. Los estados
finales se mantienen ``hold_seconds`` para que sean legibles.
"""

from __future__ import annotations

import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from src.core.engine import FrameReport
from src.core.events import AccessEvent, AccessStatus
from src.vision.models import Frame

WINDOW_NAME = "BioAccess - Camera test (q / ESC para salir)"
LATENCY_BUDGET_MS = 1000.0  # meta del SPEC

# Colores BGR
_COLORS: dict[AccessStatus, tuple[int, int, int]] = {
    AccessStatus.SCANNING: (255, 170, 0),
    AccessStatus.GRANTED: (0, 200, 0),
    AccessStatus.DENIED: (0, 0, 230),
    AccessStatus.SPOOF_DETECTED: (0, 140, 255),
}
_LABELS: dict[AccessStatus, str] = {
    AccessStatus.SCANNING: "SCANNING",
    AccessStatus.GRANTED: "GRANTED",
    AccessStatus.DENIED: "DENIED",
    AccessStatus.SPOOF_DETECTED: "SPOOF",
}
_WHITE = (255, 255, 255)
_RED = (0, 0, 255)


def to_ascii(text: str) -> str:
    """``cv2.putText`` no dibuja acentos: se transliteran a ASCII."""
    normalized = unicodedata.normalize("NFKD", text)
    return normalized.encode("ascii", "ignore").decode("ascii")


@dataclass(frozen=True, slots=True)
class DisplayState:
    status: AccessStatus
    detail: str

    @property
    def label(self) -> str:
        return _LABELS[self.status]

    @property
    def color(self) -> tuple[int, int, int]:
        return _COLORS[self.status]


class StatusTracker:
    """Convierte reportes por frame en un estado estable para mostrar."""

    def __init__(
        self,
        hold_seconds: float = 2.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._hold_seconds = hold_seconds
        self._clock = clock
        self._held: AccessEvent | None = None
        self._held_at = 0.0

    def update(self, report: FrameReport) -> DisplayState:
        now = self._clock()
        if report.event is not None:
            self._held, self._held_at = report.event, now
        if self._held and now - self._held_at < self._hold_seconds:
            return DisplayState(self._held.status, self._describe(self._held))
        return DisplayState(AccessStatus.SCANNING, self._scan_hint(report))

    @staticmethod
    def _describe(event: AccessEvent) -> str:
        parts: list[str] = []
        if event.full_name:
            parts.append(event.full_name)
        if event.similarity is not None:
            parts.append(f"sim {event.similarity:.2f}")
        if event.reason:
            parts.append(event.reason)
        return to_ascii(" | ".join(parts))

    @staticmethod
    def _scan_hint(report: FrameReport) -> str:
        if not report.result.has_face:
            return "No face"
        liveness = report.result.liveness
        if liveness is not None and liveness.reason:
            return to_ascii(liveness.reason)
        return "Verifying"


class CameraPreview:
    """Callback para ``AccessEngine.run``: dibuja y atiende el teclado."""

    def __init__(self, tracker: StatusTracker | None = None) -> None:
        import cv2  # import diferido

        self._cv2 = cv2
        self._tracker = tracker or StatusTracker()
        self._last_tick = time.perf_counter()
        self._fps = 0.0

    def __call__(self, frame: Frame, report: FrameReport) -> bool:
        """Devuelve ``True`` si el usuario pidio salir."""
        cv2 = self._cv2
        self._update_fps()
        state = self._tracker.update(report)
        self._draw(frame, report, state)
        cv2.imshow(WINDOW_NAME, frame)
        key = cv2.waitKey(1) & 0xFF
        closed = cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1
        return key in (27, ord("q")) or closed

    def close(self) -> None:
        self._cv2.destroyAllWindows()

    def _update_fps(self) -> None:
        now = time.perf_counter()
        elapsed = max(now - self._last_tick, 1e-6)
        self._last_tick = now
        instant = 1.0 / elapsed
        self._fps = instant if self._fps == 0 else (
            0.9 * self._fps + 0.1 * instant
        )

    def _draw(
        self,
        frame: Frame,
        report: FrameReport,
        state: DisplayState,
    ) -> None:
        cv2 = self._cv2
        face = report.result.face
        if face is not None:
            box = face.box
            cv2.rectangle(
                frame,
                (box.x, box.y),
                (box.x + box.width, box.y + box.height),
                state.color,
                2,
            )
        width = frame.shape[1]
        cv2.rectangle(frame, (0, 0), (width, 62), (30, 30, 30), -1)
        cv2.putText(
            frame, state.label, (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.9, state.color, 2,
        )
        cv2.putText(
            frame, state.detail[:60], (10, 54),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, _WHITE, 1,
        )
        slow = report.latency_ms > LATENCY_BUDGET_MS
        cv2.putText(
            frame, f"{report.latency_ms:.0f} ms", (width - 130, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.7, _RED if slow else _WHITE, 2,
        )
        cv2.putText(
            frame, f"{self._fps:.0f} FPS", (width - 130, 54),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, _WHITE, 1,
        )
