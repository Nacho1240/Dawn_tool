"""Árbol de dependencias de una unidad o un edificio (fase (a) del clonado y del trasplante).

Desde un sbps o un ebps se siguen todas las referencias y se junta la lista de
archivos que necesita, los IDs de texto que usa y los requisitos que apuntan a
otras cosas del árbol tecnológico. Formas de referencia vistas en 3rd Generation
e Inquisition Daemonhunt (ver docs/REFERENCIA.md, «Dependencias de una unidad»):

- RGD → RGD: `'weapon\\chaos_bolter.lua'`, `'abilities\\x.rgd'`, `'formations\\block.lua'` → `attrib/….rgd`.
  También por nombre solo en algunos campos (`fired_projectile = 'battlecannon_shell'`,
  `child_ability_name`, `referenced_weapon_name`…), que se buscan en su carpeta.
- Modelo: `animator = 'Races/Chaos/Troops/hh_chaos_space_marine'` → `art/ebps/….whm`, `.whe` y `.lua`, y
  las texturas externas del `.whm`.
- Iconos: `icon_name = 'chaos_icons/havocs_icon'` → `art/ui/ingame/chaos_icons/havocs_icon.tga` y sus
  variantes `havocs_icon__<arma>.tga`.
- Eventos y efectos: `'unit_impact_events/chaos_flamer_hit'` → `art/events/….events`; dentro del `.events`,
  `'unit_flame_fx\\chaos_flamer_hit_combo'` → `art/fx/….lua`; `speech_directory` → una carpeta de `sound`.
- Textos: `'$90104'` → ID de `.ucs`.

Lo que está dentro de una tabla `requirements` no se copia: son requisitos sobre
otras cosas del árbol (edificios, investigaciones, addons) y se revisan contra
el destino. Un edificio arrastra lo que produce (squads, investigaciones y
addons de sus tablas), como pide el plan.

Una referencia solo cuenta si el archivo existe en el origen, así que el
resolvedor no puede inventar archivos; lo que no se encuentra va a `missing`.
"""

from __future__ import annotations

import bisect
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from dawn_tool.art.textures import OTHER_EXTS, model_textures
from dawn_tool.attrib.unit import race_of
from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

Progress = Callable[[str, int, int], None]

DATOS, MODELO, TEXTURA, EVENTO, EFECTO, SONIDO, ICONO, OTRO = (
    "datos", "modelo", "textura", "evento", "efecto", "sonido", "icono", "otro")

# Campos con un nombre suelto (sin carpeta ni extensión) y la carpeta donde se busca.
BARE_FIELDS = {
    "fired_projectile": "attrib/ebps", "projectile_name": "attrib/ebps", "spawned_entity": "attrib/ebps",
    "spawn_slot_a_entity": "attrib/ebps", "spawn_slot_b_entity": "attrib/ebps",
    "spawn_slot_c_entity": "attrib/ebps", "spawned_squad": "attrib/sbps", "spawn_slot_a_squad": "attrib/sbps",
    "spawn_slot_b_squad": "attrib/sbps", "spawn_slot_c_squad": "attrib/sbps",
    "squad_replacement_name": "attrib/sbps", "child_ability_name": "attrib/abilities",
    "referenced_weapon_name": "attrib/weapon",
}
_BARE = {name_hash(k): v for k, v in BARE_FIELDS.items()}
_REQUIREMENTS = name_hash("requirements")
_ANIMATOR = name_hash("animator")
_SPEECH = name_hash("speech_directory")
_REF = name_hash("$REF")
# Destinos de un requisito (los mismos que edita tech.edit).
_TARGETS = {name_hash(n): n for n in (
    "structure_name", "structure_name_either", "structure_name_or", "required_structure_name", "research_name",
    "research_name_either", "research_name_or", "global_addon_name", "addon_name", "squad_name")}
# Plantillas del motor: el $REF anidado de las extensiones no es una dependencia.
_TEMPLATES = ("ebpextensions/", "sbpextensions/", "tables/", "requirements/", "squadtrooper/",
              "type_abilityactivation/", "type_", "modifiers/", "reinforcements/")
