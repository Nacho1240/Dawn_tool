"""Herencia de los `.lua` del attrib (parte del visor de herencia, herramienta 4).

Formato que escribe el AttributeEditor de Relic (único ejemplo instalado:
`attrib/ebps/game/projectiles/space_marine_plasma_cannon_bolt.lua` de 3rd Generation):

    GameData = Inherit([[ebps\\game\\projectiles\\projectiles.nil]])
    GameData["entity_blueprint_ext"]["animator"] = "Races/Space_Marines/Projectiles/Plasma_cannon_bolt"
    GameData["projectile_ext"]["speed"] = 50.00000
    GameData["type_ext"]["type_armour"] = Reference([[type_armour\\tp_vehicle_low.lua]])

Cada archivo hereda de un padre (`.lua` o `.nil`, ruta relativa a `attrib`) y
cambia algunos campos. `chain` sigue los `Inherit` y `origins` dice, para cada
campo, el valor que queda y de qué nivel sale. Solo se leen las asignaciones
simples de una línea; lo demás (`MetaData`, tablas literales) se ignora.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

_INHERIT = re.compile(r"^\s*GameData\s*=\s*Inherit\s*\(\s*\[\[(.*?)\]\]\s*\)", re.MULTILINE)
_ASSIGN = re.compile(r'^\s*GameData((?:\s*\[\s*"[^"]*"\s*\])+)\s*=\s*(.+?)\s*$', re.MULTILINE)
_KEY = re.compile(r'\[\s*"([^"]*)"\s*\]')
_REFERENCE = re.compile(r"^Reference\s*\(\s*\[\[(.*?)\]\]\s*\)$")
MAX_LEVELS = 30


@dataclass
class LuaLevel:
    path: str                          # ruta en el índice ('attrib/ebps/....lua'), o la pedida si no existe
    parent: str | None                 # como lo escribe el archivo: 'ebps\\game\\projectiles\\projectiles.nil'
    values: dict[str, object] = field(default_factory=dict)   # 'projectile_ext/speed' → 50.0
    missing: bool = False


def _value(raw: str) -> object:
    raw = raw.rstrip(",").strip()
    m = _REFERENCE.match(raw)
    if m:
        return {"$REF": m.group(1)}
    if raw in ("true", "false"):
        return raw == "true"
    if raw.startswith(("[[", '"')):
        return raw[2:-2] if raw.startswith("[[") else raw[1:-1]
    try:
        return float(raw)
    except ValueError:
        return raw


def parse(text: str) -> tuple[str | None, dict[str, object]]:
    """(padre, {campo: valor}) de un .lua del attrib."""
    m = _INHERIT.search(text)
    parent = m.group(1).strip() or None if m else None
    values: dict[str, object] = {}
    for m in _ASSIGN.finditer(text):
        campo = "/".join(_KEY.findall(m.group(1)))
        v = _value(m.group(2))
        if isinstance(v, dict):          # Reference(...): la tabla sale de otro archivo
            values[f"{campo}/$REF"] = v["$REF"]
        else:
            values[campo] = v
    return parent, values


def resolve_parent(index: Index, ref: str) -> str | None:
    """'ebps\\\\x\\\\y.nil' → la ruta del índice ('attrib/ebps/x/y.nil' o el .lua con ese nombre)."""
    try:
        n = vpaths.normalize(ref)
    except ValueError:
        return None
    base = "attrib/" + n.removeprefix("attrib/")
    for cand in (base, re.sub(r"\.(nil|lua)$", "", base) + ".lua", re.sub(r"\.(nil|lua)$", "", base) + ".nil"):
        if cand in index:
            return cand
    return None


def chain(index: Index, path: str) -> list[LuaLevel]:
    """Los niveles de herencia desde `path` hasta la raíz (o hasta un padre que no está)."""
    out: list[LuaLevel] = []
    vistos = set()
    actual: str | None = vpaths.normalize(path)
    pedido = path
    while actual is not None and actual not in vistos and len(out) < MAX_LEVELS:
        vistos.add(actual)
        try:
            text = index.read(actual).decode("latin-1")
        except KeyError:
            out.append(LuaLevel(pedido, None, missing=True))
            break
        padre, valores = parse(text)
        out.append(LuaLevel(actual, padre, valores))
        if not padre:
            break
        pedido = padre
        actual = resolve_parent(index, padre)
        if actual is None:
            out.append(LuaLevel(padre, None, missing=True))
            break
    return out


@dataclass(frozen=True)
class LuaOrigin:
    field: str
    value: object
    level: int          # índice en la cadena (0 = el archivo pedido)
    overridden: tuple[tuple[int, object], ...] = ()   # niveles más arriba que tenían otro valor


def origins(levels: list[LuaLevel]) -> list[LuaOrigin]:
    campos = sorted({c for lv in levels for c in lv.values})
    out = []
    for c in campos:
        con = [(i, lv.values[c]) for i, lv in enumerate(levels) if c in lv.values]
        i, v = con[0]
        out.append(LuaOrigin(c, v, i, tuple(x for x in con[1:] if repr(x[1]) != repr(v))))
    return out
