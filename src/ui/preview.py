"""Ventana OpenCV: recuadro facial, estado y latencia en pantalla.

Estados mostrados: escaneando / concedido / denegado / fraude. El HUD
es una barra semitransparente de alto contraste con texto grande, y
los estados finales se mantienen ``hold_seconds`` para ser legibles.
"""

from __future__ import annotations

import math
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
    AccessStatus.SCANNING: "ESCANEANDO",
    AccessStatus.GRANTED: "ACCESO CONCEDIDO",
    AccessStatus.DENIED: "ACCESO DENEGADO",
    AccessStatus.SPOOF_DETECTED: "FRAUDE DETECTADO",
}
_WHITE = (255, 255, 255)
_BLACK = (0, 0, 0)
_RED = (0, 0, 255)
_PANEL = (20, 20, 20)
_PANEL_ALPHA = 0.72


def to_ascii(text: str) -> str:
    """``cv2.putText`` no dibuja acentos: se transliteran a ASCII."""
    normalized = unicodedata.normalize("NFKD", text)
    return normalized.encode("ascii", "ignore").decode("ascii")


@dataclass(frozen=True, slots=True)
class DisplayState:
    status: AccessStatus
    detail: str
    headline: str | None = None
    """Titulo grande; por defecto la etiqueta del estado."""

    @property
    def label(self) -> str:
        return self.headline or _LABELS[self.status]

    @property
    def color(self) -> tuple[int, int, int]:
        return _COLORS[self.status]


class StatusTracker:
    """Convierte reportes por frame en un estado estable para mostrar."""

    def __init__(
        self,
        hold_seconds: float = 2.5,
        clock: Callable[[], float] = time.monotonic,
        granted_hold_seconds: float = 7.0,
    ) -> None:
        self._hold_seconds = hold_seconds
        self._granted_hold = granted_hold_seconds
        self._clock = clock
        self._held: AccessEvent | None = None
        self._held_at = 0.0

    def update(self, report: FrameReport) -> DisplayState:
        now = self._clock()
        if report.event is not None:
            self._held, self._held_at = report.event, now
        if self._held:
            hold = (
                self._granted_hold
                if self._held.is_granted
                else self._hold_seconds
            )
            elapsed = now - self._held_at
            if elapsed < hold:
                detail = self._describe(self._held)
                if self._held.is_granted:
                    detail = self._countdown(self._held, hold - elapsed)
                return DisplayState(self._held.status, detail)
        headline, detail = self._scan_hint(report)
        return DisplayState(AccessStatus.SCANNING, detail, headline)

    @staticmethod
    def _countdown(event: AccessEvent, remaining: float) -> str:
        name = to_ascii(event.full_name or "Bienvenido")
        seconds = max(math.ceil(remaining), 1)
        return f"{name} (esperando siguiente en {seconds}s)"

    @staticmethod
    def _describe(event: AccessEvent) -> str:
        parts: list[str] = []
        if event.full_name:
            parts.append(event.full_name)
        if event.similarity is not None:
            parts.append(f"similitud {event.similarity:.2f}")
        if event.reason:
            parts.append(event.reason)
        return to_ascii(" | ".join(parts))

    @staticmethod
    def _scan_hint(report: FrameReport) -> tuple[str, str]:
        """Devuelve (titulo grande, instruccion) para el usuario."""
        if not report.result.has_face:
            return "BUSCANDO ROSTRO", "Mire de frente a la camara"
        liveness = report.result.liveness
        reason = to_ascii(liveness.reason).lower() if (
            liveness is not None and liveness.reason
        ) else ""
        if "dedos" in reason:
            return "MUESTRE 3 DEDOS", "Levante la mano frente a la camara"
        if "parpadeo" in reason or "ojos" in reason:
            return "PARPADEE PARA VERIFICAR", "Mire a la camara y parpadee"
        return "VERIFICANDO...", "Mantenga la posicion"