_TEXT_ID = re.compile(r"^\$(\d+)$")
_PATHLIKE = re.compile(r"[\w:.\-]*[\\/][\w:.\\/\-]*")
_CHUNK_TAG = re.compile(r"(DATA|FOLD)[A-Z0-9]{4}$")
_ART_PREFIXES = ("", "art/events/", "art/fx/", "art/", "art/ui/ingame/", "sound/", "art/ebps/")
_ART_EXTS = ("", ".events", ".lua", ".rat", ".tga", ".dds", ".whm", ".rsh", ".wtp", ".rtx", ".whe", ".con")
# Archivos de arte que se leen buscando más referencias.
_SCAN_EXTS = (".events", ".whe", ".rat", ".con")


@dataclass
class Dep:
    path: str
    kind: str
    parent: str = ""     # archivo que lo pide ('' en las raíces)
    via: str = ""        # campo o texto de la referencia


@dataclass
class Ref:
    source: str          # archivo que tiene la referencia
    field: str           # campo (con nombre si se conoce)
    value: str
    target: str | None = None


@dataclass
class DepTree:
    roots: list[str]
    files: dict[str, Dep] = field(default_factory=dict)
    texts: dict[int, list[str]] = field(default_factory=lambda: defaultdict(list))
    requirements: list[Ref] = field(default_factory=list)
    missing: list[Ref] = field(default_factory=list)

    def of_kind(self, kind: str) -> list[Dep]:
        return [d for d in self.files.values() if d.kind == kind]

    def chain(self, path: str) -> list[str]:
        """Por qué está un archivo: la cadena de archivos desde la raíz."""
        out = []
        while path:
            out.append(path)
            d = self.files.get(path)
            path = d.parent if d else ""
        return out[::-1]


def kind_of(path: str) -> str:
    if path.startswith("attrib/"):
        return DATOS
    if path.startswith("art/ui/"):
        return ICONO
    if path.startswith("sound/"):
        return SONIDO
    if path.startswith("art/events/"):
        return EVENTO
    if path.startswith("art/fx/"):
        return EFECTO
    ext = vpaths.suffix(path)
    if ext in (".whm", ".whe") or (ext == ".lua" and path.startswith("art/ebps/")):
        return MODELO
    if ext in (".rsh", ".wtp", ".rtx", ".dds", ".tga"):
        return TEXTURA
    return OTRO


class _Finder:
    """Busca rutas en el índice: por ruta con prefijos y extensiones, por carpeta y por nombre."""

    def __init__(self, index: Index) -> None:
        self.index = index
        self.sorted = list(index.paths())
        self._by_name: dict[str, dict[str, list[str]]] = {}

    def starting(self, prefix: str) -> list[str]:
        i = bisect.bisect_left(self.sorted, prefix)
        out = []
        while i < len(self.sorted) and self.sorted[i].startswith(prefix):
            out.append(self.sorted[i])
            i += 1
        return out

    def attrib(self, ref: str) -> str | None:
        try:
            n = vpaths.normalize(ref)
        except ValueError:
            return None
        n = re.sub(r"\.(lua|rgd)$", "", n.removeprefix("attrib/"))
        cand = f"attrib/{n}.rgd"
        return cand if cand in self.index else None

    def by_name(self, folder: str, name: str, race: str) -> str | None:
        if folder not in self._by_name:
            d: dict[str, list[str]] = defaultdict(list)
            for p in self.starting(folder + "/"):
                if p.endswith(".rgd"):
                    d[vpaths.name(p)[:-4]].append(p)
            self._by_name[folder] = d
        lista = self._by_name[folder].get(name.strip().lower(), [])
        if len(lista) > 1 and race:
            mismos = [p for p in lista if f"/races/{race}/" in p]
            lista = mismos or lista
        return lista[0] if lista else None

    def art(self, ref: str, *, folder: bool = False) -> list[str]:
        """Un archivo de arte o sonido; con `folder`, también una carpeta entera (speech_directory)."""
        try:
            n = vpaths.normalize(ref)
        except ValueError:
            return []
        if not n:
            return []
        for pre in _ART_PREFIXES:
            base = n if (pre and n.startswith(pre)) else pre + n
            for ext in _ART_EXTS:
                if base + ext in self.index:
                    return [base + ext]
        if folder:
            for pre in ("sound/", "sound/speech/"):
                hits = self.starting(f"{pre}{n}/")
                if hits:
                    return hits
        return []


