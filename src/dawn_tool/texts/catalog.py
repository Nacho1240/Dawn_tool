"""Gestor de textos `.ucs` (herramienta 7): qué carga el juego, IDs libres, textos que faltan y edición.

El juego carga los `.ucs` de `<ModFolder>\\Locale\\<idioma>` de cada módulo en
el orden de prioridad (el mod primero) y después los de `Engine`. Un archivo no
se carga si su rango de IDs (mínimo–máximo) se cruza con el de otro ya cargado,
aunque no repitan ningún ID (comprobado con el log del 2026-11-30; ver
docs/REFERENCIA.md). Por eso:

- una copia completa de un `.ucs` en un módulo de más prioridad (el mod de
  parches) lo reemplaza: la copia se carga primero y el original choca;
- un texto nuevo tiene que ir en el archivo cuyo rango lo cubre, o en uno que
  pueda crecer sin cruzarse con otro rango.

El orden dentro de una carpeta no está comprobado: se usa el alfabético
**[verificar]**.

Editar nunca toca el mod original: se escribe en el mod de parches
`DawnTool_<mod>\\Locale\\<idioma>\\<archivo>.ucs`, como copia completa del
archivo que hoy gana, con una receta `texto` por cada ID cambiado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.resolver import ResolvedMod, _find_child_ci

GAME_MODULES = {"w40k", "wxp", "dxp2", "dxp3", "engine"}


@dataclass(eq=False)
class UcsDoc:
    module: str          # módulo dueño ('DOW3G_Assets', 'DXP2', 'Engine')
    path: Path
    ucs: UcsFile
    order: int           # posición en el orden de carga
    lo: int = 0
    hi: int = -1
    blocked_by: "UcsDoc | None" = None
    error: str = ""      # no se pudo leer

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def loaded(self) -> bool:
        return not self.error and self.blocked_by is None and self.hi >= self.lo

    @property
    def game(self) -> bool:
        return self.module.lower() in GAME_MODULES

    @property
    def label(self) -> str:
        return f"{self.module}\\{self.path.parent.name}\\{self.name}"

    def covers(self, i: int) -> bool:
        return self.lo <= i <= self.hi

    def overlaps(self, lo: int, hi: int) -> bool:
        return self.lo <= hi and lo <= self.hi


@dataclass
class Missing:
    id: int
    files: list[str]                 # quién lo usa
    owner: UcsDoc | None             # archivo cargado cuyo rango lo cubre
    other_language: str = ""         # existe en otro idioma del mod (p. ej. 'english')


@dataclass
class TextCatalog:
    language: str
    docs: list[UcsDoc] = field(default_factory=list)   # en orden de carga

    # ------------------------------------------------------------ carga

    @classmethod
    def load(cls, resolved: ResolvedMod) -> "TextCatalog":
        cat = cls(resolved.language)
        carpetas: list[tuple[str, Path]] = [(d.module, d.path) for d in resolved.locale_dirs if d.exists]
        eng = _find_child_ci(resolved.game_dir / "Engine" / "Locale", resolved.language)
        if eng.is_dir() and all(p.resolve() != eng.resolve() for _m, p in carpetas):
            carpetas.append(("Engine", eng))
        for module, folder in carpetas:
            for p in sorted(folder.glob("*.ucs"), key=lambda x: x.name.lower()):
                try:
                    ucs, err = UcsFile.read(p), ""
                except Exception as e:  # un archivo dañado no impide ver los demás
                    ucs, err = UcsFile.new(), f"{type(e).__name__}: {e}"
                cat.docs.append(UcsDoc(module, p, ucs, len(cat.docs), error=err))
        cat.recompute()
        return cat

    def recompute(self) -> None:
        """Rangos y qué archivo bloquea a cuál, simulando la carga del juego."""
        cargados: list[UcsDoc] = []
        for d in self.docs:
            ids = d.ucs.ids()
            d.lo, d.hi = (min(ids), max(ids)) if ids else (0, -1)
            d.blocked_by = None
            if d.error or not ids:
                continue
            d.blocked_by = next((o for o in cargados if o.overlaps(d.lo, d.hi)), None)
            if d.blocked_by is None:
                cargados.append(d)

    # ------------------------------------------------------------ consulta

    @property
    def loaded(self) -> list[UcsDoc]:
        return [d for d in self.docs if d.loaded]

    def text(self, i: int) -> tuple[str, UcsDoc] | None:
        """El texto que muestra el juego para el ID, y de qué archivo sale."""
        for d in self.loaded:
            if d.covers(i):
                t = d.ucs.get(i)
                return (t, d) if t is not None else None
        return None

    def owner(self, i: int) -> UcsDoc | None:
        """El archivo cargado cuyo rango cubre el ID (lo tenga o no)."""
        return next((d for d in self.loaded if d.covers(i)), None)

    def lost(self, d: UcsDoc) -> list[int]:
        """IDs de un archivo que no se carga y que ningún archivo cargado trae: textos que no se ven."""
        if d.loaded:
            return []
        return sorted(i for i in d.ucs.ids() if self.text(i) is None)

    def duplicates(self) -> dict[UcsDoc, dict[int, list[int]]]:
        """IDs repetidos dentro de un mismo archivo (el juego usa uno solo)."""
        out = {}
        for d in self.docs:
            dup = d.ucs.duplicates()
            if dup:
                out[d] = dup
        return out

    def free_ids(self, d: UcsDoc, n: int = 1, *, start: int | None = None) -> list[int]:
        """`n` IDs libres para agregar a `d`: primero huecos dentro de su rango y luego por encima,
        sin llegar al rango de otro archivo cargado."""
        if n <= 0:
            return []
        usados = d.ucs.ids()
        otros = [o for o in self.loaded if o is not d and o.blocked_by is not d]
        out: list[int] = []
        i = max(start if start is not None else d.lo, d.lo) if d.hi >= d.lo else (start or 1)
        while len(out) < n:
            if any(o.covers(i) for o in otros):
                break
            if i not in usados:
                out.append(i)
            i += 1
        return out

    def can_hold(self, d: UcsDoc, ids: set[int]) -> UcsDoc | None:
        """Si `d` crece hasta incluir `ids`, ¿con qué archivo cargado se cruzaría? (None: con ninguno)."""
        if not ids:
            return None
        lo = min([*ids, d.lo] if d.hi >= d.lo else ids)
        hi = max([*ids, d.hi] if d.hi >= d.lo else ids)
        return next((o for o in self.loaded if o is not d and o.blocked_by is not d and o.overlaps(lo, hi)), None)

    def missing(self, refs: dict[int, list[str]]) -> list[Missing]:
        """IDs que usan los archivos del mod (`$ID`) y que ningún .ucs cargado trae."""
        out = []
        for i in sorted(refs):
            if self.text(i) is not None:
                continue
            out.append(Missing(i, refs[i], self.owner(i)))
        return out

    def unused(self, refs: dict[int, list[str]]) -> dict[UcsDoc, list[int]]:
        """IDs de los .ucs cargados del mod que ningún archivo revisado nombra. Es una pista, no una
        prueba: la interfaz y los scripts pueden pedir textos que la búsqueda no recorre."""
        out = {}
        for d in self.loaded:
            if d.game:
                continue
            ids = sorted(i for i in d.ucs.ids() if i not in refs)
            if ids:
                out[d] = ids
        return out

    def search(self, text: str, *, only_loaded: bool = True) -> list[tuple[UcsDoc, int, str]]:
        t = text.lower()
        out = []
        for d in (self.loaded if only_loaded else self.docs):
            for i, s in d.ucs.to_dict().items():
                if t in s.lower() or t == str(i):
                    out.append((d, i, s))
        return out


# ===================================================================== edición en el parche


@dataclass
class TextEdit:
    plan: object                       # ChangePlan
    target: str                        # ruta dentro del parche ('Locale/Spanish/DOW3G.ucs')
    operations: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def patch_target(patch, d: UcsDoc) -> str:
    """Dónde va la copia de `d` dentro del mod de parches (misma carpeta de idioma y nombre)."""
    return f"Locale/{d.path.parent.name}/{d.name}"


def plan_texts(cat: TextCatalog, patch, d: UcsDoc, changes: dict[int, str], *, description: str = "",
               origin: str = "gestor de textos") -> TextEdit:
    """Plan que deja en el parche la copia de `d` con `changes` (ID → texto nuevo) y su receta."""
    from dawn_tool.patch.recipes import RecipeBook, new_recipe

    target, data, ops, warnings = text_changes(cat, patch, d, changes)
    desc = description or (f"Texto {ops[0].campo} en {d.name}" if len(ops) == 1
                           else f"{len(ops)} textos en {d.name}")
    plan = patch.plan(desc)
    plan.write(target, data)
    book = RecipeBook.load(patch.recipes_path, patch.base)
    plan.write(patch.recipes_path.name, book.with_recipe(new_recipe(desc, origin, ops)).to_bytes())
    return TextEdit(plan, target, ops, warnings)


def text_changes(cat: TextCatalog, patch, d: UcsDoc, changes: dict[int, str]) -> tuple[str, bytes, list, list[str]]:
    """La copia de `d` con `changes` para el parche: (ruta en el parche, contenido, operaciones `texto`,
    avisos). Lo usan plan_texts y el trasplante, que junta todo en un solo plan."""
    from dawn_tool.patch.recipes import Operation

    if not changes:
        raise DawnToolError("No hay textos que cambiar.")
    if d.error:
        raise DawnToolError(f"No se puede editar {d.label}: {d.error}")
    if not d.loaded and d.hi >= d.lo:
        quien = d.blocked_by.label if d.blocked_by else "otro archivo"
        raise DawnToolError(f"El juego no carga {d.label} (su rango se cruza con {quien}); edita el que sí se "
                            f"carga.")
    nuevos = {i for i in changes if i not in d.ucs.ids()}
    choque = cat.can_hold(d, nuevos)
    if choque is not None:
        raise DawnToolError(
            f"Agregar los IDs {', '.join(map(str, sorted(nuevos)[:5]))} a {d.name} haría que su rango se cruce con "
            f"el de {choque.label} ({choque.lo}–{choque.hi}), y el juego dejaría de cargar uno de los dos. Usa un "
            f"ID libre del rango de {d.name} o pon el texto en {choque.name}.")
    target = patch_target(patch, d)
    copia = UcsFile.parse(d.ucs.to_bytes())
    ops = []
    for i, t in sorted(changes.items()):
        antes = copia.get(i)
        if antes == t:
            continue
        copia.set_text(i, t)
        ops.append(Operation(target, "texto", str(i), t, antes, t))
    if not ops:
        raise DawnToolError("Los textos ya tienen esos valores.")
    warnings = []
    if d.module.lower() != patch.name.lower():
        warnings.append(f"Se crea en el parche una copia completa de {d.label}; el juego cargará la copia y "
                        f"dejará de cargar el original por el cruce de rangos, que es lo esperado.")
    return target, copia.to_bytes(), ops, warnings


def original_doc(cat: TextCatalog, patch, target: str) -> UcsDoc | None:
    """El .ucs que está debajo del parche para `target` ('Locale/Spanish/DOW3G.ucs')."""
    parts = target.replace("\\", "/").split("/")
    lang, name = parts[-2].lower(), parts[-1].lower()
    return next((d for d in cat.docs if d.module.lower() != patch.name.lower() and not d.error
                 and d.name.lower() == name and d.path.parent.name.lower() == lang), None)


def reapply_texts(cat: TextCatalog, patch, items: list, rp) -> None:
    """Rehace las copias de .ucs del parche desde el original con las recetas `texto` (para plan_reapply)."""
    from dawn_tool.patch.recipes import ReapplyRow

    por_archivo: dict[str, list] = {}
    for recipe, op in items:
        por_archivo.setdefault(op.archivo, []).append((recipe, op))
    for target, lista in por_archivo.items():
        orig = original_doc(cat, patch, target)
        if orig is None:
            for recipe, op in lista:
                rp.rows.append(ReapplyRow(recipe.id, op, False, "el mod ya no trae ese .ucs"))
            continue
        copia = UcsFile.parse(orig.ucs.to_bytes())
        for recipe, op in lista:
            i = int(op.campo)
            actual = copia.get(i)
            if actual != op.antes:
                rp.rows.append(ReapplyRow(recipe.id, op, False, f"el original cambió: ahora dice {actual!r} y la "
                                                                f"receta esperaba {op.antes!r}; no se pisa"))
                continue
            copia.set_text(i, str(op.valor))
            rp.rows.append(ReapplyRow(recipe.id, op, True))
        data = copia.to_bytes()
        if data == orig.ucs.to_bytes():
            if (patch.folder / target).is_file():
                rp.plan.delete(target)
            continue
        rp.plan.write(target, data)
