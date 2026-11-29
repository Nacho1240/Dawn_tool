"""Visor de herencia (herramienta 4): de qué nivel sale cada valor.

En Dark Crusade los RGD guardan los valores ya resueltos: la herencia de
`Inherit(...)` solo se ve en los .lua, que casi ningún mod trae (3rd
Generation trae uno). Lo que sí se puede saber con los RGD es qué módulo
cambia cada campo: se comparan, campo por campo, todas las versiones de un
archivo (el mod, sus requeridos y el juego base). El `$REF` de cada tabla
indica su plantilla.
"""

from __future__ import annotations

from dataclasses import dataclass

from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.vfs.source import Entry

MISSING = object()


_REF = name_hash("$REF")


@dataclass(frozen=True)
class FieldOrigin:
    field: tuple[int, ...]
    values: tuple[object, ...]     # un valor por versión (MISSING si no lo tiene)
    winner_from: int               # índice de la versión de la que sale el valor que gana
    template: str | None = None    # $REF de la tabla que contiene el campo (su plantilla)

    @property
    def changed(self) -> bool:
        vals = [v for v in self.values if v is not MISSING]
        return len(set(map(repr, vals))) > 1 or len(vals) != len(self.values)


def compare_versions(index: Index, path: str, *, only_changed: bool = True) -> tuple[list[Entry], list[FieldOrigin]]:
    """Compara todas las versiones de un RGD. `winner_from` es la versión más baja
    (la más cercana al juego base) que ya tiene el valor que gana: ahí se definió."""
    versions = index.versions(path)
    flat: list[dict[tuple[int, ...], object]] = []
    for e in versions:
        flat.append({p: v for p, _t, v in scan(body_of(e.read()))})
    keys = sorted(set().union(*flat)) if flat else []
    out: list[FieldOrigin] = []
    for k in keys:
        vals = tuple(f.get(k, MISSING) for f in flat)
        win = repr(vals[0])
        origen = 0
        for i in range(1, len(vals)):
            if repr(vals[i]) != win:
                break
            origen = i
        ref_key = k[:-1] + (_REF,)
        plantilla = next((f[ref_key] for f in flat if isinstance(f.get(ref_key), str)), None)
        fo = FieldOrigin(k, vals, origen, plantilla)
        if not only_changed or fo.changed:
            out.append(fo)
    return versions, out

