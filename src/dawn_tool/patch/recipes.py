"""Recetas de cambios (B2): cada cambio guardado también como operación legible.

`recetas.json` vive en la carpeta del mod de parches y se escribe en la misma
transacción que los archivos, así que deshacer un cambio también quita su
receta. Formato (JSON legible, UTF-8):

    {"version": 1, "mod": "DOW3G_Data_DC", "recetas": [
      {"id": "20261130-231500-ab12", "fecha": "2026-11-30T23:15:00-03:00",
       "descripcion": "Daño +20 %: chaos_bolter.rgd", "origen": "editor de daño",
       "operaciones": [
         {"archivo": "attrib/weapon/chaos_bolter.rgd", "op": "multiplicar",
          "campo": "area_effect/weapon_damage/armour_damage/max_damage",
          "valor": 1.2, "antes": 40.0, "despues": 48.0},
         {"archivo": "attrib/weapon/chaos_bolter_marine.rgd", "op": "copiar",
          "valor": "attrib/weapon/chaos_bolter.rgd"},
         {"archivo": "attrib/ebps/marine.rgd", "op": "fijar",
          "campo": "combat_ext/hardpoints/hardpoint_01/weapon_table/weapon_01/weapon",
          "valor": "weapon\\\\chaos_bolter_marine.lua", "antes": "weapon\\\\chaos_bolter.lua"}]}]}

Operaciones: `multiplicar` (número × valor, redondeado a 3 decimales como el
editor de daño), `fijar` (pone el valor) y `copiar` (crea `archivo` como copia
de `valor`), más `texto` para los `.ucs` (`archivo` es la copia en el parche,
`Locale/<idioma>/<x>.ucs`; `campo`, el ID; `valor`, el texto; ver
texts/catalog.py), `quitar` (borra `campo`; `antes` guarda su valor), y `traer` para un archivo copiado desde otro mod (trasplante;
`valor` es `'<mod>:<ruta>'`). Al volver a aplicar, un archivo traído se deja como
está: no hay una versión del mod debajo de la que partir. Los campos se escriben
con nombres separados por `/`; un campo sin nombre conocido va como `0x` + hash.

Volver a aplicar (`plan_reapply`) parte siempre de la versión del mod original
(la que hay debajo del parche) y aplica las recetas en orden. Si el valor de
partida no es el `antes` guardado, el original cambió (por ejemplo, con una
actualización del mod): esa operación no se aplica y se avisa, en vez de pisar
el valor nuevo.
"""

from __future__ import annotations

import json
import math
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.safety.transaction import ChangePlan
from dawn_tool.vfs import paths as vpaths

FORMAT_VERSION = 1
OPS = ("multiplicar", "fijar", "copiar", "texto", "traer", "quitar")


@dataclass
class Operation:
    archivo: str
    op: str
    campo: str = ""
    valor: object = None
    antes: object = None
    despues: object = None

    def __post_init__(self) -> None:
        # un campo quitado puede ser una tabla entera: se guarda como diccionario para que la receta sea JSON
        self.valor, self.antes, self.despues = (_plain(v) for v in (self.valor, self.antes, self.despues))

    def describe(self) -> str:
        def f(v: object) -> str:
            return f"{v:.6g}" if isinstance(v, float) else repr(v) if isinstance(v, str) else str(v)
        if self.op == "copiar":
            return f"{self.archivo}: copia de {self.valor}"
        if self.op == "traer":
            return f"{self.archivo}: traído de {self.valor}"
        if self.op == "quitar":
            return f"{self.archivo} · {self.campo}: se quita (valía {f(self.antes)})"
        if self.op == "multiplicar":
            pct = (float(self.valor) - 1) * 100
            return f"{self.archivo} · {self.campo}: ×{self.valor:g} ({pct:+.4g} %), {f(self.antes)} → {f(self.despues)}"
        return f"{self.archivo} · {self.campo}: {f(self.antes)} → {f(self.valor)}"


_REF_HASH = name_hash("$REF")


def _plain(v: object) -> object:
    """Valor apto para JSON: una tabla RGD pasa a {nombre o 0x+hash: valor}."""
    if isinstance(v, RgdTable):
        return {("$REF" if h == _REF_HASH else f"0x{h:08x}"): _plain(x) for h, _t, x in v.items()}
    if isinstance(v, bytes):
        return v.hex()
    return v


@dataclass
class Recipe:
    id: str
    fecha: str
    descripcion: str
    origen: str
    operaciones: list[Operation] = field(default_factory=list)


def new_recipe(description: str, origin: str, operations: list[Operation]) -> Recipe:
    now = datetime.now().astimezone()
    return Recipe(f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}", now.isoformat(timespec="seconds"),
                  description, origin, operations)


