"""Implementacion thread-safe del patron Singleton mediante metaclase.

Se usa para recursos que NO deben duplicarse en el proceso:

* Puerto serial USB del Arduino (abrirlo dos veces bloquea el COM).
* Cliente de MongoDB (mantiene su propio pool de conexiones).
"""

from __future__ import annotations

import threading
from typing import Any, ClassVar


class SingletonMeta(type):
    """Metaclase que garantiza una unica instancia por clase.

    Usa *double-checked locking* para ser segura frente a hilos (la
    camara, el bus de eventos y la API pueden ejecutarse en hilos
    distintos). Se emplea ``RLock`` para permitir que el constructor de
    un Singleton instancie a otro Singleton sin interbloqueo.
    """

    _instances: ClassVar[dict[type, Any]] = {}
    _lock: ClassVar[threading.RLock] = threading.RLock()

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        if cls not in SingletonMeta._instances:
            with SingletonMeta._lock:
                if cls not in SingletonMeta._instances:
                    instance = super().__call__(*args, **kwargs)
                    SingletonMeta._instances[cls] = instance
        return SingletonMeta._instances[cls]

    def has_instance(cls) -> bool:
        """Indica si la clase ya fue instanciada."""
        return cls in SingletonMeta._instances

    def reset_instance(cls) -> None:
        """Elimina la instancia registrada (uso exclusivo en pruebas)."""
        with SingletonMeta._lock:
            SingletonMeta._instances.pop(cls, None)
