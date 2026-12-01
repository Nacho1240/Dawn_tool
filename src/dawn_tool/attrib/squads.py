"""Squads (sbps) y textos .ucs para mostrar nombres.

Desde la etapa 4, el recorrido squad → miembros está en attrib.unit (modelo
de unidad compartido). Aquí quedan los textos y nombres antiguos, que ahora
delegan en ese modelo.
"""

from __future__ import annotations

from dawn_tool.attrib.unit import Member, Unit, UnitModel
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import ResolvedMod

Squad = Unit
__all__ = ["Member", "Squad", "list_squads", "load_texts", "read_squad", "text_of"]


def load_texts(resolved: ResolvedMod) -> dict[int, str]:
    """Textos de todos los .ucs del mod y sus requeridos. Gana el módulo de mayor prioridad.
    Si un módulo no trae el idioma activo, se usa su Locale\\English (y se avisa en el resolver)."""
    texts: dict[int, str] = {}
    for m, ld in reversed(list(zip(resolved.modules, resolved.locale_dirs))):
        carpeta = ld.path
        if not ld.ucs_files:
            alt = ld.path.parent / "English"
            if not alt.is_dir():
                continue
            carpeta = alt
        for p in sorted(carpeta.glob("*.ucs")):
            try:
                texts.update(UcsFile.read(p).to_dict())
            except Exception:
                continue
    return texts


def text_of(texts: dict[int, str], ref: str | None) -> str | None:
    if not ref or not ref.startswith("$"):
        return ref or None
    try:
        return texts.get(int(ref[1:]))
    except ValueError:
        return None


def read_squad(index: Index, path: str, texts: dict[int, str] | None = None,
               cache: DerivedCache | None = None) -> Unit:
    return UnitModel(index, texts, cache).unit(path)


def list_squads(index: Index, texts: dict[int, str] | None = None,
                cache: DerivedCache | None = None) -> list[Unit]:
    return UnitModel(index, texts, cache).units()
