"""Pruebas del bus de eventos (Observer) y del motor de decision."""

from __future__ import annotations

import threading
from concurrent.futures import wait

from src.core.engine import AccessDecisionPolicy
from src.core.event_bus import AccessEventObserver, DispatchMode, EventBus
from src.core.events import AccessEvent, AccessStatus
from src.core.subscribers import ArduinoObserver
from src.iot.serial_controller import SerialController
from src.iot.transports import MockSerialTransport
from src.vision.models import (
    BoundingBox,
    FaceDetection,
    LivenessResult,
    MatchResult,
    VisionResult,
)


class _Recorder(AccessEventObserver):
    def __init__(self, mode: DispatchMode) -> None:
        self.dispatch_mode = mode
        self.events: list[AccessEvent] = []
        self.thread_names: list[str] = []

    def on_access_event(self, event: AccessEvent) -> None:
        self.events.append(event)
        self.thread_names.append(threading.current_thread().name)


class _Broken(AccessEventObserver):
    dispatch_mode = DispatchMode.SYNC

    def on_access_event(self, event: AccessEvent) -> None:
        raise RuntimeError("boom")


def test_sync_and_async_dispatch(event_bus: EventBus) -> None:
    sync_obs = _Recorder(DispatchMode.SYNC)
    async_obs = _Recorder(DispatchMode.ASYNC)
    event_bus.subscribe(sync_obs)
    event_bus.subscribe(async_obs)

    futures = event_bus.publish(AccessEvent(status=AccessStatus.GRANTED))
    wait(futures, timeout=2)

    assert len(sync_obs.events) == 1
    assert len(async_obs.events) == 1
    assert sync_obs.thread_names[0] == threading.current_thread().name
    assert async_obs.thread_names[0].startswith("bioaccess-event")


def test_broken_observer_does_not_break_others(event_bus: EventBus) -> None:
    recorder = _Recorder(DispatchMode.SYNC)
    event_bus.subscribe(_Broken())
    event_bus.subscribe(recorder)
    event_bus.publish(AccessEvent(status=AccessStatus.DENIED))
    assert len(recorder.events) == 1


def test_unsubscribe(event_bus: EventBus) -> None:
    recorder = _Recorder(DispatchMode.SYNC)
    event_bus.subscribe(recorder)
    event_bus.unsubscribe(recorder)
    event_bus.publish(AccessEvent(status=AccessStatus.DENIED))
    assert recorder.events == []


def test_arduino_observer_maps_status(
    event_bus: EventBus,
    serial_controller: SerialController,
    mock_transport: MockSerialTransport,
) -> None:
    event_bus.subscribe(ArduinoObserver(serial_controller))
    event_bus.publish(
        AccessEvent(status=AccessStatus.GRANTED, full_name="Angel Salazar")
    )
    event_bus.publish(AccessEvent(status=AccessStatus.SPOOF_DETECTED))
    assert mock_transport.sent_frames == [
        b"G:Hola Angel\n",
        b"F:Fraude detectado\n",
    ]


# ----------------------------------------------------------------------
# Politica de decision (minimizar falsos positivos)
# ----------------------------------------------------------------------
_FACE = FaceDetection(box=BoundingBox(0, 0, 100, 100))
_LIVE = LivenessResult(is_live=True, score=1.0, strategy="test")


def test_policy_ignores_frames_without_face() -> None:
    assert AccessDecisionPolicy().decide(VisionResult(face=None)) is None


def test_policy_waits_for_conclusive_liveness() -> None:
    pending = LivenessResult(
        is_live=False, score=0.0, strategy="t", is_conclusive=False
    )
    result = VisionResult(face=_FACE, liveness=pending)
    assert AccessDecisionPolicy().decide(result) is None


def test_policy_flags_spoof() -> None:
    fake = LivenessResult(is_live=False, score=0.1, strategy="t")
    event = AccessDecisionPolicy().decide(
        VisionResult(face=_FACE, liveness=fake)
    )
    assert event is not None and event.status is AccessStatus.SPOOF_DETECTED


def test_policy_denies_without_match() -> None:
    event = AccessDecisionPolicy().decide(
        VisionResult(face=_FACE, liveness=_LIVE)
    )
    assert event is not None and event.status is AccessStatus.DENIED


def test_policy_grants_on_match() -> None:
    match = MatchResult(
        is_match=True, similarity=0.98, user_id="u1", full_name="Ana"
    )
    event = AccessDecisionPolicy().decide(
        VisionResult(face=_FACE, liveness=_LIVE, match=match)
    )
    assert event is not None and event.is_granted
    assert event.user_id == "u1"
