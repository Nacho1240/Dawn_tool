"""Árbol tecnológico (herramienta 9): qué produce cada edificio, qué pide cada cosa y qué no se puede conseguir.

Estructura comprobada con 3rd Generation (2026-12-01; ver docs/REFERENCIA.md):

- `racebps/<raza>.rgd`: `starting_buildings/building_NN` y `starting_squads/squad_NN` (nombres cortos, como
  `chaos_hq`) y `race_path/building_path` (`Races/Chaos/Structures`), la carpeta de los edificios que pueden
  levantar los constructores **[verificar: se supone que cualquier constructor de la raza levanta todos]**.
- Edificios (ebps): `spawner_ext/squad_table/squad_NN` (squads que produce), `research_ext/research_table/
  research_NN` (investigaciones) y `addon_ext/addons/addon_NN` (addons).
- Requisitos: tablas `required_N` en `requirement_ext/requirements` (ebps), `squad_requirement_ext/requirements`
  (sbps) y `requirements` (investigaciones y addons). El tipo sale del `$REF` de cada una:
  `required_structure` (`structure_name`), `required_research` (`research_name`; con
  `research_must_not_be_complete` es una condición negativa), `global_required_addon` (`global_addon_name`),
  `local_required_addon` (`addon_name`), `required_squad` (`squad_name`), `required_structure_either` y
  `required_research_either` (uno de dos). Los demás (topes, población, salud…) son condiciones que no
  dependen de otra cosa del árbol.
- Las referencias vienen como `ebps\\races\\chaos\\structures\\chaos_hq.lua`, a veces con `.rgd`, y a veces
  solo con el nombre (`chaos_hq`): se resuelven por nombre de archivo.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

EDIFICIO, SQUAD, INVESTIGACION, ADDON = "edificio", "squad", "investigación", "addon"
FOLDER_OF = {EDIFICIO: "attrib/ebps/", SQUAD: "attrib/sbps/", INVESTIGACION: "attrib/research/", ADDON: "attrib/addons/"}
Progress = Callable[[str, int, int], None]


def _h(*names: str) -> tuple[int, ...]:
    return tuple(name_hash(n) for n in names)


_REF = name_hash("$REF")
_SCREEN = name_hash("screen_name_id")
_REQ = {name_hash(f"required_{i}"): i for i in range(1, 41)}
_NUM = {}
for _base in ("squad", "research", "addon", "building"):
    for _i in range(1, 61):
        _NUM[name_hash(f"{_base}_{_i:02d}")] = (_base, _i)
_PRODUCE = {
    _h("spawner_ext", "squad_table"): SQUAD,
    _h("research_ext", "research_table"): INVESTIGACION,
    _h("addon_ext", "addons"): ADDON,
}
_REQ_ROOTS = {_h("requirement_ext", "requirements"), _h("squad_requirement_ext", "requirements"), _h("requirements")}
_START = {_h("starting_buildings"): EDIFICIO, _h("starting_squads"): SQUAD}
_BUILDING_PATH = _h("race_path", "building_path")

# Campo de cada tipo de requisito → tipo de nodo al que apunta
_REQ_FIELDS = {
    name_hash("structure_name"): EDIFICIO, name_hash("structure_name_either"): EDIFICIO,
    name_hash("structure_name_or"): EDIFICIO, name_hash("required_structure_name"): EDIFICIO,
    name_hash("research_name"): INVESTIGACION, name_hash("research_name_either"): INVESTIGACION,
    name_hash("research_name_or"): INVESTIGACION,
    name_hash("global_addon_name"): ADDON, name_hash("addon_name"): ADDON,
    name_hash("squad_name"): SQUAD, name_hash("mutually_exclusive_with"): ADDON,
}
_LEFTOVER_KIND = {
    name_hash("structure_name"): "required_structure", name_hash("structure_name_either"): "required_structure_either",
    name_hash("required_structure_name"): "required_structure_ratio", name_hash("research_name"): "required_research",
    name_hash("research_name_either"): "required_research_either", name_hash("global_addon_name"):
        "global_required_addon", name_hash("addon_name"): "local_required_addon", name_hash("squad_name"):
        "required_squad",
}
_TROOPER = _h("squad_loadout_ext", "trooper_base", "type")
_LEADERS = name_hash("squad_leader_ext")
_LEADER_TYPE = _h("leader", "type")
_NEGATED = name_hash("research_must_not_be_complete")
_DISPLAY = name_hash("is_display_requirement")


@dataclass
class Req:
    kind: str                         # 'required_structure', 'required_research', …
    targets: list[str]                # nodos (rutas) a los que apunta; varios si es «uno de»
    raw: list[str]                    # referencias tal cual
    missing: list[str] = field(default_factory=list)   # referencias que no existen
    negated: bool = False             # «no debe estar completa»
    display: bool = False
    values: dict[str, object] = field(default_factory=dict)   # otros campos (topes, cantidades)
    absent: list[str] = field(default_factory=list)   # referencias a archivos que no existen: el juego no arranca
    leftover: bool = False            # campos que quedaron en una ranura required_none (el juego los lee igual)

    @property
    def either(self) -> bool:
        return self.kind.endswith("_either")

    @property
    def links(self) -> bool:
        """¿Depende de otra cosa del árbol? (si no, es una condición: tope, población…)"""
        if self.kind == "required_squad" and float(self.values.get("min_count", 1) or 0) <= 0:
            return False   # «tener al menos 0»: siempre se cumple (lo usan las invocaciones de demonios)
        return bool(self.targets or self.missing) and not self.negated

    def describe(self, label: Callable[[str], str]) -> str:
        quien = (" o ".join(label(t) for t in self.targets) if self.targets else "") or ", ".join(self.missing)
        tipo = self.kind.replace("required_", "").replace("_", " ")
        extra = ", ".join(f"{k} {v:g}" if isinstance(v, float) else f"{k} {v}" for k, v in self.values.items())
        neg = ("se descarta si se elige: " if self.kind.endswith("_exclusive") else
               "que NO esté completa: " if self.negated else "")
        out = f"{tipo}: {neg}{quien}" + (f" ({extra})" if extra else "") if quien else f"{tipo} ({extra})"
        if self.links and not self.display:
            # is_display_requirement = false: mientras no se cumple, el botón no aparece (los 136 requisitos de
            # «solo campaña» de 3rd Generation son así) **[probable]**
            out += " [oculto: el botón no aparece hasta cumplirlo]"
        if self.leftover:
            out += " [quedó en una ranura vacía; el juego lo lee igual]"
        if self.absent:
            out += " [NO EXISTE: el juego no arranca]"
        return out


@dataclass
class Node:
    path: str
    kind: str
    race: str = ""
    name: str = ""                    # texto de la interfaz
    produces: list[str] = field(default_factory=list)
    produced_by: list[str] = field(default_factory=list)
    requires: list[Req] = field(default_factory=list)
    broken_refs: list[str] = field(default_factory=list)   # produce algo que no existe
    members: list[str] = field(default_factory=list)       # squad: sus entidades (tropa y líderes)
    member_of: list[str] = field(default_factory=list)     # entidad: los squads que la tienen
    summoned_by: list[str] = field(default_factory=list)   # squad: habilidades que lo nombran

    @property
    def stem(self) -> str:
        return vpaths.name(self.path).removesuffix(".rgd")


CAMPANA, INVOCADA, ERROR, SIN_USO = "campaña o escenario", "invocada", "no se puede conseguir", "sin usar"
# Sufijos de las versiones de campaña, escenarios y cinemáticas (3rd Generation y Dark Crusade)
_CAMPAIGN = ("_sp", "_advance_sp", "_stronghold", "_survival", "_nis", "_cp")
_CAMPAIGN_PARTS = ("_sp_", "_stronghold_", "_survival_", "_advance_sp_", "_msd", "_nis_")


def is_campaign(stem: str) -> bool:
    s = stem.lower()
    return s.endswith(_CAMPAIGN) or any(p in s for p in _CAMPAIGN_PARTS)


@dataclass
class Unreachable:
    path: str
    reason: str
    category: str = ERROR


@dataclass
class TechTree:
    nodes: dict[str, Node] = field(default_factory=dict)
    races: dict[str, dict] = field(default_factory=dict)   # carpeta → {racebp, starting, building_path}
    seconds: float = 0.0

    def label(self, path: str) -> str:
        n = self.nodes.get(path)
        if n is None:
            return vpaths.name(path)
        return f"{n.name} ({n.stem})" if n.name else n.stem

    def of_race(self, race: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.race == race]

    def buildable_structures(self, race: str) -> list[str]:
        info = self.races.get(race, {})
        folder = info.get("building_path")
        return sorted(p for p, n in self.nodes.items() if n.kind == EDIFICIO and n.race == race
                      and folder and p.startswith(folder))

    def reachable(self, race: str) -> tuple[set[str], list[Unreachable]]:
        """Qué se puede conseguir en una partida normal de la raza, y por qué no lo demás."""
        info = self.races.get(race, {})
        start = set(info.get("starting", []))
        libres = set(self.buildable_structures(race))
        ok: set[str] = set(start)
        cambio = True
        while cambio:
            cambio = False
            for p, n in self.nodes.items():
                if p in ok or n.race != race:
                    continue
                # un edificio libre, algo que produce otro ya disponible, o una entidad de un squad disponible
                if not (p in libres or any(b in ok for b in n.produced_by) or any(s in ok for s in n.member_of)):
                    continue
                if all(self._met(r, ok, p) for r in n.requires):
                    ok.add(p)
                    cambio = True
        malos = []
        for n in self.of_race(race):
            if n.path in ok:
                continue
            razon = self._why(n, ok, libres)
            if is_campaign(n.stem):
                cat = CAMPANA
            elif n.kind in (INVESTIGACION, ADDON) and not n.produced_by:
                cat = SIN_USO   # ningún edificio la tiene: archivo que el mod no usa (lo que la pida falla)
            elif n.summoned_by and not n.produced_by:
                cat = INVOCADA
                razon = "Ningún edificio la produce, pero la nombra " + ", ".join(
                    vpaths.name(a) for a in n.summoned_by[:3]) + (f" y {len(n.summoned_by) - 3} más"
                                                                  if len(n.summoned_by) > 3 else "") + \
                    ": se invoca o la crea un script"
            else:
                cat = ERROR
            malos.append(Unreachable(n.path, razon, cat))
        return ok, malos

    def in_use(self, path: str) -> bool:
        """¿Lo usa algo del juego? (lo produce un edificio, lo invoca una habilidad, es miembro de un squad o
        es un edificio de la carpeta de su raza)."""
        n = self.nodes[path]
        if n.produced_by or n.summoned_by or n.member_of:
            return True
        folder = self.races.get(n.race, {}).get("building_path")
        return n.kind == EDIFICIO and bool(folder) and path.startswith(folder)

    def fatal(self, *, only_used: bool = True) -> list[tuple[str, Req]]:
        """Requisitos que nombran algo que no existe, de cualquier raza: el juego no arranca («MOD -- Fatal
        Data Error loading ResearchPrerequisite - research item 'x' does not exist!»). Con `only_used`, solo
        los de cosas en uso: 3rd Generation trae `ork_squad_kustim_stompa`, que pide una investigación que no
        existe y no lo produce nadie, y el juego arranca; el Dreadnought Venerable trasplantado, que el Librarium
        sí producía, no lo dejó arrancar. **[verificar que el juego valide solo lo que está en uso]**"""
        return [(p, r) for p, n in sorted(self.nodes.items()) for r in n.requires
                if r.absent and (not only_used or self.in_use(p))]

    def _met(self, r: Req, ok: set[str], who: str = "") -> bool:
        if not r.links:
            return True
        if who and who in r.targets:
            # Requisito sobre sí mismo (el HQ del Caos y varios edificios tiránidos de 3rd Generation): no puede
            # ser una dependencia; se trata como condición **[verificar qué hace el juego con él]**.
            return True
        if r.either:
            return any(t in ok for t in r.targets)
        return bool(r.targets) and all(t in ok for t in r.targets)

    def _why(self, n: Node, ok: set[str], libres: set[str]) -> str:
        if n.member_of and not n.produced_by:
            return ("Es parte de " + ", ".join(self.label(s) for s in n.member_of[:3]) +
                    (", que no se puede conseguir" if len(n.member_of) == 1 else ", que no se pueden conseguir"))
        if n.path not in libres and not n.produced_by:
            donde = {SQUAD: "Ningún edificio la produce", INVESTIGACION: "Ningún edificio la investiga",
                     ADDON: "Ningún edificio lo tiene como addon"}.get(n.kind)
            if donde is None:
                return "No está en la carpeta de edificios de la raza ni lo produce otro edificio"
            return donde + " (puede venir de un script, una habilidad o la campaña)"
        if n.path not in libres and not any(b in ok for b in n.produced_by):
            return "Lo producen " + ", ".join(self.label(b) for b in n.produced_by[:4]) + ", que no se pueden conseguir"
        for r in n.requires:
            if self._met(r, ok, n.path):
                continue
            if r.absent:
                return (f"Requiere {', '.join(r.absent)}, que no existe en el mod: el juego no arranca "
                        f"(«Fatal Data Error»)")
            if r.missing and not r.targets:
                return f"Requiere {', '.join(r.missing)}, que no existe en el mod"
            faltan = [t for t in r.targets if t not in ok]
            return "Requiere " + (" o ".join if r.either else ", ".join)(self.label(t) for t in faltan) + \
                ", que no se puede conseguir"
        return "Sin motivo claro"


# ===================================================================== construcción


def _flat(index: Index, path: str) -> list[tuple[tuple[int, ...], object]]:
    try:
        return [(p, v) for p, _t, v in scan(body_of(index.read(path)))]
    except Exception:
        return []


def build(index: Index, texts: dict[int, str] | None = None, progress: Progress | None = None) -> TechTree:
    t0 = time.perf_counter()
    tree = TechTree()
    todos = [p for p in index.paths() if p.endswith(".rgd") and p.startswith(tuple(FOLDER_OF.values()))]
    por_nombre: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for p in todos:
        kind = next(k for k, f in FOLDER_OF.items() if p.startswith(f))
        por_nombre[kind][vpaths.name(p).removesuffix(".rgd")].append(p)

    def resolver(kind: str, ref: str, race: str = "") -> str | None:
        r = ref.strip()
        if not r:
            return None
        try:
            n = vpaths.normalize(r)
        except ValueError:
            return None
        if n.endswith((".lua", ".rgd")):
            n = n[:-4]
        cand = f"attrib/{n}.rgd"
        if cand in index:
            return cand
        lista = por_nombre[kind].get(vpaths.name(n), [])
        if len(lista) == 1:
            return lista[0]
        if race:
            mismos = [x for x in lista if f"/races/{race}/" in x]
            if len(mismos) == 1:
                return mismos[0]
        return lista[0] if lista else None

    from dawn_tool.attrib.unit import race_of
    leidos: dict[str, list] = {}
    candidatos = []
    for k, p in enumerate(todos):
        kind = next(kd for kd, f in FOLDER_OF.items() if p.startswith(f))
        flat = _flat(index, p)
        if kind == EDIFICIO:
            # solo los ebps que producen algo o están en una carpeta de edificios
            if not ("/structures/" in p or any(fp[:2] in _PRODUCE for fp, _v in flat)):
                continue
        leidos[p] = flat
        candidatos.append((p, kind))
        if progress and (k % 500 == 0 or k + 1 == len(todos)):
            progress("leyendo el árbol tecnológico", k + 1, len(todos))
    for p, kind in candidatos:
        tree.nodes[p] = Node(p, kind, race_of(p))

    for p, kind in candidatos:
        node = tree.nodes[p]
        reqs: dict[tuple[int, ...], dict] = {}
        for fp, v in leidos[p]:
            if fp[-1] == _SCREEN and isinstance(v, str) and v.startswith("$") and not node.name and texts:
                try:
                    node.name = texts.get(int(v[1:]), "")
                except ValueError:
                    pass
            if len(fp) == 3 and fp[:2] in _PRODUCE and fp[2] in _NUM and isinstance(v, str) and v.strip():
                destino = resolver(_PRODUCE[fp[:2]], v, node.race)
                if destino and destino in tree.nodes:
                    node.produces.append(destino)
                elif destino is None:
                    node.broken_refs.append(v)
            for i, h in enumerate(fp):
                if h in _REQ and tuple(fp[:i]) in _REQ_ROOTS:
                    d = reqs.setdefault(tuple(fp[:i + 1]), {})
                    d[fp[i + 1:]] = v
                    break
        for _k, d in sorted(reqs.items(), key=lambda kv: _REQ[kv[0][-1]]):
            ref = d.get((_REF,), "")
            tipo = vpaths.name(vpaths.normalize(ref)).removesuffix(".lua") if isinstance(ref, str) and ref else "?"
            sobra = False
            if tipo in ("required_none", "?"):
                # El juego no mira el $REF: si quedaron campos de destino, los lee como un requisito
                # (comprobado: «Fatal Data Error loading ResearchPrerequisite» por un research_name sobrante).
                campo = next((sub[0] for sub, v in d.items() if len(sub) == 1 and sub[0] in _LEFTOVER_KIND
                              and isinstance(v, str) and v.strip()), None)
                if campo is None:
                    continue
                tipo, sobra = _LEFTOVER_KIND[campo], True
            r = Req(tipo, [], [], display=bool(d.get((_DISPLAY,), False)),
                    negated=bool(d.get((_NEGATED,), False)) or tipo.endswith("_exclusive"),
                    leftover=sobra)
            for sub, v in d.items():
                if len(sub) != 1 or sub[0] in (_REF, _DISPLAY, _NEGATED):
                    continue
                if sub[0] in _REQ_FIELDS:
                    if isinstance(v, str) and v.strip():
                        r.raw.append(v)
                        t = resolver(_REQ_FIELDS[sub[0]], v, node.race)
                        (r.targets if t and t in tree.nodes else r.missing).append(t if t and t in tree.nodes
                                                                                    else v)
                        if t is None:
                            r.absent.append(v)
                elif isinstance(v, (float, int)) and not isinstance(v, bool):
                    r.values[_nombre_campo(sub[0])] = v
            node.requires.append(r)
        if kind == SQUAD:
            for fp, v in leidos[p]:
                if isinstance(v, str) and v.strip() and (fp[:3] == _TROOPER or (len(fp) == 4 and fp[0] == _LEADERS
                                                                              and fp[2:] == _LEADER_TYPE)):
                    e = resolver(EDIFICIO, v, node.race)
                    if e and e in tree.nodes and e not in node.members:
                        node.members.append(e)
    for p, n in tree.nodes.items():
        n.produces = list(dict.fromkeys(n.produces))
        for d in n.produces:
            tree.nodes[d].produced_by.append(p)
        for e in n.members:
            tree.nodes[e].member_of.append(p)
    # squads que nombra una habilidad o una entidad (invocaciones: demonios mayores, refuerzos…)
    origenes = index.under("attrib/abilities", ".rgd") + [
        p for p in index.under("attrib/ebps", ".rgd") if "/structures/" not in p]
    for p in origenes:
        for fp, v in _flat(index, p):
            if not isinstance(v, str) or "sbps" not in v.lower() and "squad" not in v.lower():
                continue
            if any(h in _REQ for h in fp):
                continue   # un requisito de la habilidad, no lo que invoca
            t = resolver(SQUAD, v)
            if t and t in tree.nodes and p not in tree.nodes[t].summoned_by and t != p:
                tree.nodes[t].summoned_by.append(p)
    # y los que nombra un script SCAR (los crea el script del mapa o de la condición de victoria)
    sin_origen = {n.stem.lower(): n for n in tree.nodes.values() if n.kind == SQUAD and not n.produced_by}
    if sin_origen:
        for p in [x for x in index.paths() if x.endswith(".scar")]:
            try:
                texto = index.read(p).decode("latin-1").lower()
            except Exception:
                continue
            for stem, n in sin_origen.items():
                if stem in texto and p not in n.summoned_by:
                    n.summoned_by.append(p)
    # investigaciones y addons no tienen raza en la ruta: la de quien los produce
    for n in tree.nodes.values():
        if not n.race:
            razas = {tree.nodes[b].race for b in n.produced_by if tree.nodes[b].race}
            if len(razas) == 1:
                n.race = razas.pop()

    # razas: inicio y carpeta de edificios
    for p in index.under("attrib/racebps", ".rgd"):
        flat = _flat(index, p)
        bp = next((v for fp, v in flat if fp == _BUILDING_PATH and isinstance(v, str)), "")
        if not bp:
            continue
        carpeta = "attrib/ebps/" + vpaths.normalize(bp) + "/"
        race = race_of(carpeta + "x.rgd")
        inicio = []
        for fp, v in flat:
            if len(fp) == 2 and fp[:1] in _START and fp[1] != _REF and isinstance(v, str) and v.strip():
                t = resolver(_START[fp[:1]], v, race)
                if t:
                    inicio.append(t)
        tree.races[race] = {"racebp": p, "starting": inicio, "building_path": carpeta}
    # lo que sigue sin raza (nadie lo produce): por el prefijo del nombre, si coincide con una raza
    razas = sorted({n.race for n in tree.nodes.values() if n.race} | set(tree.races), key=len, reverse=True)
    for n in tree.nodes.values():
        if not n.race:
            s = n.stem.lower()
            n.race = next((r for r in razas if s.startswith(r + "_") or s.startswith(r.rstrip("s") + "_")), "")
    tree.seconds = time.perf_counter() - t0
    return tree


_NOMBRES = {name_hash(n): n for n in (
    "max_cap", "max_squad_cap", "max_cumulative_squad_cap", "population_required", "owned_count", "min_count",
    "this_structure_count", "required_structure_count", "min_health_fraction", "mobvalue_required")}


def _nombre_campo(h: int) -> str:
    return _NOMBRES.get(h, f"0x{h:08x}")
