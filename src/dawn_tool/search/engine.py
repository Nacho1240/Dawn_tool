"""Búsqueda en todo el mod: rutas, campos y valores de RGD, y textos.

Responde preguntas como "¿qué unidades usan esta arma?" (buscar el nombre del
arma entre los valores de texto de los RGD) o "¿dónde aparece este valor?"
(buscar un número). Busca en la versión que gana de cada archivo.

Los RGD se recorren con formats.rgd.scan (sin armar el árbol) y, si son
muchos, en varios procesos. Antes de recorrer un archivo se busca el texto en
sus bytes y, si no está, se salta: por eso la búsqueda no informa de archivos
dañados que no contienen el texto (eso es tarea de una revisión aparte).
"""

from __future__ import annotations

import fnmatch
import math
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Literal

from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_dict import RgdDictionary
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

TEXT_EXTS = (".lua", ".nil", ".scar", ".ai", ".txt", ".race", ".teamcolour")
HitKind = Literal["ruta", "campo", "valor", "texto"]
Progress = Callable[[int, int], None]


@dataclass(frozen=True)
class Query:
    text: str
    number: bool = False          # buscar un número (con tolerancia) en vez de texto
    paths: bool = True            # buscar en las rutas de los archivos
    fields: bool = True           # buscar en los nombres de campo de los RGD
    values: bool = True           # buscar en los valores de los RGD
    texts: bool = True            # buscar dentro de .lua, .ai, .scar...
    folder: str = ""              # limitar a una carpeta ('attrib/ebps')
    limit: int = 2000

    def needle(self) -> str:
        return _norm_text(self.text)


@dataclass(frozen=True)
class Hit:
    path: str            # ruta normalizada del archivo
    kind: HitKind
    field: str = ""      # campo legible ('combat_ext/hardpoints/hardpoint_01/...') o 'línea N'
    value: object = None
    type: int | None = None


@dataclass
class SearchResult:
    hits: list[Hit] = field(default_factory=list)
    files_scanned: int = 0
    truncated: bool = False
    errors: list[tuple[str, str]] = field(default_factory=list)
    seconds: float = 0.0


def _norm_text(s: str) -> str:
    return s.replace("\\", "/").lower()


def _num_match(v: float, target: float) -> bool:
    return math.isclose(v, target, rel_tol=1e-5, abs_tol=1e-6)


# ------------------------------------------------------------- trabajo por lote
# Funciones de módulo para que ProcessPoolExecutor las pueda enviar a otros procesos.

_W_NAMES: dict[int, str] = {}
_W_SGA: dict[str, object] = {}


def _init_worker(names: dict[int, str]) -> None:
    global _W_NAMES
    _W_NAMES = names


def _read_item(item: tuple[str, str, str]) -> bytes:
    kind, location, original = item
    if kind == "folder":
        with open(os.path.join(location, *original.split("/")), "rb") as fh:
            return fh.read()
    from dawn_tool.formats.sga import SgaArchive
    a = _W_SGA.get(location)
    if a is None:
        a = _W_SGA[location] = SgaArchive.open(location)
    f = a.find(original)  # type: ignore[attr-defined]
    if f is None:
        raise KeyError(original)
    return a.read(f)  # type: ignore[attr-defined]


def _label(path: tuple[int, ...], names: dict[int, str]) -> str:
    return "/".join(names.get(h) or f"0x{h:08x}" for h in path)


def _variants(needle: str) -> list[bytes]:
    """Formas en que el texto buscado puede estar en los bytes (ASCII y UTF-16, con / o \\)."""
    out = []
    for s in {needle, needle.replace("/", "\\")}:
        try:
            out.append(s.encode("latin-1"))
        except UnicodeEncodeError:
            pass
        out.append(s.encode("utf-16-le"))
    return out


def _may_contain(data: bytes, q: Query, field_hits: frozenset[int]) -> bool:
    """Filtro rápido: ¿puede este archivo tener un resultado? Evita recorrer la mayoría."""
    if q.number or len(field_hits) > 64:
        return True
    if any(h.to_bytes(4, "little") in data for h in field_hits):
        return True
    low = data.lower()
    return any(v in low for v in _variants(q.needle()))


_FIELD_CACHE: dict[tuple[str, int], frozenset[int]] = {}


def _field_hits(q: Query, names: dict[int, str]) -> frozenset[int]:
    """Hashes de los campos cuyo nombre contiene el texto. Se calcula una vez por búsqueda."""
    if not q.fields or q.number:
        return frozenset()
    needle = q.needle()
    key = (needle, id(names))
    hit = _FIELD_CACHE.get(key)
    if hit is None:
        found = {h for h, n in names.items() if needle in n.lower()}
        if needle.startswith("0x"):
            try:
                found.add(int(needle, 16))  # buscar un hash sin nombre
            except ValueError:
                pass
        hit = _FIELD_CACHE[key] = frozenset(found)
        if len(_FIELD_CACHE) > 64:
            _FIELD_CACHE.clear()
            _FIELD_CACHE[key] = hit
    return hit