def find_root(index: Index, name: str) -> str | None:
    """Una ruta (`attrib/sbps/…rgd`, también `sbps\\…\\x.lua`) o un nombre suelto: primero en sbps, después
    en ebps."""
    finder = _Finder(index)
    if re.search(r"[\\/]", name):
        return finder.attrib(name)
    n = vpaths.name(name.strip().lower()).removesuffix(".rgd").removesuffix(".lua")
    return finder.by_name("attrib/sbps", n, "") or finder.by_name("attrib/ebps", n, "")


def _art_tokens(data: bytes) -> set[str]:
    """Textos con forma de ruta dentro de un archivo de arte (chunky o .lua)."""
    out = set()
    for match in _PATHLIKE.findall(data.decode("latin-1")):
        for tok in re.split(r"\.{2,}", match):
            tok = _CHUNK_TAG.sub("", tok.strip(".:-")).strip(".:-")
            if len(tok) > 3 and re.search(r"[\\/]", tok):
                out.add(tok)
    return out


def build(index: Index, roots: list[str], *, label: Callable[[int], str] | None = None,
          progress: Progress | None = None, max_files: int = 20000) -> DepTree:
    """Sigue las referencias desde `roots` (rutas de RGD de attrib) dentro de `index` (el mod de origen)."""
    lab = label or (lambda h: f"0x{h:08x}")
    finder = _Finder(index)
    tree = DepTree(list(roots))
    race = race_of(roots[0]) if roots else ""
    cola: list[str] = []

    def add(path: str, parent: str, via: str) -> None:
        if path not in tree.files and len(tree.files) < max_files:
            tree.files[path] = Dep(path, kind_of(path), parent, via)
            cola.append(path)

    for r in roots:
        n = vpaths.normalize(r)
        if n not in index:
            tree.missing.append(Ref("", "", r))
            continue
        add(n, "", "")
    hechos = 0
    while cola:
        p = cola.pop(0)
        hechos += 1
        if progress and hechos % 50 == 0:
            progress("siguiendo referencias", hechos, len(tree.files))
        try:
            data = index.read(p)
        except Exception:
            continue
        if p.endswith(".rgd"):
            _follow_rgd(p, data, tree, finder, add, lab, race)
        elif p.endswith(".whm"):
            _follow_model(p, data, index, add)
        elif p.endswith(_SCAN_EXTS) or (p.startswith("art/fx/") and p.endswith(".lua")):
            for tok in sorted(_art_tokens(data)):
                for t in finder.art(tok):
                    add(t, p, tok)
    return tree


SKIP, TEXT, REQ, REF, MISSING = "nada", "texto", "requisito", "referencia", "no existe"


