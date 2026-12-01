"""Edición masiva (M1): un mismo cambio a muchas armas, unidades o squads, con filtros.

Ejemplos: "todas las armas de los Tiránidos que usa la infantería pesada,
daño +10 %" o "todo lo que tenga *bolter* en el nombre, alcance = 30". Usa el
modelo de unidad (B3) para saber la raza y el tipo, escribe en el mod de
parches (B1) y guarda el cambio como una sola receta (B2).

El tipo sale del tipo de armadura de la entidad (`type_ext/type_armour`):
`tp_infantry_heavy_*` es infantería pesada, `tp_vehicle_*` vehículo, etc.
Una arma tiene los tipos y razas de las entidades que la usan; si nadie la
usa, la raza se deduce del nombre del archivo.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Callable, Literal

from dawn_tool.attrib.damage import weapon_ref_to_path
from dawn_tool.attrib.unit import UnitModel, race_of
from dawn_tool.formats.rgd import RgdFile, body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

Kind = Literal["arma", "entidad", "squad"]
Progress = Callable[[str, int, int], None]
FOLDERS = {"arma": "attrib/weapon", "entidad": "attrib/ebps", "squad": "attrib/sbps"}


@dataclass(frozen=True)
class Stat:
    key: str
    label: str
    kind: Kind
    path: str        # campo con nombres separados por '/'

    @property
    def hashes(self) -> tuple[int, ...]:
        return tuple(name_hash(p) for p in self.path.split("/"))


_DMG = "area_effect/weapon_damage/armour_damage"
STATS: list[Stat] = [
    Stat("min_damage", "Daño mínimo", "arma", f"{_DMG}/min_damage"),
    Stat("max_damage", "Daño máximo", "arma", f"{_DMG}/max_damage"),
    Stat("morale_damage", "Daño de moral", "arma", f"{_DMG}/morale_damage"),
    Stat("max_range", "Alcance", "arma", "max_range"),
    Stat("reload_time", "Tiempo de recarga", "arma", "reload_time"),
    Stat("accuracy", "Precisión", "arma", "accuracy"),
    Stat("hitpoints", "Vida", "entidad", "health_ext/hitpoints"),
    Stat("morale_death", "Moral que quita al morir", "entidad", "health_ext/morale_death"),
    Stat("speed_max", "Velocidad", "entidad", "moving_ext/speed_max"),
    Stat("sight_radius", "Visión", "entidad", "sight_ext/sight_radius"),
    Stat("requisition", "Costo en requisición", "entidad", "cost_ext/time_cost/cost/requisition"),
    Stat("power", "Costo en poder", "entidad", "cost_ext/time_cost/cost/power"),
    Stat("time_seconds", "Tiempo de producción", "entidad", "cost_ext/time_cost/time_seconds"),
    Stat("morale_max", "Moral máxima", "squad", "squad_morale_ext/max"),
    Stat("unit_max", "Tamaño máximo", "squad", "squad_loadout_ext/unit_max"),
    Stat("reinforce_requisition", "Refuerzo: requisición", "squad", "squad_reinforce_ext/cost/cost/requisition"),
    Stat("reinforce_time", "Refuerzo: tiempo", "squad", "squad_reinforce_ext/cost/time_seconds"),
]
STAT_BY_KEY = {s.key: s for s in STATS}


def stats_for(kind: Kind) -> list[Stat]:
    return [s for s in STATS if s.kind == kind]


CATEGORIES = ["infantería", "infantería pesada", "comandante", "vehículo", "monstruo", "edificio", "otro"]


def category_of(armour_type: str | None) -> str:
    a = (armour_type or "").lower()
    if a.startswith("tp_infantry_heavy"):
        return "infantería pesada"
    for pre, cat in (("tp_infantry", "infantería"), ("tp_commander", "comandante"), ("tp_vehicle", "vehículo"),
                     ("tp_monster", "monstruo"), ("tp_building", "edificio")):
        if a.startswith(pre):
            return cat
    return "otro"


def _extractor(kind: Kind):
    tabla = {s.hashes: s.key for s in stats_for(kind)}

    def extraer(data: bytes) -> dict[str, float]:
        out = {}
        for p, _t, v in scan(body_of(data)):
            k = tabla.get(p)
            if k and isinstance(v, float):
                out[k] = v
        return out
    return extraer


@dataclass
class Target:
    path: str
    kind: Kind
    name: str
    races: set[str] = field(default_factory=set)
    categories: set[str] = field(default_factory=set)
    values: dict[str, float] = field(default_factory=dict)
    users: list[str] = field(default_factory=list)   # armas: entidades que la usan


def races(index: Index) -> list[str]:
    """Razas del mod: carpetas de attrib/ebps/races y attrib/sbps/races (no hay lista fija)."""
    out = {race_of(p) for f in ("attrib/ebps/races", "attrib/sbps/races") for p in index.under(f, ".rgd")}
    return sorted(r for r in out if r)


def _race_by_name(stem: str, known: list[str]) -> str:
    for r in sorted(known, key=len, reverse=True):
        for pre in {r, r.rstrip("s"), r.split("_")[0]}:
            if stem.startswith(pre + "_"):
                return r
    return ""


def collect(model: UnitModel, kind: Kind, progress: Progress | None = None) -> list[Target]:
    """Todos los candidatos de un tipo, con sus valores, razas y tipos."""
    idx = model.index
    paths = idx.under(FOLDERS[kind], ".rgd")
    extraer = _extractor(kind)
    conocidas = races(idx)
    out: list[Target] = []
    ent_cat: dict[str, str] = {}
    users: dict[str, list[str]] = {}
    if kind == "arma":
        users = model.weapon_users()
        for ents in users.values():
            for e in ents:
                if e not in ent_cat:
                    d = model.entity_data(e)
                    ent_cat[e] = category_of(d.armour_type if d else None)
    # La clave de caché cambia si cambia el catálogo de estadísticas.
    cache_kind = f"stats_{kind}_{zlib.crc32(','.join(s.path for s in stats_for(kind)).encode()):08x}"
    for n, p in enumerate(paths, 1):
        try:
            vals = model._get(cache_kind, p, extraer) or {}
        except Exception as ex:
            model.errors.append((p, str(ex)))
            continue
        stem = vpaths.name(p).removesuffix(".rgd")
        t = Target(p, kind, stem, values=vals)
        if kind == "arma":
            t.users = users.get(p, [])
            t.races = {race_of(u) for u in t.users if race_of(u)} or ({_race_by_name(stem, conocidas)} - {""})
            t.categories = {ent_cat[u] for u in t.users if u in ent_cat}
        elif kind == "entidad":
            d = model.entity_data(p)
            t.races = {race_of(p)} - {""}
            t.categories = {category_of(d.armour_type if d else None)}
            if d and d.name_id and model.texts:
                t.name = model.entity(p).name or stem
        else:
            u = model.unit(p)
            t.races = {race_of(p)} - {""}
            tr = u.trooper
            t.categories = {category_of(tr.data.armour_type if tr and tr.data else None)}
            t.name = u.name or stem
        out.append(t)
        if progress and n % 200 == 0:
            progress("leyendo", n, len(paths))
    model.cache.prune(cache_kind, {model.cache.key(idx.winner(p)) for p in paths})
    return out


@dataclass
class Filter:
    race: str = ""                # '' = todas
    category: str = ""            # '' = todos
    text: str = ""                # en la ruta o el nombre, sin distinguir mayúsculas
    stat: str = ""                # filtrar por el valor de esta estadística
    minimum: float | None = None
    maximum: float | None = None

    def describe(self) -> str:
        partes = []
        if self.race:
            partes.append(f"raza {self.race}")
        if self.category:
            partes.append(f"tipo {self.category}")
        if self.text:
            partes.append(f"«{self.text}»")
        if self.stat and (self.minimum is not None or self.maximum is not None):
            lab = STAT_BY_KEY[self.stat].label.lower()
            partes.append(f"{lab} entre {self.minimum if self.minimum is not None else '-∞'} y "
                          f"{self.maximum if self.maximum is not None else '∞'}")
        return ", ".join(partes) or "todo"


def apply_filter(targets: list[Target], f: Filter) -> list[Target]:
    txt = f.text.strip().lower().replace("\\", "/")
    out = []
    for t in targets:
        if f.race and f.race not in t.races:
            continue
        if f.category and f.category not in t.categories:
            continue
        if txt and txt not in t.path and txt not in t.name.lower():
            continue
        if f.stat:
            v = t.values.get(f.stat)
            if (f.minimum is not None or f.maximum is not None) and v is None:
                continue
            if f.minimum is not None and v < f.minimum:
                continue
            if f.maximum is not None and v > f.maximum:
                continue
        out.append(t)
    return out


@dataclass(frozen=True)
class BulkRow:
    path: str
    stat: str
    before: float
    after: float


@dataclass
class BulkPlan:
    plan: object
    rows: list[BulkRow] = field(default_factory=list)
    operations: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def plan_bulk(index: Index, targets: list[Target], stat_keys: list[str], *, percent: float | None = None,
              value: float | None = None, scope: Filter | None = None, from_original: bool = False) -> BulkPlan:
    """Plan para multiplicar (percent) o fijar (value) las estadísticas de todos los objetivos.

    Con `from_original`, el porcentaje se aplica sobre el valor del mod original (como en el editor de
    daño) y las operaciones anteriores de esos campos se quitan de las recetas: se puede subir o bajar
    sin deshacer, y 0 % devuelve el valor original. Fijar un valor también reemplaza las anteriores."""
    from dawn_tool.patch.patchmod import PatchMod
    from dawn_tool.patch.recipes import (Operation, RecipeBook, get_field, new_recipe, original_entry,
                                         original_source, set_field)

    if (percent is None) == (value is None):
        raise ValueError("Indica un porcentaje o un valor, no los dos.")
    patch = PatchMod.require(index)
    book = RecipeBook.load(patch.recipes_path, patch.base)
    stats = [STAT_BY_KEY[k] for k in stat_keys]
    cambio = f"{percent:+g} %" if percent is not None else f"= {value:g}"
    if percent is not None and from_original:
        cambio += " sobre el original"
    desc = (f"Edición masiva ({scope.describe() if scope else 'selección'}): "
            f"{', '.join(s.label.lower() for s in stats)} {cambio}, {len(targets)} archivos")
    bp = BulkPlan(patch.plan(desc))
    factor = 1 + percent / 100.0 if percent is not None else None
    reemplazar = from_original or value is not None
    reemplazados: set[tuple[str, str]] = set()
    sin_campo = sin_original = 0
    for t in targets:
        e = index.winner(t.path)
        if e is None:
            continue
        rgd = RgdFile.parse(e.read(), source=t.path)
        base = None
        if reemplazar:
            oe = original_source(index, t.path, patch, book)
            if oe is not None:
                base = RgdFile.parse(oe.read(), source=t.path).root
        cambiado = False
        for s in stats:
            v = get_field(rgd.root, s.path)
            if not isinstance(v, float):
                sin_campo += 1
                continue
            orig = get_field(base, s.path) if base is not None else None
            if not isinstance(orig, float):
                orig = None
            if factor is not None:
                if from_original and orig is None:
                    sin_original += 1
                desde = orig if from_original and orig is not None else v
                nuevo = round(desde * factor, 3)
            else:
                desde, nuevo = (orig if orig is not None else v), float(value)
            if reemplazar and orig is not None:
                reemplazados.add((vpaths.normalize(t.path), s.path))
            if nuevo != v:
                set_field(rgd.root, s.path, nuevo)
                cambiado = True
                bp.rows.append(BulkRow(t.path, s.key, v, nuevo))
            if reemplazar and orig is not None and nuevo == orig:
                continue   # vuelve al original: basta con quitar las operaciones anteriores
            if nuevo == v and not (reemplazar and orig is not None):
                continue
            if factor is not None:
                bp.operations.append(Operation(t.path, "multiplicar", s.path, factor, desde, nuevo))
            else:
                bp.operations.append(Operation(t.path, "fijar", s.path, float(value), desde, nuevo))
        if cambiado:
            data = rgd.to_bytes()
            abajo = original_entry(index, t.path, patch.name)
            if abajo is not None and data == abajo.read():
                if (patch.folder / patch.data_rel(e.original)).is_file():
                    bp.plan.delete(patch.data_rel(e.original))   # quedó igual al original
            else:
                bp.plan.write(patch.data_rel(e.original), data)
        if t.kind == "arma" and scope is not None and scope.race:
            otras = sorted({race_of(u) for u in t.users} - {scope.race, ""})
            if otras and cambiado:
                bp.warnings.append(f"{t.name} también la usan unidades de {', '.join(otras)}: el cambio les afecta.")
    if sin_campo:
        bp.warnings.append(f"{sin_campo} valores no se cambian porque el archivo no tiene ese campo.")
    if sin_original:
        bp.warnings.append(f"{sin_original} valores no tienen versión original (archivos nuevos del parche): "
                           "el porcentaje se aplica sobre el valor actual.")
    if bp.operations or reemplazados:
        if reemplazados:
            # Solo las operaciones de los campos cambiados que siguen en este plan o vuelven al original.
            book = book.without(lambda o: o.op in ("multiplicar", "fijar")
                                and (vpaths.normalize(o.archivo), o.campo) in reemplazados)
        if bp.operations:
            book = book.with_recipe(new_recipe(desc, "edición masiva", bp.operations))
        bp.plan.write(patch.recipes_path.name, book.to_bytes())
    return bp


__all__ = ["CATEGORIES", "STATS", "BulkPlan", "BulkRow", "Filter", "Stat", "Target", "apply_filter",
           "category_of", "collect", "plan_bulk", "races", "stats_for", "weapon_ref_to_path"]
