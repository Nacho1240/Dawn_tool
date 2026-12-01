"""Vigila las carpetas del mod para recargar si algo cambia por fuera de Dawn Tool (B4).

QFileSystemWatcher no es recursivo: se vigila cada carpeta de `attrib` y de
`Locale` de los módulos que no son del juego (unas 165 en 3rd Generation),
que es de donde sale lo que se guarda en caché, y los .module. Los cambios de
arte no hace falta vigilarlos: se leen del disco cada vez que se piden.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from dawn_tool.index.resolver import ResolvedMod

GAME_MODULES = {"w40k", "wxp", "dxp2", "dxp3"}
MAX_DIRS = 2000


def watched_paths(resolved: ResolvedMod) -> list[str]:
    out: list[str] = []
    for m in resolved.modules:
        if m.name.lower() in GAME_MODULES:
            continue
        if m.source:
            out.append(m.source)  # el .module
        base = resolved.game_dir / (m.mod_folder or m.name)
        raices = [s.path / "attrib" for s in resolved.sources if s.module == m.name and s.kind == "folder"]
        raices.append(base / "Locale")
        raices.append(base)  # para ver si aparece una carpeta Data o Locale nueva
        for r in raices:
            if not r.is_dir():
                continue
            out.append(str(r))
            if r == base:
                continue
            for d, subs, _f in os.walk(r):
                out.extend(str(Path(d) / s) for s in subs)
                if len(out) > MAX_DIRS:
                    return out[:MAX_DIRS]
    return out


class ModWatcher(QObject):
    changed = Signal(str)   # una de las rutas que cambió

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._w = QFileSystemWatcher(self)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(1500)  # agrupa ráfagas de cambios
        self._ultimo = ""
        self._w.directoryChanged.connect(self._tocado)
        self._w.fileChanged.connect(self._tocado)
        self._t.timeout.connect(lambda: self.changed.emit(self._ultimo))

    def watch(self, resolved: ResolvedMod) -> int:
        self.clear()
        paths = watched_paths(resolved)
        if paths:
            self._w.addPaths(paths)
        return len(paths)

    def clear(self) -> None:
        self._t.stop()
        for lista in (self._w.directories(), self._w.files()):
            if lista:
                self._w.removePaths(lista)

    def _tocado(self, path: str) -> None:
        self._ultimo = path
        self._t.start()