def _scan_rgd(data: bytes, q: Query, names: dict[int, str]) -> list[Hit]:
    out: list[Hit] = []
    needle = q.needle()
    target = None
    if q.number:
        target = float(q.text.replace(",", "."))
    field_hits = _field_hits(q, names)
    check_fields = bool(field_hits)
    if not q.values and not check_fields:
        return out
    if not _may_contain(data, q, field_hits):
        return out
    for path, t, v in scan(body_of(data)):
        if check_fields and not field_hits.isdisjoint(path):
            out.append(Hit("", "campo", _label(path, names), v, t))
            continue
        if not q.values:
            continue
        if q.number:
            if isinstance(v, float) and not isinstance(v, bool) and _num_match(v, target):  # type: ignore[arg-type]
                out.append(Hit("", "valor", _label(path, names), v, t))
        elif isinstance(v, str) and needle in _norm_text(v):
            out.append(Hit("", "valor", _label(path, names), v, t))
    return out


def _scan_text(data: bytes, q: Query) -> list[Hit]:
    needle = q.needle()
    out: list[Hit] = []
    if not _may_contain(data, q, frozenset()):
        return out
    for n, line in enumerate(data.decode("latin-1").splitlines(), 1):
        if needle in _norm_text(line):
            out.append(Hit("", "texto", f"línea {n}", line.strip()[:300]))
    return out


def _scan_one(path: str, read: Callable[[], bytes], q: Query, names: dict[int, str],
              hits: list[Hit], errors: list[tuple[str, str]]) -> None:
    try:
        data = read()
        found = _scan_rgd(data, q, names) if path.endswith(".rgd") else _scan_text(data, q)
    except Exception as e:  # un archivo dañado no corta la búsqueda
        errors.append((path, f"{type(e).__name__}: {e}"))
        return
    hits.extend(Hit(path, h.kind, h.field, h.value, h.type) for h in found)


def _job(batch: list[tuple[str, tuple[str, str, str]]], q: Query) -> tuple[list[Hit], list[tuple[str, str]]]:
    """Lote para otro proceso: lee los archivos por su ubicación en disco."""
    hits: list[Hit] = []
    errors: list[tuple[str, str]] = []
    for path, item in batch:
        _scan_one(path, lambda item=item: _read_item(item), q, _W_NAMES, hits, errors)
    return hits, errors


# --------------------------------------------------------------------- búsqueda

def search(index: Index, query: Query, dictionary: RgdDictionary | None = None, *,
           workers: int | None = None, progress: Progress | None = None) -> SearchResult:
    t0 = time.perf_counter()
    res = SearchResult()
    if not query.text.strip():
        return res
    if query.number:
        float(query.text.replace(",", "."))  # ValueError temprano si no es número
    names = dict(dictionary.items()) if dictionary else {}
    folder = vpaths.normalize(query.folder)
    pre = folder + "/" if folder else ""
    needle = query.needle()
    pattern = any(c in query.text for c in "*?[")

    # 1. Rutas
    todas = [p for p in index.paths() if p.startswith(pre)]
    if query.paths and not query.number:
        for p in todas:
            if (fnmatch.fnmatchcase(p, vpaths.normalize(query.text)) if pattern else needle in p):
                res.hits.append(Hit(p, "ruta"))

    # 2. Contenido
    want_rgd = query.fields or query.values
    items: list[tuple[str, tuple[str, str, str]]] = []
    for p in todas:
        is_rgd = p.endswith(".rgd")
        if (is_rgd and want_rgd) or (query.texts and not query.number and p.endswith(TEXT_EXTS)):
            e = index.winner(p)
            items.append((p, (e.source.kind, str(e.source.location), e.original)))
    res.files_scanned = len(items)
    if items and not pattern:
        workers = workers if workers is not None else min(8, os.cpu_count() or 1)
        batches = [items[i:i + 250] for i in range(0, len(items), 250)]
        hecho = 0
        # Con el filtro previo, buscar texto en un solo proceso tarda lo mismo que repartirlo
        # (1,9 s contra 1,5 s en 2301 RGD) y se ahorra crear procesos. Los números no se
        # pueden filtrar por bytes: ahí sí conviene repartir.
        if workers <= 1 or len(items) < 500 or (not query.number and len(items) < 20000):
            # En este proceso: se lee con el índice, que ya tiene los SGA abiertos.
            for n, (p, _item) in enumerate(items, 1):
                e = index.winner(p)
                _scan_one(p, e.read, query, names, res.hits, res.errors)
                if progress and (n % 250 == 0 or n == len(items)):
                    progress(n, len(items))
        else:
            with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(names,)) as ex:
                futs = {ex.submit(_job, b, query): len(b) for b in batches}
                for fut in as_completed(futs):
                    h, err = fut.result()
                    res.hits.extend(h)
                    res.errors.extend(err)
                    hecho += futs[fut]
                    if progress:
                        progress(hecho, len(items))

    orden = {"ruta": 0, "campo": 1, "valor": 2, "texto": 3}
    res.hits.sort(key=lambda h: (h.path, orden[h.kind], h.field))
    if len(res.hits) > query.limit:
        res.hits = res.hits[:query.limit]
        res.truncated = True
    res.seconds = time.perf_counter() - t0
    return res
