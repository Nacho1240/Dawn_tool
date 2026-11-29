"""Editor de daño (herramienta 1).

Cadena (comprobada con 3rd Generation):
  unidad attrib/ebps/...rgd
    combat_ext/hardpoints/hardpoint_NN/weapon_table/weapon_NN/weapon = 'weapon\\x.lua'
  arma attrib/weapon/x.rgd
    area_effect/weapon_damage/armour_damage/{min_damage, max_damage, morale_damage}

`armour_piercing` y `armour_piercing_types/*/armour_piercing_value` son
porcentajes contra cada armadura: no se escalan.

Los cambios nunca tocan el juego base ni los mods requeridos: se escriben en
la primera carpeta de datos del mod elegido, que tiene la mayor prioridad, y
pasan por safety.transaction (vista previa, respaldo y deshacer).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from dawn_tool.formats.rgd import RgdFile, RgdTable, body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.safety.transaction import ChangePlan
from dawn_tool.vfs import paths as vpaths

DAMAGE_FIELDS = ("min_damage", "max_damage", "morale_damage")
DEFAULT_FIELDS = ("min_damage", "max_damage")
_ARMOUR = ("area_effect", "weapon_damage", "armour_damage")

# Nombres de las ranuras: hardpoint_01..hardpoint_16, weapon_01..weapon_16.
_HP = {name_hash(f"hardpoint_{i:02d}"): f"hardpoint_{i:02d}" for i in range(1, 17)}
_WS = {name_hash(f"weapon_{i:02d}"): f"weapon_{i:02d}" for i in range(1, 17)}
_H_COMBAT, _H_HPS, _H_WT, _H_W = (name_hash(n) for n in ("combat_ext", "hardpoints", "weapon_table", "weapon"))


def weapon_ref_to_path(ref: str) -> str | None:
    """'weapon\\\\chaos_bolter.lua' → 'attrib/weapon/chaos_bolter.rgd'. Vacío → None."""
    r = vpaths.normalize(ref) if ref.strip() else ""
    if not r:
        return None
    r = re.sub(r"\.(lua|rgd)$", "", r)
    return f"attrib/{r}.rgd"


def path_to_weapon_ref(path: str) -> str:
    """'attrib/weapon/x.rgd' → 'weapon\\\\x.lua' (forma en que lo guardan las unidades)."""
    p = vpaths.normalize(path).removeprefix("attrib/")
    return re.sub(r"\.rgd$", ".lua", p).replace("/", "\\")


@dataclass(frozen=True)
class WeaponSlot:
    hardpoint: str     # 'hardpoint_01'
    slot: str          # 'weapon_01' (el primero es el arma por defecto; los demás, mejoras)
    ref: str           # 'weapon\\chaos_bolter.lua'
    path: str | None   # 'attrib/weapon/chaos_bolter.rgd'
    exists: bool


def unit_weapons(index: Index, unit_path: str) -> list[WeaponSlot]:
    """Todas las armas de una unidad: todos los hardpoints y todas las ranuras (incluidas mejoras)."""
    root = RgdFile.parse(index.read(unit_path), source=unit_path).root
    out: list[WeaponSlot] = []
    hps = root.get(_H_COMBAT)
    hps = hps.get(_H_HPS) if isinstance(hps, RgdTable) else None
    if not isinstance(hps, RgdTable):
        return out
    for hh, _t, hp in hps.items():
        if not isinstance(hp, RgdTable) or hh not in _HP:
            continue
        wt = hp.get(_H_WT)
        if not isinstance(wt, RgdTable):
            continue
        for wh, _t2, slot in wt.items():
            if not isinstance(slot, RgdTable) or wh not in _WS:
                continue
            ref = slot.get(_H_W)
            if not isinstance(ref, str) or not ref.strip():
                continue
            p = weapon_ref_to_path(ref)
            out.append(WeaponSlot(_HP[hh], _WS[wh], ref, p, p is not None and p in index))
    out.sort(key=lambda s: (s.hardpoint, s.slot))
    return out


def weapon_users(index: Index) -> dict[str, list[str]]:
    """Mapa arma → unidades que la usan, recorriendo todos los ebps una vez."""
    users: dict[str, list[str]] = {}
    for unit in index.under("attrib/ebps", ".rgd"):
        try:
            body = body_of(index.read(unit))
        except Exception:
            continue
        seen: set[str] = set()
        for path, t, v in scan(body):
            if (t == 3 and len(path) == 6 and path[0] == _H_COMBAT and path[1] == _H_HPS
                    and path[3] == _H_WT and path[5] == _H_W and isinstance(v, str) and v.strip()):
                p = weapon_ref_to_path(v)
                if p and p not in seen:
                    seen.add(p)
                    users.setdefault(p, []).append(unit)
    return users


def _armour(root: RgdTable) -> RgdTable | None:
    t: object = root
    for k in _ARMOUR:
        t = t.get(k) if isinstance(t, RgdTable) else None
    return t if isinstance(t, RgdTable) else None


def weapon_damage(index: Index, weapon_path: str) -> dict[str, float]:
    a = _armour(RgdFile.parse(index.read(weapon_path), source=weapon_path).root)
    if a is None:
        return {}
    return {f: float(a[f]) for f in DAMAGE_FIELDS if isinstance(a.get(f), float)}


@dataclass(frozen=True)
class DamageRow:
    weapon: str          # ruta del arma que se escribe (puede ser una copia nueva)
    field: str
    before: float
    after: float


@dataclass
class DamagePlan:
    plan: ChangePlan
    rows: list[DamageRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    target: Path | None = None


def target_folder(index: Index) -> Path:
    """Primera carpeta de datos del mod elegido: la de mayor prioridad."""
    r = index.resolved
    top = r.modules[0].name
    for s in r.sources:
        if s.module == top and s.kind == "folder":
            return s.path
    raise ValueError(f"{top}.module no tiene ningún DataFolder donde escribir.")


def _scale(v: float, pct: float) -> float:
    return round(v * (1 + pct / 100.0), 3)


def plan_damage(index: Index, weapons: list[str], pct: float, *, fields: tuple[str, ...] = DEFAULT_FIELDS,
                unit: str | None = None, duplicate_shared: bool = False,
                users: dict[str, list[str]] | None = None) -> DamagePlan:
    """Arma el plan para cambiar el daño de `weapons` en `pct` por ciento.

    Con `duplicate_shared` y una `unit`, las armas que usan otras unidades se
    copian a `attrib/weapon/<arma>_<unidad>.rgd` y la unidad pasa a usar la copia,
    para no cambiar a las demás.
    """
    target = target_folder(index)
    dp = DamagePlan(ChangePlan(target, f"Daño {pct:+g} %: {', '.join(vpaths.name(w) for w in weapons)}"),
                    target=target)
    if users is None:
        users = weapon_users(index)
    unit_rgd: RgdFile | None = None
    unit_name = vpaths.name(unit).removesuffix(".rgd") if unit else ""
    escritos: set[str] = set()

    for w in dict.fromkeys(weapons):
        entry = index.winner(w)
        if entry is None:
            dp.warnings.append(f"{w} no existe: la unidad pide un arma que no está en el mod ni en el juego.")
            continue
        rgd = RgdFile.parse(entry.read(), source=w)
        armour = _armour(rgd.root)
        if armour is None:
            dp.warnings.append(f"{w} no tiene area_effect/weapon_damage/armour_damage; no se cambia.")
            continue
        otros = [u for u in users.get(w, []) if u != unit]
        destino = w
        if otros and duplicate_shared and unit:
            destino = f"attrib/weapon/{vpaths.name(w).removesuffix('.rgd')}_{unit_name}.rgd"
            n = 2
            while destino in index or destino in escritos:
                destino = f"attrib/weapon/{vpaths.name(w).removesuffix('.rgd')}_{unit_name}_{n}.rgd"
                n += 1
            if unit_rgd is None:
                unit_rgd = RgdFile.parse(index.read(unit), source=unit)
            _repoint(unit_rgd.root, w, path_to_weapon_ref(destino))
        elif otros:
            cuantas = "otra unidad" if len(otros) == 1 else f"{len(otros)} unidades más"
            dp.warnings.append(f"{vpaths.name(w)} también la usa{'n' if len(otros) > 1 else ''} {cuantas} "
                               f"(por ejemplo {', '.join(vpaths.name(u) for u in otros[:3])}); "
                               "el cambio les afecta a todas. Marca «duplicar» para cambiar solo esta unidad.")
        for f in fields:
            v = armour.get(f)
            if isinstance(v, float):
                nuevo = _scale(v, pct)
                armour[f] = nuevo
                dp.rows.append(DamageRow(destino, f, v, nuevo))
        orig = entry.original if destino == w else destino
        dp.plan.write(orig, rgd.to_bytes())
        escritos.add(destino)

    if unit_rgd is not None and unit:
        e = index.winner(unit)
        dp.plan.write(e.original, unit_rgd.to_bytes())
    return dp


def _repoint(root: RgdTable, weapon_path: str, new_ref: str) -> None:
    hps = root[_H_COMBAT][_H_HPS]
    for _hh, _t, hp in hps.items():
        wt = hp.get(_H_WT) if isinstance(hp, RgdTable) else None
        if not isinstance(wt, RgdTable):
            continue
        for _wh, _t2, slot in wt.items():
            if isinstance(slot, RgdTable) and isinstance(slot.get(_H_W), str) \
                    and weapon_ref_to_path(slot[_H_W]) == weapon_path:
                slot[_H_W] = new_ref
