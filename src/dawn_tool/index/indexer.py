"""Indexador: combina los orígenes de un mod resuelto en un solo árbol virtual.

Para cada ruta normalizada guarda **todas** las versiones, en orden de
prioridad. `winner()` da la primera, pero como el orden entre carpetas sueltas
y SGA no está verificado (ver resolver.PRIORITY_VERIFIED), la interfaz debe
mostrar las demás versiones cuando las hay.

Solo guarda metadatos (Entry). El contenido se lee bajo demanda.
"""

from __future__ import annotations

import fnmatch
import time
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Iterator

from dawn_tool.index.resolver import ResolvedMod, SourceSpec
from dawn_tool.vfs import paths as vpaths
from dawn_tool.vfs.sga_source import SgaSource
from dawn_tool.vfs.source import Entry, FolderSource, Source

Progress = Callable[[str, int, int], None]
"""progress(etiqueta, hechos, total): para la barra de progreso de la interfaz."""


@dataclass(frozen=True)
class SourceInfo:
    source: Source
    spec: SourceSpec
    rank: int
    count: int = 0
    error: str | None = None


class Index:
    def __init__(self, resolved: ResolvedMod) -> None:
        self.resolved = resolved
        self.sources: list[SourceInfo] = []
        self._by_path: dict[str, list[Entry]] = {}
        self._rank: dict[int, int] = {}
        self.build_seconds = 0.0

    # ---------------------------------------------------------- construcción

    @classmethod
    def build(cls, resolved: ResolvedMod, progress: Progress | None = None) -> "Index":
        idx = cls(resolved)
        t0 = time.perf_counter()
        specs = resolved.sources
        for rank, spec in enumerate(specs):
            if progress:
                progress(spec.path.name, rank, len(specs))
            src: Source = (FolderSource(spec.module, spec.path) if spec.kind == "folder"
                           else SgaSource(spec.module, spec.path))
            idx._rank[id(src)] = rank
            count, error = 0, None
            if spec.exists:
                try:
                    for e in src.entries():
                        idx._by_path.setdefault(e.path, []).append(e)
                        count += 1
                except Exception as ex:  # un SGA dañado no debe impedir indexar el resto
                    error = f"{type(ex).__name__}: {ex}"
            idx.sources.append(SourceInfo(src, spec, rank, count, error))
        if progress:
            progress("listo", len(specs), len(specs))
        idx.build_seconds = time.perf_counter() - t0
        return idx

    def close(self) -> None:
        for si in self.sources:
            close = getattr(si.source, "close", None)
            if close:
                close()

    # -------------------------------------------------------------- consulta

    def __len__(self) -> int:
        return len(self._by_path)

    def __contains__(self, path: str) -> bool:
        return vpaths.normalize(path) in self._by_path

    def versions(self, path: str) -> list[Entry]:
        """Todas las versiones de una ruta, la de mayor prioridad primero."""
        return list(self._by_path.get(vpaths.normalize(path), ()))

    def winner(self, path: str) -> Entry | None:
        v = self._by_path.get(vpaths.normalize(path))
        return v[0] if v else None

    def read(self, path: str) -> bytes:
        e = self.winner(path)
        if e is None:
            raise KeyError(f"'{path}' no existe en el mod ni en sus mods requeridos.")
        return e.read()

    def rank_of(self, entry: Entry) -> int:
        return self._rank[id(entry.source)]

    def paths(self) -> Iterator[str]:
        return iter(sorted(self._by_path))

    def glob(self, pattern: str) -> list[str]:
        """Rutas que cumplen un patrón (`attrib/weapon/*.rgd`), sin distinguir mayúsculas."""
        pat = vpaths.normalize(pattern)
        return sorted(p for p in self._by_path if fnmatch.fnmatchcase(p, pat))

    def under(self, folder: str, suffix: str | None = None) -> list[str]:
        """Rutas dentro de una carpeta (recursivo), opcionalmente con una extensión."""
        pre = vpaths.normalize(folder)
        pre = pre + "/" if pre else ""
        suf = suffix.lower() if suffix else None
        return sorted(p for p in self._by_path if p.startswith(pre) and (suf is None or p.endswith(suf)))

    def shadowed(self) -> Iterator[tuple[str, list[Entry]]]:
        """Rutas con más de una versión (un archivo pisa a otro)."""
        for p in sorted(self._by_path):
            v = self._by_path[p]
            if len(v) > 1:
                yield p, v

    def similar(self, path: str, limit: int = 5) -> list[str]:
        """Rutas parecidas a una que no existe: mismo nombre en otra carpeta o nombre cercano."""
        import difflib
        norm = vpaths.normalize(path)
        name = vpaths.name(norm)
        same_name = [p for p in self._by_path if vpaths.name(p) == name]
        if same_name:
            return sorted(same_name)[:limit]
        folder = vpaths.parent(norm)
        cand = [p for p in self._by_path if vpaths.parent(p) == folder]
        if not cand:
            # Solo rutas con la misma extensión: comparar contra las 90.000 rutas tarda segundos por consulta.
            suf = vpaths.suffix(norm)
            cache = self.__dict__.setdefault("_by_suffix", {})
            if suf not in cache:
                cache[suf] = [p for p in self._by_path if p.endswith(suf)] if suf else list(self._by_path)
            cand = cache[suf]
        return difflib.get_close_matches(norm, cand, n=limit, cutoff=0.6)

    def stats(self) -> dict[str, object]:
        exts = Counter(vpaths.suffix(p) for p in self._by_path)
        return {
            "rutas": len(self._by_path),
            "versiones": sum(len(v) for v in self._by_path.values()),
            "pisadas": sum(1 for v in self._by_path.values() if len(v) > 1),
            "extensiones": dict(exts.most_common(15)),
            "segundos": round(self.build_seconds, 2),
        }
