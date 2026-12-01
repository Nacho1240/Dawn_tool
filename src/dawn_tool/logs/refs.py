"""Quién usa algo: IDs de texto (`$12345`) o nombres, buscados en los bytes de los archivos del mod.

Más rápido que search.search para muchos IDs a la vez: una sola pasada por
los archivos con una expresión regular. En 3rd Generation, los 6623 RGD que
ganan se recorren en unos 2 s. Los .lua, .sgb y .ter no se recorren por
defecto: son decenas de miles y la pasada sube a más de 3 minutos.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Callable, Iterable

from dawn_tool.index.indexer import Index

REF_EXTS = (".rgd", ".ai", ".scar", ".nis", ".race", ".teamcolour")
_UCS_ASCII = re.compile(rb"\$([0-9]{1,10})")
_UCS_WIDE = re.compile(rb"\$\x00((?:[0-9]\x00){1,10})")

Progress = Callable[[str, int, int], None]


def _files(index: Index, exts: tuple[str, ...]) -> list[str]:
    return [p for p in index.paths() if p.endswith(exts)]


def find_ucs_refs(index: Index, ids: Iterable[int] | None, *, exts: tuple[str, ...] = REF_EXTS,
                  progress: Progress | None = None) -> dict[int, list[str]]:
    """Para cada ID, los archivos (versión que gana) que lo nombran como `$ID` (ASCII o UTF-16).
    Con `ids=None`, todos los IDs que aparezcan."""
    want = None if ids is None else {str(i) for i in ids}
    out: dict[int, set[str]] = defaultdict(set)
    if want is not None and not want:
        return {}
    files = _files(index, exts)
    for n, p in enumerate(files, 1):
        try:
            data = index.winner(p).read()
        except Exception:  # un archivo que no se puede leer no corta la pasada
            continue
        if b"$" not in data:
            continue
        for m in _UCS_WIDE.finditer(data):
            s = m.group(1)[::2].decode("ascii")
            if want is None or s in want:
                out[int(s)].add(p)
        for m in _UCS_ASCII.finditer(data):
            s = m.group(1).decode("ascii")
            if want is None or s in want:
                out[int(s)].add(p)
        if progress and (n % 500 == 0 or n == len(files)):
            progress("buscando quién usa cada texto", n, len(files))
    return {k: sorted(v) for k, v in out.items()}


def find_word(index: Index, word: str, *, exts: tuple[str, ...] = REF_EXTS) -> list[str]:
    """Archivos que contienen la palabra (sin distinguir mayúsculas, ASCII o UTF-16)."""
    w = word.lower()
    variants = [w.encode("latin-1", "ignore"), w.encode("utf-16-le")]
    out = []
    for p in _files(index, exts):
        try:
            data = index.winner(p).read().lower()
        except Exception:
            continue
        if any(v in data for v in variants):
            out.append(p)
    return out
