"""Archivos dañados: chunky (modelos, texturas, eventos, sonidos, RGD…) que no se pueden leer.

En 3rd Generation hay 7 (docs/REFERENCIA.md, «Relic Chunky»): cinco `.rtx` de
las Sisters con los encabezados corridos un byte, un `.wtp` con un chunk de tipo
`0000` y un `.events` con un `FOLD` que se sale del archivo. El juego seguramente
no los carga o falla en silencio.

Se revisan solo los archivos de los módulos del mod (no los del juego base). El
resultado de cada archivo va a la caché derivada, así que la segunda revisión
solo lee lo que cambió.

**Eliminar** un archivo dañado solo es posible si está suelto en una carpeta (no
dentro de un `.sga`). Se hace con un plan (vista previa, respaldo y deshacer).
Al quitarlo, el juego usa la versión siguiente de esa ruta si hay una (por
ejemplo, la del juego base); si no hay, esa pieza queda sin el archivo, que
para el juego es lo mismo que no poder leerlo.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from dawn_tool.diff.conflicts import GAME_MODULES
from dawn_tool.formats.chunky import ChunkyFile
from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.indexer import Index
from dawn_tool.safety.transaction import ChangePlan

CHUNKY_EXTS = (".whm", ".whe", ".rsh", ".wtp", ".rtx", ".rgd", ".events", ".fda", ".sgb", ".sgm")
MAGIC = b"Relic Chunky"
DESCRIPCION = "Eliminar archivos dañados"
_KIND = "danado-2"   # subir el número si cambia chunky_error: la caché guarda su resultado
Progress = Callable[[str, int, int], None]


def chunky_error(data: bytes) -> str:
    """'' si el archivo se lee bien; si no, el motivo."""
    if not data:
        return "archivo vacío (0 bytes)"
    if not data.startswith(MAGIC):
        return f"no empieza con «Relic Chunky» (empieza con {data[:12]!r})"
    try:
        ChunkyFile.parse(data)
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return ""


@dataclass
class Damaged:
    path: str
    module: str
    error: str
    disk: Path | None          # archivo suelto (se puede eliminar); None si está dentro de un .sga
    fallback: str | None       # módulo cuya versión usará el juego si se elimina (None: ninguna)

    @property
    def removable(self) -> bool:
        return self.disk is not None


def scan(index: Index, cache: DerivedCache | None = None, progress: Progress | None = None, *,
         include_game: bool = False) -> list[Damaged]:
    cache = cache or DerivedCache.memory()
    paths = [p for p in index.paths() if p.endswith(CHUNKY_EXTS)]
    out: list[Damaged] = []
    vivos = set()
    for n, p in enumerate(paths, 1):
        versiones = index.versions(p)
        e = versiones[0]
        if not include_game and e.source.module.lower() in GAME_MODULES:
            continue
        vivos.add(cache.key(e))
        try:
            err = cache.get(_KIND, e, chunky_error)
        except Exception as ex:   # no se pudo ni leer
            err = f"no se pudo leer: {type(ex).__name__}: {ex}"
        if err:
            disk = None
            if e.source.kind == "folder":
                disk = Path(e.source.location) / e.original
            out.append(Damaged(p, e.source.module, err, disk, versiones[1].source.module if len(versiones) > 1
                               else None))
        if progress and (n % 500 == 0 or n == len(paths)):
            progress("revisando archivos", n, len(paths))
    cache.prune(_KIND, vivos)
    cache.save()
    return out


def plan_delete(index: Index, items: list[Damaged]) -> ChangePlan:
    """Plan que borra los archivos sueltos de `items` (con respaldo). La raíz es la carpeta del juego."""
    sueltos = [d for d in items if d.removable]
    if not sueltos:
        raise ValueError("Ninguno de esos archivos está suelto: los que están dentro de un .sga no se pueden borrar.")
    game = index.resolved.game_dir
    plan = ChangePlan(game, f"{DESCRIPCION} ({len(sueltos)})")
    for d in sueltos:
        plan.delete(d.disk)
    return plan