class CameraPreview:
    """Callback para ``AccessEngine.run``: dibuja y atiende el teclado."""

    def __init__(
        self,
        tracker: StatusTracker | None = None,
        draw_banner: bool = True,
    ) -> None:
        import cv2  # import diferido

        self._cv2 = cv2
        self._tracker = tracker or StatusTracker()
        self._draw_banner_enabled = draw_banner
        self._last_tick = time.perf_counter()
        self._fps = 0.0

    def __call__(self, frame: Frame, report: FrameReport) -> bool:
        """Devuelve ``True`` si el usuario pidio salir."""
        cv2 = self._cv2
        self.annotate(frame, report)
        cv2.imshow(WINDOW_NAME, frame)
        key = cv2.waitKey(1) & 0xFF
        closed = cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1
        return key in (27, ord("q")) or closed

    def annotate(self, frame: Frame, report: FrameReport) -> DisplayState:
        """Dibuja el HUD sobre ``frame`` sin abrir ninguna ventana.

        Lo reutiliza el streaming MJPEG del dashboard.
        """
        self._update_fps()
        state = self._tracker.update(report)
        self._draw(frame, report, state)
        return state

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

    # ------------------------------------------------------------------
    # Dibujo
    # ------------------------------------------------------------------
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
                3,
            )
        if self._draw_banner_enabled:
            self._draw_banner(frame, state)
        self._draw_metrics(frame, report)

    def _panel(
        self, frame: Frame, y0: int, y1: int, accent: tuple[int, int, int]
    ) -> None:
        """Rectangulo oscuro semitransparente con franja de color."""
        cv2 = self._cv2
        width = frame.shape[1]
        region = frame[y0:y1, 0:width]
        overlay = region.copy()
        cv2.rectangle(overlay, (0, 0), (width, y1 - y0), _PANEL, -1)
        cv2.addWeighted(
            overlay, _PANEL_ALPHA, region, 1 - _PANEL_ALPHA, 0, region
        )
        cv2.rectangle(frame, (0, y0), (width, y0 + 6), accent, -1)

    def _banner_height(self, frame: Frame) -> int:
        return max(int(frame.shape[0] * 0.24), 100)

    def _draw_banner(self, frame: Frame, state: DisplayState) -> None:
        """Barra inferior: estado en grande + instruccion."""
        height, width = frame.shape[:2]
        banner = self._banner_height(frame)
        top = height - banner
        self._panel(frame, top, height, state.color)
        margin = int(width * 0.03)
        usable = width - 2 * margin
        self._text_fit(
            frame, state.label, margin, top + int(banner * 0.52),
            scale=1.9, thickness=4, color=state.color, max_width=usable,
        )
        if state.detail:
            self._text_fit(
                frame, state.detail, margin, top + int(banner * 0.88),
                scale=0.95, thickness=2, color=_WHITE, max_width=usable,
            )

    def _draw_metrics(self, frame: Frame, report: FrameReport) -> None:
        """Franja superior delgada: latencia y FPS legibles."""
        width = frame.shape[1]
        self._panel(frame, 0, 40, (90, 90, 90))
        slow = report.latency_ms > LATENCY_BUDGET_MS
        self._text_fit(
            frame, f"Latencia {report.latency_ms:.0f} ms", 12, 29,
            scale=0.75, thickness=2, color=_RED if slow else _WHITE,
            max_width=width // 2,
        )
        fps_text = f"{self._fps:.0f} FPS"
        size = self._cv2.getTextSize(
            fps_text, self._cv2.FONT_HERSHEY_SIMPLEX, 0.75, 2
        )[0]
        self._outlined(
            frame, fps_text, width - size[0] - 12, 29, 0.75, 2, _WHITE
        )

    def _text_fit(
        self,
        frame: Frame,
        text: str,
        x: int,
        y: int,
        scale: float,
        thickness: int,
        color: tuple[int, int, int],
        max_width: int,
    ) -> None:
        """Dibuja texto reduciendo la escala hasta que quepa."""
        cv2 = self._cv2
        font = cv2.FONT_HERSHEY_SIMPLEX
        text = to_ascii(text)
        while scale > 0.4:
            if cv2.getTextSize(text, font, scale, thickness)[0][0] <= (
                max_width
            ):
                break
            scale -= 0.05
        self._outlined(frame, text, x, y, scale, thickness, color)

    def _outlined(
        self,
        frame: Frame,
        text: str,
        x: int,
        y: int,
        scale: float,
        thickness: int,
        color: tuple[int, int, int],
    ) -> None:
        """Texto con contorno negro (legible sobre cualquier fondo)."""
        cv2 = self._cv2
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(
            frame, text, (x, y), font, scale, _BLACK,
            thickness + 3, cv2.LINE_AA,
        )
        cv2.putText(
            frame, text, (x, y), font, scale, color, thickness,
            cv2.LINE_AA,
        )
