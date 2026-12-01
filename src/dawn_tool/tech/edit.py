"""Editor del árbol tecnológico (herramienta 9, segunda parte).

Cambia qué produce un edificio y los requisitos de cualquier cosa del árbol. Los
cambios se juntan en una `TreeEditSession` y se guardan en el mod de parches
como recetas `fijar` (vista previa, respaldo y deshacer), así que sobreviven a
una actualización del mod con «Volver a aplicar las recetas».

- Producción: `spawner_ext/squad_table/squad_NN`, `research_ext/research_table/research_NN` y
  `addon_ext/addons/addon_NN`. Agregar usa la primera ranura vacía (o una nueva al final); quitar deja la
  ranura vacía (`""`), como las que trae el juego.
- Requisitos (`required_N`): cambiar el destino escribe el campo del tipo (`structure_name`,
  `research_name`…); quitar pone su `$REF` en `requirements\\required_none.lua` y **borra los demás campos**
  (recetas `quitar`): el juego no mira el `$REF`, lee los campos que haya, y un `research_name` que quedó en
  una ranura vacía da «Fatal Data Error» al arrancar. Una ranura `required_none`
  con campos sobrantes (de una versión anterior de Dawn Tool) también se puede «quitar» para limpiarla.
  Agregar usa una ranura `required_none`, escribe el `$REF` y los campos del tipo con los valores más comunes
  del mod y quita los que sobren de otro tipo.
- Las referencias se escriben como las del juego: `sbps\\races\\chaos\\chaos_havoc_squad.lua`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.patch.recipes import Operation, RecipeBook, del_field, get_field, new_recipe, set_field
from dawn_tool.tech import tree as T
from dawn_tool.vfs import paths as vpaths

PRODUCE_TABLE = {T.SQUAD: ("spawner_ext/squad_table", "squad"),
                 T.INVESTIGACION: ("research_ext/research_table", "research"),
                 T.ADDON: ("addon_ext/addons", "addon")}
REQ_ROOT = {T.EDIFICIO: "requirement_ext/requirements", T.SQUAD: "squad_requirement_ext/requirements",
            T.INVESTIGACION: "requirements", T.ADDON: "requirements"}
NONE_REF = "requirements\\required_none.lua"
# Botones del menú de un edificio por tipo: el ui_index_hint de las unidades no pasa de 12 en los mods
# revisados (docs/REFERENCIA.md). [probable: no se probó qué hace el juego con un 13]
BUTTONS = 12

# Tipos de requisito que se pueden agregar: campo del destino, tipo de nodo y los demás campos con sus
# valores más comunes en los mods revisados (ver docs/REFERENCIA.md, «Árbol tecnológico»).
REQ_TYPES = {
    "required_structure": ("structure_name", T.EDIFICIO, {}),
    "required_research": ("research_name", T.INVESTIGACION, {"research_must_not_be_complete": False,
                                                            "hide_the_button_when_failed": False}),
    "global_required_addon": ("global_addon_name", T.ADDON, {}),
    "local_required_addon": ("addon_name", T.ADDON, {"replace_when_done": False}),
    "required_squad": ("squad_name", T.SQUAD, {"min_count": 1.0}),
    "local_required_addon_exclusive": ("mutually_exclusive_with", T.ADDON, {}),
}
TARGET_FIELDS = {"structure_name", "structure_name_either", "structure_name_or", "required_structure_name",
                 "research_name", "research_name_either", "research_name_or", "global_addon_name", "addon_name",
                 "squad_name", "mutually_exclusive_with"}
_FIELD_NAME = {name_hash(n): n for n in TARGET_FIELDS | {
    "research_must_not_be_complete", "hide_the_button_when_failed", "replace_when_done", "min_count",
    "max_count", "max_squad_cap", "max_cumulative_squad_cap", "max_support_cap", "is_display_requirement",
    "$REF", "ui_name", "structure_ratio", "my_structure_count", "their_structure_count"}}
_SLOT_BASE = {name_hash("$REF"), name_hash("is_display_requirement")}
REQ_LABEL = {"required_structure": "edificio", "required_research": "investigación",
             "global_required_addon": "addon (en cualquier edificio)", "local_required_addon": "addon (en este edificio)",
             "required_squad": "squad", "local_required_addon_exclusive": "addon que lo excluye (en este edificio)"}


def ref_for(path: str, like: str | None = None) -> str:
    """'attrib/sbps/races/x/y.rgd' → 'sbps\\\\races\\\\x\\\\y.lua'. Con `like`, misma extensión que esa referencia."""
    p = vpaths.normalize(path).removeprefix("attrib/")
    ext = ".rgd" if like and like.lower().endswith(".rgd") else ".lua"
    return re.sub(r"\.rgd$", ext, p).replace("/", "\\")


@dataclass
class Change:
    description: str
    path: str
    operations: list[Operation]


@dataclass
class TreeEditSession:
    index: Index
    tree: T.TechTree
    files: dict[str, RgdFile] = field(default_factory=dict)
    originals: dict[str, str] = field(default_factory=dict)   # ruta → nombre original (mayúsculas)
    changes: list[Change] = field(default_factory=list)

    # ------------------------------------------------------------ archivos

    def _rgd(self, path: str) -> RgdFile:
        if path not in self.files:
            e = self.index.winner(path)
            if e is None:
                raise DawnToolError(f"{path} no existe.")
            self.files[path] = RgdFile.parse(e.read(), source=path)
            self.originals[path] = e.original
        return self.files[path]

    def preload(self, path: str, original: str, data: bytes) -> None:
        """Un archivo que todavía no está en el índice (lo trae un trasplante en el mismo plan)."""
        self.files[path] = RgdFile.parse(data, source=path)
        self.originals[path] = original

    def _peek(self, path: str) -> RgdFile | None:
        """Leer sin marcar el archivo para escribir."""
        if path in self.files:
            return self.files[path]
        e = self.index.winner(path)
        return RgdFile.parse(e.read(), source=path) if e is not None else None

    def changed_files(self) -> list[str]:
        """Los archivos con alguna operación, en orden."""
        return list(dict.fromkeys(o.archivo for c in self.changes for o in c.operations))

    def _fijar(self, path: str, campo: str, valor: object, ops: list[Operation]) -> None:
        rgd = self._rgd(path)
        antes = get_field(rgd.root, campo)
        if isinstance(antes, RgdTable):
            raise DawnToolError(f"{campo} es una tabla, no un valor.")
        set_field(rgd.root, campo, valor)
        ops.append(Operation(path, "fijar", campo, valor, antes, valor))

    def _table(self, path: str, campo: str) -> RgdTable | None:
        t = get_field(self._rgd(path).root, campo)
        return t if isinstance(t, RgdTable) else None

    # ------------------------------------------------------------ producción

    def add_production(self, building: str, item: str) -> Change:
        b, n = self.tree.nodes.get(building), self.tree.nodes.get(item)
        if b is None or b.kind != T.EDIFICIO:
            raise DawnToolError(f"{building} no es un edificio del árbol.")
        if n is None or n.kind not in PRODUCE_TABLE:
            raise DawnToolError(f"{item} no es un squad, investigación ni addon.")
        if item in b.produces:
            raise DawnToolError(f"{self.tree.label(building)} ya produce {self.tree.label(item)}.")
        tabla, base = PRODUCE_TABLE[n.kind]
        t = self._table(building, tabla)
        if t is None:
            raise DawnToolError(f"{self.tree.label(building)} no tiene la tabla {tabla}: no produce {n.kind}s. "
                                "Agregarle la extensión entera no está soportado.")
        usadas = {}
        for k in range(1, 61):
            v = get_field(t, f"{base}_{k:02d}")
            if v is not None:
                usadas[k] = v
        libre = next((k for k, v in sorted(usadas.items()) if isinstance(v, str) and not v.strip()), None)
        if libre is None:
            libre = max(usadas, default=0) + 1
        ejemplo = next((v for v in usadas.values() if isinstance(v, str) and v.strip()), None)
        ops: list[Operation] = []
        boton = self._free_button(b, n)     # revisa antes de cambiar nada: puede no haber espacio
        self._fijar(building, f"{tabla}/{base}_{libre:02d}", ref_for(item, ejemplo), ops)
        desc = f"{self.tree.label(building)} produce {self.tree.label(item)}"
        if boton is not None:
            path, campo, antes, nuevo = boton
            self._fijar(path, campo, float(nuevo), ops)
            desc += (f" (botón {nuevo}: el {int(antes)} ya lo usa otra cosa del edificio)" if antes
                     else f" (botón {nuevo})")
        b.produces.append(item)
        n.produced_by.append(building)
        ch = Change(desc, building, ops)
        self.changes.append(ch)
        return ch

    # ------------------------------------------------------------ ¿se puede jugar?

    def playability_warnings(self, item: str) -> list[str]:
        """Motivos para creer que un squad no es una unidad jugable, sino una pieza de una escena o de un
        script: su entidad no se mueve y no tiene armas ni transporte, y nada del árbol lo produce. Crear una
        así desde un edificio puede cerrar el juego. Lista vacía si no hay nada raro."""
        n = self.tree.nodes.get(item)
        if n is None or n.kind != T.SQUAD:
            return []
        loc = self._button_field(item)
        ent = self._peek(loc[0]) if loc else None
        if ent is None:
            return []
        velocidad = get_field(ent.root, "moving_ext/speed_max")
        quieta = not isinstance(velocidad, (int, float)) or velocidad <= 0
        armas = isinstance(get_field(ent.root, "combat_ext"), RgdTable)
        transporte = isinstance(get_field(ent.root, "squad_hold_ext"), RgdTable)
        if not quieta or armas or transporte:
            return []
        motivos = [f"{vpaths.name(loc[0])} no se mueve (velocidad máxima 0) y no tiene armas (combat_ext) "
                   "ni transporte (squad_hold_ext)"]
        if not n.produced_by and not n.summoned_by:
            motivos.append("ningún edificio ni habilidad del mod la produce")
        return motivos

    # ------------------------------------------------------------ posición del botón

    def fix_button(self, building: str, item: str) -> Change | None:
        """Para algo que el edificio ya produce: si su botón es el de otra cosa del edificio, lo pasa al primero
        libre. None si no hacía falta."""
        b, n = self.tree.nodes.get(building), self.tree.nodes.get(item)
        if b is None or n is None or item not in b.produces:
            raise DawnToolError("Ese edificio no produce eso.")
        boton = self._free_button(b, n)
        if boton is None:
            return None
        path, campo, antes, nuevo = boton
        ops: list[Operation] = []
        self._fijar(path, campo, float(nuevo), ops)
        ch = Change(f"{self.tree.label(item)} pasa al botón {nuevo} en {self.tree.label(building)}"
                    + (f" (el {antes} ya lo usaba otra cosa)" if antes else ""), building, ops)
        self.changes.append(ch)
        return ch

    def _button_field(self, node: str) -> tuple[str, str] | None:
        """(archivo, campo) del `ui_index_hint` de algo que produce un edificio: el de la entidad del squad,
        o el de la investigación o el addon."""
        n = self.tree.nodes.get(node)
        if n is None:
            return None
        if n.kind != T.SQUAD:
            return node, "ui_index_hint"
        sq = self._peek(node)
        e = get_field(sq.root, "squad_loadout_ext/trooper_base/type") if sq is not None else None
        if not isinstance(e, str) or not e.strip():
            return None
        try:
            ent = "attrib/" + re.sub(r"\.lua$", ".rgd", vpaths.normalize(e).removeprefix("attrib/"))
        except ValueError:
            return None
        return (ent, "ui_ext/ui_index_hint") if self._peek(ent) is not None else None

    def _button(self, node: str) -> int:
        loc = self._button_field(node)
        if loc is None:
            return 0
        f = self._peek(loc[0])
        v = get_field(f.root, loc[1]) if f is not None else None
        return int(v) if isinstance(v, (int, float)) and v > 0 else 0

    def _free_button(self, b: T.Node, n: T.Node) -> tuple[str, str, int, int] | None:
        """El botón de lo que se agrega no puede ser el de otra cosa del mismo tipo del edificio: con dos en
        la misma posición, y visibles a la vez, se ve uno solo. Devuelve (archivo, campo, botón anterior, botón
        nuevo), o None si el que tiene sirve. Un edificio tiene hasta BUTTONS botones por tipo."""
        loc = self._button_field(n.path)
        if loc is None:
            return None
        usados = {self._button(o) for o in b.produces
                  if o != n.path and o in self.tree.nodes and self.tree.nodes[o].kind == n.kind} - {0}
        actual = self._button(n.path)
        if actual and actual not in usados:
            return None
        libres = [k for k in range(1, BUTTONS + 1) if k not in usados]
        if not libres:
            raise DawnToolError(f"{self.tree.label(b.path)} ya usa sus {BUTTONS} botones de {n.kind}: "
                                f"{self.tree.label(n.path)} no tendría dónde aparecer. Quita algo de ese edificio "
                                "antes.")
        return loc[0], loc[1], actual, libres[0]

    def remove_production(self, building: str, item: str) -> Change:
        b, n = self.tree.nodes.get(building), self.tree.nodes.get(item)
        if b is None or n is None or item not in b.produces:
            raise DawnToolError("Ese edificio no produce eso.")
        tabla, base = PRODUCE_TABLE[n.kind]
        t = self._table(building, tabla)
        ops: list[Operation] = []
        for k in range(1, 61):
            v = get_field(t, f"{base}_{k:02d}") if t is not None else None
            if isinstance(v, str) and v.strip() and _same_target(v, item):
                self._fijar(building, f"{tabla}/{base}_{k:02d}", "", ops)
        if not ops:
            raise DawnToolError(f"No se encontró {self.tree.label(item)} en la tabla de {self.tree.label(building)}.")
        b.produces.remove(item)
        if building in n.produced_by:
            n.produced_by.remove(building)
        ch = Change(f"{self.tree.label(building)} deja de producir {self.tree.label(item)}", building, ops)
        self.changes.append(ch)
        return ch

    # ------------------------------------------------------------ requisitos

    def _req_root(self, node: str) -> str:
        n = self.tree.nodes.get(node)
        if n is None:
            raise DawnToolError(f"{node} no está en el árbol.")
        return REQ_ROOT[n.kind]

    def requirement_slots(self, node: str) -> list[tuple[int, str, RgdTable]]:
        """(N, tipo, tabla) de cada `required_N` del nodo, en orden."""
        t = self._table(node, self._req_root(node))
        out = []
        if t is None:
            return out
        for k in range(1, 41):
            r = get_field(t, f"required_{k}")
            if isinstance(r, RgdTable):
                ref = get_field(r, "$REF")
                tipo = vpaths.name(vpaths.normalize(ref)).removesuffix(".lua") if isinstance(ref, str) and ref else "?"
                out.append((k, tipo, r))
        return out

    def set_requirement_target(self, node: str, slot: int, target: str) -> Change:
        tipo = dict((k, t) for k, t, _r in self.requirement_slots(node)).get(slot)
        if tipo not in REQ_TYPES:
            raise DawnToolError(f"El requisito {slot} es de tipo «{tipo}»: solo se cambia el destino de "
                                f"{', '.join(REQ_LABEL[t] for t in REQ_TYPES)}.")
        campo, kind, _defaults = REQ_TYPES[tipo]
        n = self.tree.nodes.get(target)
        if n is None or n.kind != kind:
            raise DawnToolError(f"El requisito pide un {kind} y {target} no lo es.")
        root = self._req_root(node)
        viejo = get_field(self._rgd(node).root, f"{root}/required_{slot}/{campo}")
        ops: list[Operation] = []
        self._fijar(node, f"{root}/required_{slot}/{campo}", ref_for(target, viejo if isinstance(viejo, str)
                                                                     else None), ops)
        ch = Change(f"{self.tree.label(node)}: el requisito {slot} pasa a ser {self.tree.label(target)}", node, ops)
        self.changes.append(ch)
        return ch

    def _quitar(self, path: str, campo: str, ops: list[Operation]) -> None:
        rgd = self._rgd(path)
        antes = get_field(rgd.root, campo)
        if antes is None:
            return
        del_field(rgd.root, campo)
        ops.append(Operation(path, "quitar", campo, None, antes, None))

    def _vaciar_ranura(self, node: str, base: str, conservar: set[str], ops: list[Operation]) -> None:
        """Quita de la ranura todos los campos salvo `$REF`, `is_display_requirement` y `conservar`. El juego
        no mira el `$REF`: lee los campos que haya (comprobado: un `research_name` que quedó en una ranura
        `required_none` dio «Fatal Data Error» al arrancar)."""
        t = get_field(self._rgd(node).root, base)
        if not isinstance(t, RgdTable):
            return
        guardar = {name_hash(n) for n in {"$REF", "is_display_requirement"} | conservar}
        for h in list(t.hashes()):
            if h not in guardar:
                self._quitar(node, f"{base}/{_FIELD_NAME.get(h, f'0x{h:08x}')}", ops)

    def leftover_slots(self, node: str) -> list[int]:
        """Ranuras `required_none` con campos de otro requisito que quedaron: el juego los sigue leyendo."""
        return [k for k, t, r in self.requirement_slots(node)
                if t == "required_none" and any(h not in _SLOT_BASE for h in r.hashes())]

    def remove_requirement(self, node: str, slot: int) -> Change:
        if slot not in {k for k, t, _r in self.requirement_slots(node) if t != "required_none"} \
                and slot not in self.leftover_slots(node):
            raise DawnToolError(f"No hay un requisito {slot} que quitar.")
        ops: list[Operation] = []
        base = f"{self._req_root(node)}/required_{slot}"
        if get_field(self._rgd(node).root, f"{base}/$REF") != NONE_REF:
            self._fijar(node, f"{base}/$REF", NONE_REF, ops)
        self._vaciar_ranura(node, base, set(), ops)
        ch = Change(f"{self.tree.label(node)}: se quita el requisito {slot}", node, ops)
        self.changes.append(ch)
        return ch

    def add_requirement(self, node: str, tipo: str, target: str, *, values: dict | None = None,
                        description: str | None = None) -> Change:
        """Requisito nuevo en una ranura libre. `values` fija otros campos del requisito (por ejemplo
        `research_must_not_be_complete`), por encima de los valores comunes del tipo."""
        if tipo not in REQ_TYPES:
            raise DawnToolError(f"Tipo de requisito desconocido: {tipo}.")
        campo, kind, defaults = REQ_TYPES[tipo]
        n = self.tree.nodes.get(target)
        if n is None or n.kind != kind:
            raise DawnToolError(f"Un requisito de {REQ_LABEL[tipo]} tiene que apuntar a un {kind}.")
        libres = [k for k, t, _r in self.requirement_slots(node) if t == "required_none"]
        if not libres:
            raise DawnToolError(f"{self.tree.label(node)} no tiene ranuras de requisito libres (required_N con "
                                "required_none). Quita uno antes.")
        k = libres[0]
        base = f"{self._req_root(node)}/required_{k}"
        ops: list[Operation] = []
        self._fijar(node, f"{base}/$REF", f"requirements\\{tipo}.lua", ops)
        self._fijar(node, f"{base}/{campo}", ref_for(target), ops)
        # una ranura reusada puede traer campos de un requisito anterior de otro tipo: se quitan, porque el juego
        # los lee aunque el $REF diga otra cosa
        self._vaciar_ranura(node, base, {campo} | set(defaults) | set(values or {}), ops)
        for c, v in defaults.items():
            if get_field(self._rgd(node).root, f"{base}/{c}") is None:
                self._fijar(node, f"{base}/{c}", v, ops)
        for c, v in (values or {}).items():
            self._fijar(node, f"{base}/{c}", v, ops)
        if get_field(self._rgd(node).root, f"{base}/is_display_requirement") is None:
            self._fijar(node, f"{base}/is_display_requirement", True, ops)
        ch = Change(description or f"{self.tree.label(node)}: nuevo requisito de {REQ_LABEL[tipo]} "
                                   f"{self.tree.label(target)}", node, ops)
        self.changes.append(ch)
        return ch

    def add_exclusion(self, node: str, target: str, *, mutual: bool = True) -> list[Change]:
        """Que `node` quede descartado si se elige `target` (y, con `mutual`, al revés), como hace el juego:

        - `target` es una investigación: requisito `required_research` con `research_must_not_be_complete` y
          `hide_the_button_when_failed` (así ocultan los mods las opciones que descarta una elección). Vale
          para cualquier cosa del árbol.
        - los dos son addons: `local_required_addon_exclusive` con `mutually_exclusive_with`. Solo cuenta en el
          mismo edificio.
        La exclusión mutua entre dos cosas que no son ni investigaciones ni addons no existe en el juego."""
        a, b = self.tree.nodes.get(node), self.tree.nodes.get(target)
        if a is None or b is None:
            raise DawnToolError("Los dos tienen que estar en el árbol.")
        if node == target:
            raise DawnToolError("Algo no se puede excluir a sí mismo.")
        cambios = []
        pares = [(node, target)] + ([(target, node)] if mutual else [])
        for x, y in pares:   # validar todo antes de cambiar nada
            nx, ny = self.tree.nodes[x], self.tree.nodes[y]
            if not (ny.kind == T.INVESTIGACION or (nx.kind == T.ADDON and ny.kind == T.ADDON)):
                if x == node:
                    raise DawnToolError("Solo se puede excluir con una investigación (para cualquier cosa) o entre "
                                        "dos addons. Para dos unidades o edificios, crea una investigación que elija "
                                        "entre ellos.")
                raise DawnToolError(f"La exclusión al revés no es posible: {self.tree.label(y)} no es una "
                                    "investigación ni un addon. Desmarca «en los dos sentidos».")
            if not any(t == "required_none" for _k, t, _r in self.requirement_slots(x)):
                raise DawnToolError(f"{self.tree.label(x)} no tiene ranuras de requisito libres. Quita uno antes.")
        for x, y in pares:
            nx, ny = self.tree.nodes[x], self.tree.nodes[y]
            if ny.kind == T.INVESTIGACION:
                cambios.append(self.add_requirement(
                    x, "required_research", y,
                    values={"research_must_not_be_complete": True, "hide_the_button_when_failed": True},
                    description=f"{self.tree.label(x)}: se descarta si se investiga {self.tree.label(y)}"))
            elif nx.kind == T.ADDON and ny.kind == T.ADDON:
                cambios.append(self.add_requirement(
                    x, "local_required_addon_exclusive", y,
                    description=f"{self.tree.label(x)}: se descarta si se construye {self.tree.label(y)}"))
        return cambios

    # ------------------------------------------------------------ guardar

    def plan(self, patch):
        """Plan que escribe en el parche los archivos cambiados y una receta con todas las operaciones."""
        if not self.changes:
            raise DawnToolError("No hay cambios en el árbol.")
        desc = (self.changes[0].description if len(self.changes) == 1
                else f"Árbol tecnológico: {len(self.changes)} cambios")
        plan = patch.plan(desc)
        for path in self.changed_files():
            plan.write(patch.data_rel(self.originals[path]), self.files[path].to_bytes())
        ops = [o for c in self.changes for o in c.operations]
        book = RecipeBook.load(patch.recipes_path, patch.base)
        plan.write(patch.recipes_path.name, book.with_recipe(new_recipe(desc, "árbol tecnológico", ops)).to_bytes())
        return plan


def _same_target(ref: str, path: str) -> bool:
    try:
        r = vpaths.normalize(ref)
    except ValueError:
        return False
    r = re.sub(r"\.(lua|rgd)$", "", r)
    p = vpaths.normalize(path).removeprefix("attrib/").removesuffix(".rgd")
    return r == p or vpaths.name(r) == vpaths.name(p)
