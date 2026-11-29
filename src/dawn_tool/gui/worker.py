"""Tareas en segundo plano para que la ventana no se congele."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str, str)      # mensaje corto, traza
    progress = Signal(str, int, int)


class Task(QRunnable):
    """Ejecuta fn(progress) en otro hilo. `progress(texto, hechos, total)` es seguro de llamar."""

    def __init__(self, fn: Callable[[Callable[[str, int, int], None]], Any]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def run(self) -> None:
        try:
            result = self.fn(lambda t, a, b: self.signals.progress.emit(t, a, b))
        except Exception as e:  # se muestra en la ventana
            self.signals.failed.emit(f"{type(e).__name__}: {e}", traceback.format_exc())
        else:
            self.signals.done.emit(result)


def start(task: Task) -> Task:
    QThreadPool.globalInstance().start(task)
    return task