def resolve_value(finder: "_Finder", fp: tuple[int, ...], v: str, race: str) -> tuple[str, list[str]]:
    """Qué es un valor de texto de un RGD en el campo `fp` y a qué archivos apunta.

    Devuelve (SKIP, []), (TEXT, ['90104']), (REQ, [ruta] o []), (REF, rutas) o (MISSING, [])."""
    v = v.strip()
    if not v:
        return SKIP, []
    m = _TEXT_ID.match(v)
    if m:
        return (TEXT, [m.group(1)]) if int(m.group(1)) else (SKIP, [])
    if _REQUIREMENTS in fp:
        if fp[-1] not in _TARGETS:
            return SKIP, []
        t = finder.attrib(v) or finder.by_name(_req_folder(_TARGETS[fp[-1]]), vpaths.name(v), race)
        return REQ, [t] if t else []
    if fp[-1] == _ANIMATOR:
        try:
            base = f"art/ebps/{vpaths.normalize(v)}"
        except ValueError:
            return MISSING, []
        hits = [base + e for e in (".whm", ".whe", ".lua") if base + e in finder.index]
        return (REF, hits) if hits else (MISSING, [])
    if fp[-1] in _BARE and not re.search(r"[\\/.]", v):
        t = finder.by_name(_BARE[fp[-1]], v, race)
        return (REF, [t]) if t else (MISSING, [])
    low = v.lower()
    if low.endswith((".lua", ".rgd")):
        try:
            plantilla = fp[-1] == _REF and len(fp) > 1 and vpaths.normalize(v).startswith(_TEMPLATES)
        except ValueError:
            return MISSING, []
        if plantilla:
            return SKIP, []
        t = finder.attrib(v)
        if t:
            return REF, [t]
        return (SKIP, []) if fp[-1] == _REF else (MISSING, [])
    if low.endswith(".nil") or not re.search(r"[\\/]", v):
        return SKIP, []   # nombres de animaciones, plantillas y valores que no son rutas
    if fp[-1] == _SPEECH:
        # Voces: la carpeta entera. Las relativas ('ability/frag_grenades') y las que están en el SGA de
        # voces del idioma no se encuentran; no se marcan como faltantes.
        return REF, finder.art(v, folder=True)
    hits = finder.art(v)
    out = list(hits)
    for t in hits:
        if t.startswith("art/ui/") and t.endswith((".tga", ".dds")):
            out += finder.starting(t[:-4] + "__")   # iconos por arma: x__chaos_flamer.tga
            if t.startswith(ICON_ON):
                # la versión gris que usa el botón cuando no se puede pulsar; sin ella, un cuadro morado
                apagado = disabled_twin(t)
                out += [x for x in [apagado] if x in finder.index] + finder.starting(apagado[:-4] + "__")
    return (REF, out) if out else (MISSING, [])


ICON_ON, ICON_OFF = "art/ui/ingame/", "art/ui/ingame_disabled/"


def disabled_twin(path: str) -> str:
    """`art/ui/ingame/x.tga` → `art/ui/ingame_disabled/x.tga`."""
    return ICON_OFF + path[len(ICON_ON):] if path.startswith(ICON_ON) else path


def enabled_twin(path: str) -> str:
    """`art/ui/ingame_disabled/x.tga` → `art/ui/ingame/x.tga`."""
    return ICON_ON + path[len(ICON_OFF):] if path.startswith(ICON_OFF) else path


def _follow_rgd(p: str, data: bytes, tree: DepTree, finder: _Finder, add, lab, race: str) -> None:
    try:
        campos = list(scan(body_of(data)))
    except Exception:
        tree.missing.append(Ref(p, "", "(no se pudo leer el RGD)"))
        return
    for fp, _t, v in campos:
        if not isinstance(v, str):
            continue
        cat, targets = resolve_value(finder, fp, v, race)
        if cat == SKIP:
            continue
        if cat == TEXT:
            tree.texts[int(targets[0])].append(p)
            continue
        nombre = "/".join(lab(h) for h in fp)
        if cat == REQ:
            tree.requirements.append(Ref(p, nombre, v.strip(), targets[0] if targets else None))
        elif cat == MISSING:
            tree.missing.append(Ref(p, nombre, v.strip()))
        else:
            for t in targets:
                add(t, p, nombre)


def _req_folder(campo: str) -> str:
    if campo.startswith(("structure", "required_structure")):
        return "attrib/ebps"
    if campo.startswith("research"):
        return "attrib/research"
    if campo.endswith("addon_name"):
        return "attrib/addons"
    return "attrib/sbps"


def _follow_model(p: str, data: bytes, index: Index, add) -> None:
    try:
        refs = model_textures(index, p, data)
    except Exception:
        return
    for r in refs:
        if r.kind != "externa":
            continue
        base = r.expected[:-4]
        for ext in (".rsh",) + OTHER_EXTS:
            if base + ext in index:
                add(base + ext, p, r.name)
