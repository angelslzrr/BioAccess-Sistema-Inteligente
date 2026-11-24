"""Pruebas del patron Singleton."""

from __future__ import annotations

import threading

from src.core.singleton import SingletonMeta


class _Resource(metaclass=SingletonMeta):
    def __init__(self, value: int = 0) -> None:
        self.value = value


def test_returns_same_instance() -> None:
    first = _Resource(1)
    second = _Resource(2)
    assert first is second
    assert second.value == 1  # el segundo constructor se ignora


def test_reset_instance_creates_new_one() -> None:
    first = _Resource()
    _Resource.reset_instance()
    assert _Resource() is not first


def test_thread_safe_creation() -> None:
    instances: list[_Resource] = []
    barrier = threading.Barrier(10)

    def worker() -> None:
        barrier.wait()
        instances.append(_Resource())

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({id(i) for i in instances}) == 1
