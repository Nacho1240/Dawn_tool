"""Copia con renombrado y renumeración (fase (b)) e integración al menú de construcción (fase (c)).

Todo se escribe en el mod de parches del destino, en un solo plan (vista previa,
respaldo y deshacer), con una receta:

- **Trasplante** (`plan_transplant`): se copian los archivos que faltan en el destino y los que chocan.
  - Un archivo que choca se copia con otro nombre (`<prefijo>_<nombre>`) si lo nombra un RGD (datos,
    modelos, iconos y eventos); las referencias de los RGD copiados se actualizan. Los que nombra un
    modelo o un evento (texturas, efectos, sonidos) no se pueden renombrar sin editar ese archivo: se usa
    la versión del destino y se avisa.
  - Los textos que faltan se agregan con su ID si el rango de un `.ucs` del destino lo admite; los que
    chocan (el destino usa el ID para otro texto) y los que no caben se renumeran a IDs libres del `.ucs`
    principal del destino. Con `texts="destino"`, los que chocan se quedan con el texto del destino (útil
    cuando el destino ya trae la traducción del mismo texto).
  - Receta: una operación `traer` por archivo y `texto` por cada texto.
- **Clonado** (`plan_clone`): copia el squad (y, si se pide, sus entidades) con un nombre nuevo dentro del
  mismo mod, con recetas `copiar` y `fijar`, que «Volver a aplicar las recetas» sabe rehacer.
- **Integración** (`production`): agrega la unidad nueva a un edificio del destino, como el editor del árbol.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from dawn_tool.attrib.unit import race_of
from dawn_tool.errors import DawnToolError
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.index.indexer import Index
from dawn_tool.patch.recipes import Operation, RecipeBook, new_recipe
from dawn_tool.transplant import analysis as A
from dawn_tool.transplant import deps as D
from dawn_tool.vfs import paths as vpaths

# Tipos de archivo que se pueden renombrar: los nombra un RGD y el RGD se reescribe.
_RENOMBRABLES = (D.DATOS, D.MODELO, D.ICONO, D.EVENTO)


@dataclass
class CopyPlan:
    src: Index
    dst: Index
    files: list[tuple[str, str]] = field(default_factory=list)   # (ruta en el origen, ruta en el destino)
    renames: dict[str, str] = field(default_factory=dict)         # solo los renombrados
    kept: list[str] = field(default_factory=list)                 # chocan y se usa la versión del destino
    text_ids: dict[int, int] = field(default_factory=dict)        # ID del origen → ID nuevo en el destino
    new_texts: dict[object, dict[int, str]] = field(default_factory=dict)   # UcsDoc → {ID: texto}
    warnings: list[str] = field(default_factory=list)
    clone: bool = False
    description: str = ""
    drop_broken: bool = True    # quitar los requisitos que apuntan a algo que el destino no tiene
    dropped: list[str] = field(default_factory=list)   # 'archivo: requisito' quitados (se llena en build_plan)

    @property
    def text_count(self) -> int:
        return sum(len(v) for v in self.new_texts.values())

    def summary(self) -> str:
        s = (f"{len(self.files)} archivos al parche ({len(self.renames)} con otro nombre), "
             f"{self.text_count} textos nuevos ({len(self.text_ids)} renumerados)")
        if self.kept:
            s += f"; {len(self.kept)} chocan y se usa la versión del destino"
        return s + "."


# ============================================================ nombres


def _stem(path: str) -> str:
    return re.sub(r"\.[^./]+$", "", vpaths.name(path))


def _renamed(path: str, new_stem: str) -> str:
    folder, name = vpaths.parent(path), vpaths.name(path)
    ext = name[len(_stem(path)):]
    return f"{folder}/{new_stem}{ext}" if folder else new_stem + ext


def rename_value(value: str, old: str, new: str) -> str | None:
    """Cambia en una referencia (`'weapon\\\\x.lua'`, `'Races/Orden/Troops/x'`, `'x'`) el nombre del archivo
    `old` por el de `new` (rutas). None si la referencia no termina en ese nombre."""
    v = value.strip()
    last = re.split(r"[\\/]", v)[-1]
    base = re.sub(r"\.(lua|rgd|events|whm|tga|dds)$", "", last, flags=re.IGNORECASE)
    if base.lower() != _stem(old).lower():
        return None
    return v[:len(v) - len(last)] + _stem(new) + last[len(base):]


def _free_path(path: str, stem: str, taken) -> str:
    cand, n = _renamed(path, stem), 2
    while taken(cand):
        cand, n = _renamed(path, f"{stem}_{n}"), n + 1
    return cand


def default_prefix(mod: str) -> str:
    """'Inquisition_Daemonhunt' → 'inquisition'."""
    w = re.findall(r"[a-z0-9]+", mod.lower())
    return w[0] if w else "trasplante"


# ============================================================ trasplante


def main_doc(cat):
    """El .ucs propio del destino con más textos, donde van los IDs nuevos."""
    docs = [d for d in cat.loaded if not d.game]
    if not docs:
        raise DawnToolError("El mod de destino no tiene un .ucs propio que se cargue: no hay dónde poner los textos "
                            "nuevos. Crea uno con el gestor de textos.")
    return max(docs, key=lambda d: len(d.ucs.ids()))


def plan_transplant(an: A.Analysis, src: Index, dst: Index, dst_cat, *, prefix: str,
                    texts: str = "renumerar", drop_broken: bool = True) -> CopyPlan:
    """Qué se copia y con qué nombre. `an` sale de analysis.analyze con los catálogos de textos."""
    prefix = re.sub(r"[^a-z0-9_]", "_", prefix.strip().lower()).strip("_")
    if not prefix:
        raise DawnToolError("Falta el prefijo para los archivos que chocan.")
    cp = CopyPlan(src, dst, description=f"Trasplante de {', '.join(_stem(r) for r in an.tree.roots)} desde {an.src}",
                  drop_broken=drop_broken)
    copiar = [f for f in an.files if f.status in (A.FALTA, A.CHOCA)]
    tomados = set()

    def ocupado(p: str) -> bool:
        return p in dst or p in src or p in tomados

    # 1) los que chocan: renombrar o quedarse con el del destino
    for f in copiar:
        if f.status != A.CHOCA:
            continue
        padre = an.tree.files[f.dep.path].parent
        if f.dep.path.startswith(D.ICON_OFF):
            continue        # el ícono gris sigue el nombre del normal (paso 2)
        if f.dep.kind in _RENOMBRABLES and padre.endswith(".rgd") and not f.dep.path.startswith("sound/"):
            nuevo = _free_path(f.dep.path, f"{prefix}_{_stem(f.dep.path)}", ocupado)
            cp.renames[f.dep.path] = nuevo
            tomados.add(nuevo)
        else:
            cp.kept.append(f.dep.path)
    # 2) los hermanos de un renombrado (el .whe y el .lua de un modelo, las variantes de un icono) van con él
    #    (y el ícono gris de ingame_disabled, con el mismo nombre que el normal)
    for f in copiar:
        p = f.dep.path
        if p in cp.renames or p in cp.kept:
            continue
        for viejo, nuevo in list(cp.renames.items()):
            if vpaths.parent(D.enabled_twin(p)) == vpaths.parent(viejo) and (
                    _stem(p) == _stem(viejo) or _stem(p).startswith(_stem(viejo) + "__")):
                cp.renames[p] = _renamed(p, _stem(nuevo) + _stem(p)[len(_stem(viejo)):])
                break
        else:
            if f.status == A.CHOCA and p.startswith(D.ICON_OFF):
                cp.kept.append(p)
    for f in copiar:
        if f.dep.path not in cp.kept:
            cp.files.append((f.dep.path, cp.renames.get(f.dep.path, f.dep.path)))
    if cp.kept:
        cp.warnings.append(f"{len(cp.kept)} archivos (texturas, efectos o sonidos) chocan con otra versión del "
                           f"destino y los nombra un modelo o un evento, que no se reescribe: se usa la versión "
                           f"del destino, así que pueden verse o sonar distinto. Por ejemplo: {cp.kept[0]}.")

    # 3) textos
    if an.texts:
        main = main_doc(dst_cat)
        renumerar: list[int] = []
        for t in an.texts:
            if t.status == A.TEXTO_CHOCA and texts == "renumerar":
                renumerar.append(t.id)
            elif t.status == A.TEXTO_FALTA:
                owner = dst_cat.owner(t.id)
                if owner is not None and not owner.game:
                    cp.new_texts.setdefault(owner, {})[t.id] = t.text
                elif owner is None and dst_cat.can_hold(main, {t.id}) is None:
                    cp.new_texts.setdefault(main, {})[t.id] = t.text
                else:
                    renumerar.append(t.id)
        sin = sum(1 for t in an.texts if t.status == A.TEXTO_SIN)
        if sin:
            cp.warnings.append(f"{sin} textos que usan los archivos tampoco existen en el origen; se dejan igual.")
        if renumerar:
            libres = dst_cat.free_ids(main, len(renumerar), start=main.hi + 1)
            if len(libres) < len(renumerar):
                raise DawnToolError(f"No hay {len(renumerar)} IDs libres después del rango de {main.label}: "
                                    f"chocaría con otro .ucs. Libera IDs con el gestor de textos.")
            por_id = {t.id: t.text for t in an.texts}
            for viejo, nuevo in zip(renumerar, libres):
                cp.text_ids[viejo] = nuevo
                cp.new_texts.setdefault(main, {})[nuevo] = por_id[viejo]
    broken = an.broken_requirements
    if broken:
        n = len({r.ref.target or r.ref.value for r in broken})
        if drop_broken:
            cp.warnings.append(f"{n} requisitos apuntan a algo que el destino no tiene y se quitan de la copia: con "
                               f"ellos el juego no arranca («Fatal Data Error»). Revisa después en «Árbol» si hace "
                               f"falta poner otros.")
        else:
            cp.warnings.append(f"{n} requisitos apuntan a algo que el destino no tiene: así EL JUEGO NO ARRANCA "
                               f"(«Fatal Data Error») hasta quitarlos o cambiarlos con el editor del árbol.")
    return cp


# ============================================================ clonado


def plan_clone(index: Index, root: str, new_name: str, *, entities: bool = True,
               display: str | None = None, cat=None) -> CopyPlan:
    """Clona un squad (o una entidad) con el nombre de archivo `new_name` en el mismo mod. Con `entities`,
    también las entidades del squad (`<entidad>_<sufijo>`, donde el sufijo es lo que `new_name` agrega al
    nombre original, o `new_name` entero). Con `display`, la copia tiene un nombre visible nuevo."""
    root = vpaths.normalize(root)
    if root not in index:
        raise DawnToolError(f"{root} no existe.")
    new = re.sub(r"[^a-z0-9_]", "_", new_name.strip().lower().removesuffix(".rgd")).strip("_")
    if not new or new == _stem(root):
        raise DawnToolError("Pon un nombre de archivo nuevo, distinto del original.")
    cp = CopyPlan(index, index, clone=True, description=f"Clonar {_stem(root)} como {new}")
    destino = _renamed(root, new)
    if destino in index:
        raise DawnToolError(f"Ya existe {destino}.")
    cp.renames[root] = destino
    viejo = _stem(root)
    sufijo = new[len(viejo):].strip("_") if new.startswith(viejo) else new
    if entities and root.startswith("attrib/sbps/"):
        tree = D.build(index, [root], max_files=50)
        for d in tree.files.values():
            if d.parent == root and d.path.startswith("attrib/ebps/"):
                ent = _renamed(d.path, f"{_stem(d.path)}_{sufijo}")
                if ent in index:
                    raise DawnToolError(f"Ya existe {ent}: elige otro nombre.")
                cp.renames[d.path] = ent
    cp.files = list(cp.renames.items())
    if display:
        if cat is None:
            raise DawnToolError("Para el nombre visible hace falta el catálogo de textos.")
        squad = RgdFile.parse(index.read(root), source=root)
        viejo_id = _screen_name_id(squad.root)
        if viejo_id is None:
            raise DawnToolError(f"{_stem(root)} no tiene screen_name_id: no se le puede dar un nombre visible.")
        main = main_doc(cat)
        [nuevo_id] = cat.free_ids(main, 1, start=main.hi + 1) or [None]
        if nuevo_id is None:
            raise DawnToolError(f"No hay IDs libres después del rango de {main.label}.")
        cp.text_ids[viejo_id] = nuevo_id
        cp.new_texts[main] = {nuevo_id: display}
    return cp


def _screen_name_id(root: RgdTable) -> int | None:
    from dawn_tool.formats.rgd_hash import name_hash
    h = name_hash("screen_name_id")
    for fp, _t, v in root.walk():
        if fp[-1] == h and isinstance(v, str) and D._TEXT_ID.match(v.strip()) and int(v.strip()[1:]):
            return int(v.strip()[1:])
    return None


# ============================================================ escritura


def rewrite_rgd(data: bytes, path: str, finder, race: str, renames: dict[str, str],
                text_ids: dict[int, int], broken=None) -> tuple[RgdFile, list[tuple[tuple[int, ...], object, object]]]:
    """El RGD con las referencias a archivos renombrados y los IDs de texto cambiados; y la lista de cambios
    (ruta de hashes, antes, después). Con `broken(destino)` → True, la ranura de ese requisito se vacía
    (`$REF` a required_none y sin sus campos, porque el juego lee los campos aunque el `$REF` diga otra cosa);
    esos cambios van con `después` = None para los campos quitados."""
    rgd = RgdFile.parse(data, source=path)
    cambios = []
    vaciar: list[tuple[int, ...]] = []
    for fp, t, v in list(rgd.root.walk()):
        if not isinstance(v, str):
            continue
        cat, targets = D.resolve_value(finder, fp, v, race)
        if cat == D.REQ and broken is not None and broken(targets[0] if targets else None):
            if fp[:-1] not in vaciar:
                vaciar.append(fp[:-1])
            continue
        nuevo = None
        if cat == D.TEXT and int(targets[0]) in text_ids:
            nuevo = f"${text_ids[int(targets[0])]}"
        elif cat in (D.REF, D.REQ):
            for tg in targets:
                if tg in renames:
                    nuevo = rename_value(v, tg, renames[tg])
                    if nuevo is not None:
                        break
        if nuevo is not None and nuevo != v:
            tabla = rgd.root
            for h in fp[:-1]:
                tabla = tabla[h]
            tabla.set_typed(fp[-1], t, type(v)(nuevo))
            cambios.append((fp, v, nuevo))
    from dawn_tool.formats.rgd_hash import name_hash
    from dawn_tool.tech.edit import NONE_REF
    ref, disp = name_hash("$REF"), name_hash("is_display_requirement")
    for slot in vaciar:
        tabla = rgd.root
        for h in slot:
            tabla = tabla[h]
        for h in list(tabla.hashes()):
            if h not in (ref, disp):
                cambios.append((slot + (h,), tabla[h], None))
                del tabla[h]
        antes = tabla.get(ref)
        if antes != NONE_REF:
            if ref in tabla:
                tabla.set_typed(ref, tabla.type_of(ref), NONE_REF)
            else:
                tabla[ref] = NONE_REF
            cambios.append((slot + (ref,), antes, NONE_REF))
    return rgd, cambios


def build_plan(cp: CopyPlan, patch, dst_cat=None, *, label=None, production: list[tuple[str, str]] = ()):
    """El ChangePlan con los archivos, los textos y la receta. `production`: pares (edificio del destino,
    ruta nueva de la unidad) que se agregan a su menú (fase (c))."""
    from dawn_tool.texts.catalog import text_changes

    lab = label or (lambda h: f"0x{h:08x}")
    finder = D._Finder(cp.src)
    plan = patch.plan(cp.description)
    ops: list[Operation] = []
    copiados = {s for s, _d in cp.files}
    broken = None
    if cp.drop_broken and not cp.clone:
        def broken(target):
            return target is None or (target not in cp.dst and target not in copiados)
    cp.dropped = []
    pendientes: dict[str, tuple[str, bytes]] = {}    # ruta → (nombre en el parche, datos); se escriben al final
    for s, d in cp.files:
        e = cp.src.winner(s)
        if e is None:
            continue
        nombre = e.original if d == s else _renamed(e.original.replace("\\", "/"), _stem(d))
        data = e.read()
        if s.endswith(".rgd"):
            rgd, cambios = rewrite_rgd(data, s, finder, race_of(s), cp.renames, cp.text_ids, broken)
            if cambios:
                data = rgd.to_bytes()
            cp.dropped += [f"{d}: {'/'.join(lab(h) for h in fp)} = {a}" for fp, a, b in cambios
                           if b is None and isinstance(a, str) and a.strip()]
            if cp.clone:
                ops.append(Operation(d, "copiar", valor=s))
                ops += [Operation(d, "fijar", "/".join(lab(h) for h in fp), b, a, b) if b is not None
                        else Operation(d, "quitar", "/".join(lab(h) for h in fp), None, a, None)
                        for fp, a, b in cambios]
        if not cp.clone:
            ops.append(Operation(d, "traer", valor=f"{cp.src.resolved.name}:{s}"))
        pendientes[d] = (nombre, data)
    # sin los _default de cada carpeta de sonido, el juego hace un pitido en vez de cada sonido
    for ruta, data in patch.missing_sound_defaults(cp.dst, [d for _s, d in cp.files], fallback=cp.src):
        plan.write(patch.data_rel(ruta), data)
        ops.append(Operation(ruta, "traer", valor=f"{cp.dst.resolved.name}:{ruta}"))
    for doc, cambios in cp.new_texts.items():
        target, data, text_ops, warnings = text_changes(dst_cat, patch, doc, cambios)
        plan.write(target, data)
        ops += text_ops
        for w in warnings:
            if w not in cp.warnings:
                cp.warnings.append(w)
    descripcion = cp.description
    if production:
        from dawn_tool.tech import tree as T
        from dawn_tool.tech.edit import TreeEditSession
        sesion = TreeEditSession(cp.dst, T.build(cp.dst))
        for d, (nombre, data) in pendientes.items():    # para revisar el botón de lo que se trae
            if d.startswith(("attrib/sbps/", "attrib/ebps/", "attrib/research/", "attrib/addons/")):
                sesion.preload(d, nombre, data)
        for edificio, unidad in production:
            kind = T.SQUAD if unidad.startswith("attrib/sbps/") else None
            if kind is None:
                raise DawnToolError("Solo se puede agregar un squad al menú de un edificio.")
            sesion.tree.nodes.setdefault(unidad, T.Node(unidad, kind, race_of(unidad)))
            sesion.add_production(edificio, unidad)
        for path in sesion.changed_files():
            if path in pendientes:
                pendientes[path] = (pendientes[path][0], sesion.files[path].to_bytes())
            else:
                plan.write(patch.data_rel(sesion.originals[path]), sesion.files[path].to_bytes())
        # en un trasplante, el cambio en un archivo traído ya va en el archivo (la receta «traer» lo cubre)
        ops += [o for c in sesion.changes for o in c.operations if cp.clone or o.archivo not in pendientes]
        descripcion += "; " + "; ".join(c.description for c in sesion.changes)
    for nombre, data in pendientes.values():
        plan.write(patch.data_rel(nombre), data)
    book = RecipeBook.load(patch.recipes_path, patch.base)
    origen = "clonado" if cp.clone else "trasplante"
    plan.write(patch.recipes_path.name, book.with_recipe(new_recipe(descripcion, origen, ops)).to_bytes())
    return plan
