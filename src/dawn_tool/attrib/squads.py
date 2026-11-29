"""Squads (sbps) y sus entidades (ebps), y textos .ucs para mostrar nombres.

Comprobado con 3rd Generation:
  squad_loadout_ext/trooper_base/type        = 'ebps\\races\\chaos\\troops\\chaos_marine_havoc.lua'
  squad_leader_ext/leader_N/leader/type      = 'ebps\\...\\chaos_aspiring_champion.lua'
  squad_ui_ext/ui_info/screen_name_id        = '$18010060'   (ID de .ucs)
`squad_requirement_ext` también nombra ebps, pero son edificios requeridos: no son miembros.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dawn_tool.attrib.damage import weapon_ref_to_path
from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import ResolvedMod

_H = {n: name_hash(n) for n in ("squad_loadout_ext", "trooper_base", "type", "squad_leader_ext", "leader",
                                "squad_ui_ext", "ui_info", "screen_name_id")}
_LEADERS = {name_hash(f"leader_{i}"): f"leader_{i}" for i in range(1, 17)}


@dataclass(frozen=True)
class Member:
    role: str          # 'tropa' o 'líder 1'
    path: str          # 'attrib/ebps/...rgd'
    exists: bool


@dataclass
class Squad:
    path: str
    name_id: str | None = None
    name: str | None = None
    members: list[Member] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.name} — {self.path}" if self.name else self.path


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


def read_squad(index: Index, path: str, texts: dict[int, str] | None = None) -> Squad:
    sq = Squad(path)
    for p, t, v in scan(body_of(index.read(path))):
        if not isinstance(v, str):
            continue
        if p == (_H["squad_loadout_ext"], _H["trooper_base"], _H["type"]):
            role = "tropa"
        elif len(p) == 4 and p[0] == _H["squad_leader_ext"] and p[1] in _LEADERS and p[2:] == (_H["leader"], _H["type"]):
            role = "líder " + _LEADERS[p[1]].split("_")[1]
        elif p == (_H["squad_ui_ext"], _H["ui_info"], _H["screen_name_id"]):
            sq.name_id = v
            continue
        else:
            continue
        ep = weapon_ref_to_path(v)
        if ep:
            sq.members.append(Member(role, ep, ep in index))
    sq.members.sort(key=lambda m: (m.role != "tropa", m.role))
    if texts is not None:
        sq.name = text_of(texts, sq.name_id)
    return sq


def list_squads(index: Index, texts: dict[int, str] | None = None) -> list[Squad]:
    out = []
    for p in index.under("attrib/sbps", ".rgd"):
        try:
            out.append(read_squad(index, p, texts))
        except Exception:
            out.append(Squad(p))
    return out
