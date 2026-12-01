"""Caché en disco de lo que se extrae de cada archivo (B4).

Guarda, por archivo, el resultado de una extracción (por ejemplo los campos
de unidad de un ebps o las armas que nombra) con una clave que incluye su
origen, su ruta, su tamaño y su fecha de modificación. Si el archivo cambió,
la clave es otra y se vuelve a extraer: solo se relee lo cambiado.

Decisión (2026-11-30): no se guarda la lista de archivos del índice. Para
validarla hay que mirar la fecha de cada archivo igual (1,6 s para los 65.000
de 3rd Generation con el disco en caché del sistema), y el atajo de mirar solo
las carpetas no ve un archivo editado en su lugar. Lo que tardaba al abrir un
mod era leer los RGD (7,6 s para saber qué unidades usan cada arma); eso es
lo que se guarda.

Formato: un pickle por mod en %LOCALAPPDATA%\\DawnTool\\cache. Solo se cargan
archivos escritos por la propia herramienta. Si la versión del formato cambia
o el archivo está dañado, se empieza de cero.
"""

from __future__ import annotations

import os
import pickle
import threading
from pathlib import Path
from typing import Any, Callable

from dawn_tool import config
from dawn_tool.vfs.source import Entry

CACHE_VERSION = 4
Key = tuple[str, str, int, int]


def _sga_stamp(location: Path, memo: dict[str, int]) -> int:
    s = str(location)
    v = memo.get(s)
    if v is None:
        try:
            st = os.stat(location)
            v = st.st_mtime_ns ^ (st.st_size << 1)
        except OSError:
            v = 0
        memo[s] = v
    return v


class DerivedCache:
    """Resultados por archivo y por tipo de extracción (`kind`), con invalidación por tamaño y fecha."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._data: dict[str, dict[Key, Any]] = {}
        self._dirty = False
        self._lock = threading.Lock()
        self._sga: dict[str, int] = {}
        self.hits = 0
        self.misses = 0
        if path is not None and path.is_file():
            try:
                with open(path, "rb") as fh:
                    obj = pickle.load(fh)
                if isinstance(obj, dict) and obj.get("version") == CACHE_VERSION:
                    self._data = obj["data"]
            except Exception:  # dañada o de otra versión: se rehace
                self._data = {}

    @classmethod
    def for_mod(cls, mod: str) -> "DerivedCache":
        return cls(config.cache_dir() / f"derivados_{mod.lower()}.pickle")

    @classmethod
    def memory(cls) -> "DerivedCache":
        """Sin disco (para pruebas o para no dejar rastro)."""
        return cls(None)

    def key(self, entry: Entry) -> Key:
        src = entry.source
        stamp = entry.mtime_ns if entry.mtime_ns is not None else _sga_stamp(src.location, self._sga)
        return (str(src.location).lower(), entry.original, entry.size, stamp)

    def get(self, kind: str, entry: Entry, fn: Callable[[bytes], Any]) -> Any:
        """Valor guardado para el archivo, o fn(contenido) si cambió o no está."""
        k = self.key(entry)
        tabla = self._data.get(kind)
        if tabla is not None and k in tabla:
            self.hits += 1
            return tabla[k]
        self.misses += 1
        valor = fn(entry.read())
        with self._lock:
            self._data.setdefault(kind, {})[k] = valor
            self._dirty = True
        return valor

    def prune(self, kind: str, alive: set[Key]) -> None:
        """Quita las entradas de archivos que ya no están en el índice."""
        tabla = self._data.get(kind)
        if tabla:
            muertas = [k for k in tabla if k not in alive]
            for k in muertas:
                del tabla[k]
            self._dirty = self._dirty or bool(muertas)

    def save(self) -> None:
        if self.path is None or not self._dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with self._lock:
            with open(tmp, "wb") as fh:
                pickle.dump({"version": CACHE_VERSION, "data": self._data}, fh, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, self.path)
            self._dirty = False
