"""Normalización de rutas del juego.

El motor y Windows no distinguen mayúsculas. Las referencias dentro del attrib
usan `/` y a veces un prefijo `Data:`; los SGA usan `\\`. Para comparar, todo
pasa a una ruta normalizada: minúsculas, `/`, sin prefijo de unidad y sin `/`
al inicio ni al final. El nombre original se guarda aparte (Entry.original)
para mostrarlo y para escribir.
"""

from __future__ import annotations

import re

_DRIVE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]+:")
_SEPS = re.compile(r"[\\/]+")


def normalize(path: str) -> str:
    """Devuelve la ruta normalizada.

    >>> normalize("Data:Art\\\\EBPS//Races/Chaos/Troops/Chaos_Lieutenant.WHM")
    'art/ebps/races/chaos/troops/chaos_lieutenant.whm'

    Quita un prefijo de unidad del motor de dos o más caracteres (`data:`,
    `DATA:`). Una letra de unidad de Windows (`C:`) no se toca: esta función es
    para rutas del juego, no para rutas de disco. Las partes `.` se eliminan;
    `..` se rechaza, porque una ruta del juego nunca sale de su raíz.
    """
    p = path.strip()
    p = _DRIVE.sub("", p, count=1)
    parts = [s for s in _SEPS.split(p) if s and s != "."]
    if any(s == ".." for s in parts):
        raise ValueError(f"Ruta no válida (contiene '..'): {path!r}")
    return "/".join(parts).lower()


def join(*parts: str) -> str:
    """Une partes y normaliza el resultado."""
    return normalize("/".join(p for p in parts if p))


def parent(path: str) -> str:
    """Carpeta de una ruta normalizada ('' para la raíz)."""
    return path.rpartition("/")[0]


def name(path: str) -> str:
    """Último componente de una ruta normalizada."""
    return path.rpartition("/")[2]


def suffix(path: str) -> str:
    """Extensión en minúsculas con el punto ('.rgd'), o '' si no tiene."""
    n = name(path)
    i = n.rfind(".")
    return n[i:].lower() if i > 0 else ""