@dataclass
class RecipeBook:
    mod: str
    recetas: list[Recipe] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path, mod: str = "") -> "RecipeBook":
        if not path.is_file():
            return cls(mod)
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise DawnToolError(f"No se pudo leer {path}: {e}. Revisa el archivo o restáuralo desde un respaldo.") \
                from e
        if obj.get("version") != FORMAT_VERSION:
            raise DawnToolError(f"{path} es de una versión de recetas que esta versión de Dawn Tool no conoce.")
        recetas = [Recipe(r["id"], r["fecha"], r["descripcion"], r.get("origen", ""),
                          [Operation(**o) for o in r["operaciones"]]) for r in obj.get("recetas", [])]
        return cls(obj.get("mod", mod), recetas)

    def to_bytes(self) -> bytes:
        obj = {"version": FORMAT_VERSION, "mod": self.mod, "recetas": [asdict(r) for r in self.recetas]}
        return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    def with_recipe(self, recipe: Recipe) -> "RecipeBook":
        return RecipeBook(self.mod, self.recetas + [recipe])

    def without(self, drop) -> "RecipeBook":
        """Copia sin las operaciones para las que `drop(op)` es verdadero; las recetas vacías se quitan."""
        recetas = []
        for r in self.recetas:
            ops = [o for o in r.operaciones if not drop(o)]
            if ops:
                recetas.append(Recipe(r.id, r.fecha, r.descripcion, r.origen, ops))
        return RecipeBook(self.mod, recetas)

    def operations(self) -> list[tuple[Recipe, Operation]]:
        return [(r, o) for r in self.recetas for o in r.operaciones]


# ===================================================================== campos


def _key(part: str) -> int:
    if part.startswith("0x"):
        try:
            return int(part, 16)
        except ValueError:
            pass
    return name_hash(part)


def get_field(root: RgdTable, campo: str) -> object:
    t: object = root
    for part in campo.split("/"):
        if not isinstance(t, RgdTable):
            return None
        t = t.get(_key(part))
    return t


def set_field(root: RgdTable, campo: str, value: object) -> None:
    parts = campo.split("/")
    t = root
    for part in parts[:-1]:
        nxt = t.get(_key(part))
        if not isinstance(nxt, RgdTable):
            raise KeyError(f"no existe la tabla '{part}' en {campo}")
        t = nxt
    k = _key(parts[-1])
    if k in t:
        t.set_typed(k, t.type_of(k), value)
    else:
        t[k] = value


def del_field(root: RgdTable, campo: str) -> None:
    """Quita un campo (si está)."""
    parts = campo.split("/")
    t = get_field(root, "/".join(parts[:-1])) if len(parts) > 1 else root
    if isinstance(t, RgdTable) and _key(parts[-1]) in t:
        del t[_key(parts[-1])]


def _same(a: object, b: object) -> bool:
    if isinstance(a, float) and isinstance(b, (float, int)) and not isinstance(b, bool):
        return math.isclose(a, float(b), rel_tol=1e-6, abs_tol=1e-6)
    return a == b


# ===================================================================== volver a aplicar


@dataclass
class ReapplyRow:
    recipe: str
    operation: Operation
    applied: bool
    note: str = ""


@dataclass
class ReapplyPlan:
    plan: ChangePlan
    rows: list[ReapplyRow] = field(default_factory=list)

    @property
    def skipped(self) -> list[ReapplyRow]:
        return [r for r in self.rows if not r.applied]


def original_entry(index: Index, path: str, patch_module: str):
    """La versión de un archivo que está debajo del parche (la del mod o el juego)."""
    return next((e for e in index.versions(path) if e.source.module.lower() != patch_module.lower()), None)


def original_source(index: Index, path: str, patch, book: RecipeBook | None = None):
    """La versión original de un archivo: la que hay debajo del parche o, si es una copia creada en el
    parche (armas duplicadas), la del archivo del que se copió según la receta `copiar`. None si no hay."""
    path = vpaths.normalize(path)
    e = original_entry(index, path, patch.name)
    if e is not None:
        return e
    if book is None:
        book = RecipeBook.load(patch.recipes_path, patch.base)
    src = next((vpaths.normalize(str(o.valor)) for _r, o in book.operations()
                if o.op == "copiar" and vpaths.normalize(o.archivo) == path), None)
    return original_entry(index, src, patch.name) if src else None


