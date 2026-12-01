"""Modelo de unidad compartido (B3): squad → miembros → entidades → hardpoints → armas.

Lo usan el editor de daño y, más adelante, la edición masiva, el árbol
tecnológico, el clonado y el trasplante. Rutas comprobadas con 3rd Generation
(`attrib/sbps/races/chaos/chaos_marine_squad.rgd` y
`attrib/ebps/races/chaos/troops/chaos_marine_bolter.rgd`):

  sbps  squad_loadout_ext/trooper_base/type        'ebps\\...\\chaos_marine_bolter.lua'
        squad_loadout_ext/unit_min, unit_max        4, 10
        squad_leader_ext/leader_N/leader/type       líder; su costo en leader_N/cost_time/cost/<recurso>
        squad_morale_ext/max                        300
        squad_reinforce_ext/cost/cost/<recurso>     refuerzo; max_upgrades = mejoras de arma
        squad_cap_ext/squad_cap_usage               2
        squad_requirement_ext/requirements/required_N/structure_name | research_name
        squad_ui_ext/ui_info/screen_name_id, icon_name
  ebps  health_ext/hitpoints, morale_death           390, 40
        cost_ext/time_cost/cost/<recurso>, time_seconds
        type_ext/type_armour/$REF                   'type_armour\\tp_infantry_heavy_med.lua'
        moving_ext/speed_max, sight_ext/sight_radius
        ability_ext/abilities/ability_NN            'abilities\\chaos_frag_grenades.lua'
        entity_blueprint_ext/animator               'Races/Chaos/Troops/hh_chaos_space_marine' (el .whm)
        combat_ext/hardpoints/...                   armas (ver attrib.damage)

Cada archivo se lee una vez con formats.rgd.scan (sin armar el árbol) y el
resultado se guarda en la caché (index.cache), así que abrir el mod otra vez
solo relee lo que cambió.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from dawn_tool.attrib.damage import WeaponSlot, weapon_ref_to_path
from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

Progress = Callable[[str, int, int], None]

_NOMBRES = ["$REF", "squad_loadout_ext", "trooper_base", "type", "unit_min", "unit_max", "squad_leader_ext",
            "leader", "max_leaders", "cost_time", "cost", "time_seconds", "squad_morale_ext", "max", "default",
            "squad_reinforce_ext", "max_upgrades", "squad_cap_ext", "squad_cap_usage", "squad_ui_ext", "ui_info",
            "screen_name_id", "icon_name", "requirements", "ui_ext", "health_ext", "hitpoints", "morale_death",
            "cost_ext", "time_cost", "type_ext", "type_armour", "moving_ext", "speed_max", "sight_ext",
            "sight_radius", "ability_ext", "abilities", "entity_blueprint_ext", "animator", "combat_ext",
            "hardpoints", "weapon_table", "weapon", "structure_name", "research_name", "addon_name",
            "global_addon_name", "squad_name", "entity_name", "requisition", "power", "faith", "souls", "population",
            "squad_requirement_ext", "requirement_ext", "squad_jump_ext", "squad_infiltration_ext"]
H = {n: name_hash(n) for n in _NOMBRES}
_NAME_OF = {v: k for k, v in H.items()}
_HP = {name_hash(f"hardpoint_{i:02d}"): f"hardpoint_{i:02d}" for i in range(1, 17)}
_WS = {name_hash(f"weapon_{i:02d}"): f"weapon_{i:02d}" for i in range(1, 17)}
_LEADERS = {name_hash(f"leader_{i}"): i for i in range(1, 17)}
_ABIL = {name_hash(f"ability_{i:02d}") for i in range(1, 33)}


def _label(h: int) -> str:
    return _NAME_OF.get(h) or _HP.get(h) or _WS.get(h) or f"0x{h:08x}"


# ===================================================================== extracción por archivo


@dataclass(frozen=True)
class Requirement:
    ext: str      # extensión donde está: 'squad_requirement_ext' (para construir) u otra (de una habilidad...)
    kind: str     # 'structure_name', 'research_name'... (o el hash si no se conoce)
    ref: str      # 'ebps\\races\\chaos\\structures\\chaos_temple.lua' o un nombre suelto

    @property
    def to_build(self) -> bool:
        """Requisito para producir la unidad (y no, por ejemplo, para usar una habilidad)."""
        return self.ext in ("squad_requirement_ext", "requirement_ext")


@dataclass
class EntityData:
    """Lo que se lee de un ebps. Solo datos simples: se guarda en la caché."""
    name_id: str | None = None
    icon: str | None = None
    hitpoints: float | None = None
    morale_death: float | None = None
    armour_type: str | None = None          # 'tp_infantry_heavy_med'
    speed: float | None = None
    sight: float | None = None
    cost: dict[str, float] = field(default_factory=dict)
    cost_seconds: float | None = None
    abilities: list[str] = field(default_factory=list)           # refs tal cual
    animator: str | None = None
    weapons: list[tuple[str, str, str]] = field(default_factory=list)  # (hardpoint, ranura, ref)
    requirements: list[Requirement] = field(default_factory=list)


@dataclass
class LeaderData:
    number: int
    ref: str
    cost: dict[str, float] = field(default_factory=dict)
    seconds: float | None = None


@dataclass
class SquadData:
    name_id: str | None = None
    icon: str | None = None
    trooper: str | None = None
    unit_min: float | None = None
    unit_max: float | None = None
    max_leaders: float | None = None
    leaders: list[LeaderData] = field(default_factory=list)
    morale: float | None = None
    reinforce_cost: dict[str, float] = field(default_factory=dict)
    reinforce_seconds: float | None = None
    max_upgrades: float | None = None
    cap: float | None = None
    requirements: list[Requirement] = field(default_factory=list)


def _requirement(p: tuple[int, ...], v: object) -> Requirement | None:
    if H["requirements"] not in p or p[-1] == H["$REF"] or not isinstance(v, str) or not v.strip():
        return None
    return Requirement(_label(p[0]), _label(p[-1]), v)


def extract_entity(data: bytes) -> EntityData:
    d = EntityData()
    for p, _t, v in scan(body_of(data)):
        n = len(p)
        r = _requirement(p, v)
        if r:
            d.requirements.append(r)
            continue
        if n == 3 and p[:2] == (H["ui_ext"], H["ui_info"]):
            if p[2] == H["screen_name_id"] and isinstance(v, str):
                d.name_id = v or None
            elif p[2] == H["icon_name"] and isinstance(v, str):
                d.icon = v or None
        elif n == 2 and p[0] == H["health_ext"] and isinstance(v, float):
            if p[1] == H["hitpoints"]:
                d.hitpoints = v
            elif p[1] == H["morale_death"]:
                d.morale_death = v
        elif n >= 4 and p[:3] == (H["cost_ext"], H["time_cost"], H["cost"]) and n == 4 and isinstance(v, float):
            d.cost[_label(p[3])] = v
        elif p == (H["cost_ext"], H["time_cost"], H["time_seconds"]) and isinstance(v, float):
            d.cost_seconds = v
        elif p == (H["type_ext"], H["type_armour"], H["$REF"]) and isinstance(v, str):
            d.armour_type = vpaths.name(v.replace("\\", "/")).removesuffix(".lua") or None
        elif p == (H["moving_ext"], H["speed_max"]) and isinstance(v, float):
            d.speed = v
        elif p == (H["sight_ext"], H["sight_radius"]) and isinstance(v, float):
            d.sight = v
        elif n == 3 and p[:2] == (H["ability_ext"], H["abilities"]) and p[2] in _ABIL:
            if isinstance(v, str) and v.strip():
                d.abilities.append(v)
        elif p == (H["entity_blueprint_ext"], H["animator"]) and isinstance(v, str):
            d.animator = v or None
        elif (n == 6 and p[0] == H["combat_ext"] and p[1] == H["hardpoints"] and p[2] in _HP
              and p[3] == H["weapon_table"] and p[4] in _WS and p[5] == H["weapon"]):
            if isinstance(v, str) and v.strip():
                d.weapons.append((_HP[p[2]], _WS[p[4]], v))
    d.cost.pop("$REF", None)
    d.weapons.sort()
    d.abilities.sort()
    return d


def extract_squad(data: bytes) -> SquadData:
    d = SquadData()
    leaders: dict[int, LeaderData] = {}
    for p, _t, v in scan(body_of(data)):
        n = len(p)
        r = _requirement(p, v)
        if r:
            d.requirements.append(r)
            continue
        if p[0] == H["squad_ui_ext"] and n == 3 and p[1] == H["ui_info"] and isinstance(v, str):
            if p[2] == H["screen_name_id"]:
                d.name_id = v or None
            elif p[2] == H["icon_name"]:
                d.icon = v or None
        elif p[0] == H["squad_loadout_ext"]:
            if p[1:] == (H["trooper_base"], H["type"]) and isinstance(v, str):
                d.trooper = v or None
            elif n == 2 and p[1] == H["unit_min"] and isinstance(v, float):
                d.unit_min = v
            elif n == 2 and p[1] == H["unit_max"] and isinstance(v, float):
                d.unit_max = v
        elif p[0] == H["squad_leader_ext"]:
            if n == 2 and p[1] == H["max_leaders"] and isinstance(v, float):
                d.max_leaders = v
            elif n >= 3 and p[1] in _LEADERS:
                ld = leaders.setdefault(p[1], LeaderData(_LEADERS[p[1]], ""))
                if p[2:] == (H["leader"], H["type"]) and isinstance(v, str):
                    ld.ref = v
                elif n == 5 and p[2:4] == (H["cost_time"], H["cost"]) and isinstance(v, float):
                    ld.cost[_label(p[4])] = v
                elif p[2:] == (H["cost_time"], H["time_seconds"]) and isinstance(v, float):
                    ld.seconds = v
        elif p[0] == H["squad_morale_ext"] and n == 2 and p[1] == H["max"] and isinstance(v, float):
            d.morale = v
        elif p[0] == H["squad_reinforce_ext"]:
            if n == 4 and p[1:3] == (H["cost"], H["cost"]) and isinstance(v, float):
                d.reinforce_cost[_label(p[3])] = v
            elif p[1:] == (H["cost"], H["time_seconds"]) and isinstance(v, float):
                d.reinforce_seconds = v
            elif p[1:] == (H["max_upgrades"],) and isinstance(v, float):
                d.max_upgrades = v
        elif p == (H["squad_cap_ext"], H["squad_cap_usage"]) and isinstance(v, float):
            d.cap = v
    for ld in leaders.values():
        ld.cost.pop("$REF", None)
    d.reinforce_cost.pop("$REF", None)
    d.leaders = sorted((x for x in leaders.values() if x.ref.strip()), key=lambda x: x.number)
    return d


# ===================================================================== modelo armado


def race_of(path: str) -> str:
    """'attrib/ebps/races/chaos/troops/x.rgd' → 'chaos'. Sale de la ruta: no hay lista fija de razas."""
    parts = vpaths.normalize(path).split("/")
    if "races" in parts:
        i = parts.index("races")
        if i + 1 < len(parts) - 1:
            return parts[i + 1]
    return ""


def model_path(animator: str | None) -> str | None:
    """'Races/Chaos/Troops/hh_chaos_space_marine' → 'art/ebps/races/chaos/troops/hh_chaos_space_marine.whm'."""
    if not animator or not animator.strip():
        return None
    return vpaths.normalize(f"art/ebps/{animator}.whm")


def _text(texts: dict[int, str] | None, ref: str | None) -> str | None:
    if texts is None or not ref or not ref.startswith("$"):
        return None
    try:
        return texts.get(int(ref[1:]))
    except ValueError:
        return None


@dataclass
class Entity:
    path: str
    exists: bool
    data: EntityData | None
    name: str | None = None
    error: str | None = None

    @property
    def race(self) -> str:
        return race_of(self.path)

    @property
    def model(self) -> str | None:
        return model_path(self.data.animator) if self.data else None


@dataclass
class Member:
    role: str              # 'tropa' o 'líder 1'
    path: str
    exists: bool
    entity: Entity | None = None
    cost: dict[str, float] = field(default_factory=dict)   # costo de agregar el líder (vacío en la tropa)


@dataclass
class Unit:
    """Un squad (sbps) con sus miembros. Mismos nombres de campo que el antiguo attrib.squads.Squad."""
    path: str
    data: SquadData | None = None
    name_id: str | None = None
    name: str | None = None
    members: list[Member] = field(default_factory=list)
    error: str | None = None

    @property
    def label(self) -> str:
        return f"{self.name} — {self.path}" if self.name else self.path

    @property
    def race(self) -> str:
        return race_of(self.path)

    @property
    def trooper(self) -> Entity | None:
        return next((m.entity for m in self.members if m.role == "tropa"), None)


class UnitModel:
    """Acceso a unidades y entidades del índice, con caché por archivo."""

    def __init__(self, index: Index, texts: dict[int, str] | None = None,
                 cache: DerivedCache | None = None) -> None:
        self.index = index
        self.texts = texts
        self.cache = cache or DerivedCache.memory()
        self.errors: list[tuple[str, str]] = []

    def _get(self, kind: str, path: str, fn):
        e = self.index.winner(path)
        if e is None:
            return None
        return self.cache.get(kind, e, fn)

    def entity_data(self, path: str) -> EntityData | None:
        return self._get("entidad", path, extract_entity)

    def squad_data(self, path: str) -> SquadData | None:
        return self._get("squad", path, extract_squad)

    def entity(self, path: str) -> Entity:
        path = vpaths.normalize(path)
        try:
            d = self.entity_data(path)
        except Exception as ex:
            self.errors.append((path, str(ex)))
            return Entity(path, True, None, error=f"{type(ex).__name__}: {ex}")
        if d is None:
            return Entity(path, False, None)
        return Entity(path, True, d, _text(self.texts, d.name_id))

    def weapons(self, entity: Entity) -> list[WeaponSlot]:
        out = []
        for hp, slot, ref in (entity.data.weapons if entity.data else []):
            p = weapon_ref_to_path(ref)
            out.append(WeaponSlot(hp, slot, ref, p, p is not None and p in self.index))
        return out

    def unit(self, path: str) -> Unit:
        path = vpaths.normalize(path)
        u = Unit(path)
        try:
            d = self.squad_data(path)
        except Exception as ex:
            self.errors.append((path, str(ex)))
            u.error = f"{type(ex).__name__}: {ex}"
            return u
        if d is None:
            u.error = "no existe"
            return u
        u.data, u.name_id, u.name = d, d.name_id, _text(self.texts, d.name_id)
        refs = ([("tropa", d.trooper, {})] if d.trooper else []) + \
            [(f"líder {ld.number}", ld.ref, ld.cost) for ld in d.leaders]
        for role, ref, cost in refs:
            ep = weapon_ref_to_path(ref)  # misma conversión: 'ebps\\x.lua' → 'attrib/ebps/x.rgd'
            if ep is None:
                continue
            ent = self.entity(ep)
            u.members.append(Member(role, ep, ent.exists, ent, dict(cost)))
        return u

    def units(self, progress: Progress | None = None) -> list[Unit]:
        paths = self.index.under("attrib/sbps", ".rgd")
        out = []
        for n, p in enumerate(paths, 1):
            out.append(self.unit(p))
            if progress and n % 100 == 0:
                progress("squads", n, len(paths))
        return out

    def weapon_users(self) -> dict[str, list[str]]:
        """Arma → entidades que la usan (en cualquier hardpoint o ranura)."""
        users: dict[str, list[str]] = {}
        for ent in self.index.under("attrib/ebps", ".rgd"):
            try:
                d = self.entity_data(ent)
            except Exception:
                continue
            if d is None:
                continue
            for w in dict.fromkeys(weapon_ref_to_path(ref) for _hp, _s, ref in d.weapons):
                if w:
                    users.setdefault(w, []).append(ent)
        return users

    def prune_and_save(self) -> None:
        """Olvida archivos que ya no están y guarda la caché en disco."""
        for kind, folder in (("entidad", "attrib/ebps"), ("squad", "attrib/sbps")):
            vivos = {self.cache.key(self.index.winner(p)) for p in self.index.under(folder, ".rgd")}
            self.cache.prune(kind, vivos)
        self.cache.save()
