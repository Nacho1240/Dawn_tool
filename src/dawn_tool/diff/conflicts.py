"""Detector de conflictos entre mods (herramienta 10).

Compara dos mods instalados (por ejemplo, el abierto y otro del que se quieren
traer unidades, o dos mods que se van a juntar). Para cada archivo que traen
los dos (sin contar el juego base):

- **iguales**: el mismo contenido; no hay conflicto.
- **RGD distintos**: comparación a tres bandas con la versión del juego base
  (o sin base, si el juego no lo trae), campo por campo:
  - solo A lo cambió, solo B lo cambió: se pueden juntar sin perder nada;
  - los dos lo cambiaron con valores distintos: **conflicto**, hay que elegir.
- **otros distintos** (modelos, texturas, scripts...): uno pisa al otro según
  el orden de carga; no se pueden juntar campo por campo.

Un archivo de un módulo que comparten los dos mods (por ejemplo, un mod de
recursos que ambos requieren) aparece como igual.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from dawn_tool.diff.versions import _same
from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths
from dawn_tool.vfs.source import Entry

GAME_MODULES = {"w40k", "wxp", "dxp2", "dxp3", "engine"}
IGUALES, RGD, OTRO, SOLO_A, SOLO_B = "iguales", "rgd distinto", "otro distinto", "solo en A", "solo en B"
Progress = Callable[[str, int, int], None]


def own_entry(index: Index, path: str) -> Entry | None:
    """La versión que gana entre los módulos del mod (sin el juego base)."""
    return next((e for e in index.versions(path) if e.source.module.lower() not in GAME_MODULES), None)


def base_entry(index: Index, path: str, shared: set[str] | None = None) -> Entry | None:
    """El ancestro común: la versión de más prioridad en un módulo que comparten los dos mods (`shared`,
    nombres en minúsculas, que incluye el juego base)."""
    mods = shared if shared is not None else GAME_MODULES
    return next((e for e in index.versions(path) if e.source.module.lower() in mods), None)


@dataclass
class FieldConflict:
    field: str
    base: object
    a: object
    b: object

    @property
    def kind(self) -> str:
        ca, cb = not _same(self.a, self.base), not _same(self.b, self.base)
        if ca and cb:
            return "los dos" if _same(self.a, self.b) else "conflicto"
        return "solo A" if ca else "solo B"


@dataclass
class FileConflict:
    path: str
    kind: str
    module_a: str = ""
    module_b: str = ""
    fields: list[FieldConflict] = field(default_factory=list)
    error: str = ""

    @property
    def conflicts(self) -> list[FieldConflict]:
        return [f for f in self.fields if f.kind == "conflicto"]


@dataclass
class ConflictReport:
    mod_a: str
    mod_b: str
    files: list[FileConflict] = field(default_factory=list)
    identical: int = 0
    only_a: int = 0
    only_b: int = 0
    seconds: float = 0.0

    def by_kind(self, kind: str) -> list[FileConflict]:
        return [f for f in self.files if f.kind == kind]

    @property
    def real_conflicts(self) -> list[FileConflict]:
        """Archivos que no se pueden juntar sin elegir: RGD con campos en conflicto y otros distintos."""
        return [f for f in self.files if f.kind == OTRO or f.conflicts]

    def summary(self) -> str:
        rgd = self.by_kind(RGD)
        juntables = sum(1 for f in rgd if not f.conflicts)
        campos = sum(len(f.conflicts) for f in rgd)
        return (f"{self.mod_a} y {self.mod_b} traen {len(self.files) + self.identical} archivos en común: "
                f"{self.identical} iguales, {len(rgd)} RGD distintos ({juntables} se pueden juntar campo por campo "
                f"y {len(rgd) - juntables} tienen {campos} campos en conflicto) y {len(self.by_kind(OTRO))} otros "
                f"archivos distintos, donde uno pisa al otro. Solo en {self.mod_a}: {self.only_a}; solo en "
                f"{self.mod_b}: {self.only_b} ({self.seconds:.1f} s).")


def _flat(data: bytes) -> dict[tuple[int, ...], object]:
    return {p: v for p, _t, v in scan(body_of(data))}


def rgd_three_way(base: bytes | None, a: bytes, b: bytes, label: Callable[[int], str] | None = None
                  ) -> list[FieldConflict]:
    lab = label or (lambda h: f"0x{h:08x}")
    fb = _flat(base) if base else {}
    fa, fbb = _flat(a), _flat(b)
    out = []
    for k in sorted(set(fa) | set(fbb)):
        va, vb = fa.get(k), fbb.get(k)
        if _same(va, vb):
            continue
        out.append(FieldConflict("/".join(lab(h) for h in k), fb.get(k), va, vb))
    return out


def own_paths(index: Index) -> set[str]:
    return {p for p in index.paths() if own_entry(index, p) is not None}


def detect(a: Index, b: Index, *, label: Callable[[int], str] | None = None,
           progress: Progress | None = None) -> ConflictReport:
    t0 = time.perf_counter()
    rep = ConflictReport(a.resolved.name, b.resolved.name)
    pa, pb = own_paths(a), own_paths(b)
    rep.only_a, rep.only_b = len(pa - pb), len(pb - pa)
    comunes = sorted(pa & pb)
    # módulos de los dos mods (y el juego): ahí está el ancestro común de cada archivo
    shared = ({m.name.lower() for m in a.resolved.modules} & {m.name.lower() for m in b.resolved.modules}) \
        | GAME_MODULES
    for n, path in enumerate(comunes, 1):
        ea, eb = own_entry(a, path), own_entry(b, path)
        same_source = (ea.source.label == eb.source.label and ea.original == eb.original)
        if same_source:
            rep.identical += 1
            continue
        try:
            da, db = ea.read(), eb.read()
        except Exception as e:
            rep.files.append(FileConflict(path, OTRO, ea.source.module, eb.source.module, error=str(e)))
            continue
        if da == db:
            rep.identical += 1
            continue
        fc = FileConflict(path, OTRO, ea.source.module, eb.source.module)
        if vpaths.suffix(path) == ".rgd":
            be = base_entry(a, path, shared) or base_entry(b, path, shared)
            if be is not None and (be.source.label, be.original) == (ea.source.label, ea.original):
                be = None  # no debería pasar: ea es de un módulo propio de A
            try:
                fc.fields = rgd_three_way(be.read() if be else None, da, db, label)
                fc.kind = RGD
            except Exception as e:  # RGD dañado: se trata como archivo que pisa
                fc.error = f"{type(e).__name__}: {e}"
        rep.files.append(fc)
        if progress and (n % 500 == 0 or n == len(comunes)):
            progress("comparando archivos en común", n, len(comunes))
    rep.seconds = time.perf_counter() - t0
    return rep