def plan_reapply(index: Index, patch, book: RecipeBook) -> ReapplyPlan:
    """Rehace los archivos del parche desde el original aplicando todas las recetas en orden."""
    rp = ReapplyPlan(patch.plan("Volver a aplicar las recetas"))
    trabajo: dict[str, RgdFile] = {}
    originales: dict[str, bytes | None] = {}
    nombres: dict[str, str] = {}

    def cargar(path: str) -> RgdFile | None:
        if path in trabajo:
            return trabajo[path]
        e = original_entry(index, path, patch.name)
        if e is None:
            return None
        data = e.read()
        originales[path] = data
        nombres[path] = e.original
        trabajo[path] = RgdFile.parse(data, source=path)
        return trabajo[path]

    textos = []
    for recipe, op in book.operations():
        if op.op == "texto":
            textos.append((recipe, op))
            continue
        if op.op == "traer":   # el archivo del parche es el único que hay; se deja como está
            rp.rows.append(ReapplyRow(recipe.id, op, True))
            continue
        path = vpaths.normalize(op.archivo)
        try:
            if op.op == "copiar":
                if original_entry(index, path, patch.name) is not None:
                    rp.rows.append(ReapplyRow(recipe.id, op, False, "el mod original ya trae un archivo con ese "
                                                                    "nombre; no se pisa"))
                    continue
                src = cargar(vpaths.normalize(str(op.valor)))
                if src is None:
                    rp.rows.append(ReapplyRow(recipe.id, op, False, f"ya no existe {op.valor}"))
                    continue
                trabajo[path] = RgdFile.parse(src.to_bytes(), source=path)
                originales[path] = None
                nombres[path] = op.archivo
                rp.rows.append(ReapplyRow(recipe.id, op, True))
                continue
            rgd = cargar(path)
            if rgd is None:
                rp.rows.append(ReapplyRow(recipe.id, op, False, "el archivo ya no existe en el mod"))
                continue
            actual = get_field(rgd.root, op.campo)
            if op.op == "quitar":
                if actual is not None and not isinstance(actual, RgdTable) and not _same(actual, op.antes):
                    rp.rows.append(ReapplyRow(recipe.id, op, False, f"el original cambió: ahora vale {actual!r}; "
                                                                    "no se quita"))
                    continue
                del_field(rgd.root, op.campo)
                rp.rows.append(ReapplyRow(recipe.id, op, True))
                continue
            if not _same(actual, op.antes):
                rp.rows.append(ReapplyRow(recipe.id, op, False, f"el original cambió: ahora vale {actual!r} y la "
                                                                f"receta esperaba {op.antes!r}; no se pisa"))
                continue
            nuevo = round(float(actual) * float(op.valor), 3) if op.op == "multiplicar" else op.valor
            set_field(rgd.root, op.campo, nuevo)
            rp.rows.append(ReapplyRow(recipe.id, op, True))
        except Exception as e:  # una operación rota no corta el resto
            rp.rows.append(ReapplyRow(recipe.id, op, False, f"{type(e).__name__}: {e}"))

    for path, rgd in trabajo.items():
        data = rgd.to_bytes()
        rel = patch.data_rel(nombres[path])
        en_parche = (patch.folder / rel).is_file()
        if originales[path] is not None and data == originales[path]:
            if en_parche:  # nada que cambiar: que se vea el original
                rp.plan.delete(rel)
            continue
        rp.plan.write(rel, data)
    if textos:
        from dawn_tool.texts.catalog import TextCatalog, reapply_texts
        reapply_texts(TextCatalog.load(index.resolved), patch, textos, rp)
    return rp


# ===================================================================== diferencias → recetas


def diff_operations(path: str, before: bytes, after: bytes, label=None) -> tuple[list[Operation], list[str]]:
    """Operaciones `fijar` que llevan de `before` a `after` (para traer cambios hechos sin receta)."""
    a = {p: v for p, _t, v in RgdFile.parse(before, source=path).root.walk() if not isinstance(v, RgdTable)}
    b = {p: v for p, _t, v in RgdFile.parse(after, source=path).root.walk() if not isinstance(v, RgdTable)}
    lab = label or (lambda h: f"0x{h:08x}")
    ops: list[Operation] = []
    avisos: list[str] = []
    for p in sorted(set(a) | set(b)):
        campo = "/".join(lab(h) for h in p)
        if p not in b:
            avisos.append(f"{path}: se quitó el campo {campo}; no se puede guardar como receta.")
        elif p not in a or not _same(a[p], b[p]):
            v = b[p]
            if not isinstance(v, (float, int, bool, str)):
                avisos.append(f"{path}: el campo {campo} tiene un tipo que las recetas no guardan.")
                continue
            ops.append(Operation(path, "fijar", campo, v, a.get(p), v))
    return ops, avisos
