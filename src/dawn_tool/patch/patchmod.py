"""Mod de parches (B1): Dawn Tool no escribe en el mod original.

Para un mod `X` se crea `DawnTool_X.module` en la carpeta del juego, con su
carpeta `DawnTool_X\\Data`, que requiere a `X` (y a los mismos mods que `X`).
Por el orden de prioridad confirmado (el mod va antes que sus requeridos), el
juego usa la versión del parche de cada archivo que esté en él. Deshacer un
cambio es borrar o restaurar el archivo del parche; el mod original nunca se
toca y los cambios sobreviven a una actualización del mod.

    <juego>\\DawnTool_X.module
    <juego>\\DawnTool_X\\Data\\attrib\\...      archivos cambiados
    <juego>\\DawnTool_X\\recetas.json           cambios como operaciones (patch.recipes)

Textos .ucs (decisión del 2026-11-30): irán en `DawnTool_X\\Locale\\<idioma>`
como copia completa del .ucs original con los cambios. Un .ucs aparte solo con
los textos nuevos chocaría por rango con el original y el juego no lo cargaría
(docs/REFERENCIA.md, sección 0).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.module import FIELD_MAX, FILENAME_MAX, ModuleFile
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import find_module_file
from dawn_tool.safety.transaction import ChangePlan

PREFIX = "DawnTool_"
RECIPES_FILE = "recetas.json"
SOUND_DEFAULTS = ("_default.rat", "_default.fda")


class PatchMissing(DawnToolError):
    """Se intentó escribir sin mod de parches."""


def is_patch(name: str) -> bool:
    return name.lower().startswith(PREFIX.lower())


def base_of(name: str) -> str | None:
    return name[len(PREFIX):] if is_patch(name) else None


@dataclass(frozen=True)
class PatchMod:
    game_dir: Path
    base: str            # nombre del .module original, sin extensión

    @property
    def name(self) -> str:
        return PREFIX + self.base

    @property
    def folder(self) -> Path:
        return self.game_dir / self.name

    @property
    def data(self) -> Path:
        return self.folder / "Data"

    @property
    def module_path(self) -> Path:
        return self.game_dir / f"{self.name}.module"

    @property
    def recipes_path(self) -> Path:
        return self.folder / RECIPES_FILE

    def exists(self) -> bool:
        return find_module_file(self.game_dir, self.name) is not None

    @classmethod
    def for_index(cls, index: Index) -> "PatchMod | None":
        """El parche del índice abierto (si se abrió el mod de parches)."""
        r = index.resolved
        base = base_of(r.name)
        return cls(r.game_dir, base) if base else None

    @classmethod
    def require(cls, index: Index) -> "PatchMod":
        p = cls.for_index(index)
        if p is None:
            raise PatchMissing(
                f"Dawn Tool no escribe en el mod original ({index.resolved.name}). Crea primero su mod de parches "
                f"({PREFIX}{index.resolved.name}): los cambios irán ahí y el original queda intacto.")
        return p

    # ------------------------------------------------------------ creación

    def module_text(self) -> str:
        p = find_module_file(self.game_dir, self.base)
        if p is None:
            raise DawnToolError(f"No existe {self.base}.module en {self.game_dir}.")
        m = ModuleFile.read(p)
        ui = m.ui_name or ""
        if not ui or ui.startswith("$"):
            ui = self.base
        # El juego lee UIName en un búfer de 32 bytes: más largo, rechaza el .module (probado el 2026-12-01
        # con «Dawn of War: 3rd Generation (Dawn Tool)», 39 caracteres).
        ui = ("DT: " + ui)[:FIELD_MAX["UIName"]].rstrip()
        lineas = [
            "[global]", "",
            f"UIName = {ui}",
            f"Description = Cambios hechos con Dawn Tool sobre {self.base}. El mod original no se modifica.",
            f"DllName = {m.dll_name or 'WXPMod'}",
            "Playable = 1",
            f"ModFolder = {self.name}",
            "ModVersion = 1.0",
            f"TextureFE = {m.get('TextureFE') or ''}",
            f"TextureIcon = {m.get('TextureIcon') or ''}",
            "",
            "DataFolder.1 = Data",
            "",
            # Como en 3rd Generation. No era la causa del rechazo del 2026-12-01 (era UIName), pero se deja
            # igual a los .module que funcionan.
            "ArchiveFile.1 = ",
            "",
            f"RequiredMod.1 = {self.base}",
        ]
        # Los mismos requeridos que el original, explícitos como hacen los mods reales (3rd Generation).
        vistos = {self.base.lower()}
        for req in m.required_mods:
            if req.lower() not in vistos:
                vistos.add(req.lower())
                lineas.append(f"RequiredMod.{len(vistos)} = {req}")
        return "\r\n".join(lineas) + "\r\n"

    def plan_create(self) -> ChangePlan:
        """Plan (con vista previa y deshacer) que crea el .module y la carpeta del parche."""
        from dawn_tool.patch.recipes import RecipeBook
        if self.exists():
            raise DawnToolError(f"{self.name}.module ya existe.")
        if len(f"{self.name}.module") > FILENAME_MAX:
            raise DawnToolError(
                f"{self.name}.module tiene {len(self.name) + 7} caracteres y el juego acepta hasta {FILENAME_MAX} en "
                f"el nombre de un .module («Mod filename is too long»). Con un mod de nombre tan largo, el mod de "
                f"parches todavía no se puede crear.")
        plan = ChangePlan(self.game_dir, f"Crear el mod de parches {self.name}")
        plan.write(f"{self.name}.module", self.module_text().encode("utf-8"))
        plan.write(f"{self.name}/{RECIPES_FILE}", RecipeBook(self.base).to_bytes())
        return plan

    def module_outdated(self) -> bool:
        """¿El .module del parche no es el que genera esta versión de Dawn Tool?"""
        p = find_module_file(self.game_dir, self.name)
        if p is None:
            return False
        try:
            return p.read_bytes() != self.module_text().encode("utf-8")
        except (OSError, DawnToolError):
            return False

    def missing_sound_defaults(self, index: Index, extra: list[str] | tuple = (),
                               fallback: Index | None = None) -> list[tuple[str, bytes]]:
        """`_default.rat`/`_default.fda` que faltan en las carpetas de sonido del parche, con el contenido que
        tienen en `index` (o en `fallback`). Cada carpeta `Data\\sound` de un módulo necesita los suyos: sin
        ellos el juego anota «SOUND -- missing root default files for file Data:Sound» y en vez de cada sonido
        suena un pitido (comprobado el 2026-12-01 con el Venerable trasplantado). `extra`: rutas de sonido
        (`sound/...`) que se van a escribir y todavía no están en disco."""
        sonidos = [p.lower() for p in extra if p.lower().startswith("sound/")]
        raiz = self.data / "sound"
        if raiz.is_dir():
            sonidos += [f"sound/{p.relative_to(raiz).as_posix().lower()}" for p in raiz.rglob("*") if p.is_file()]
        if not sonidos:
            return []
        escritos = set(sonidos)
        carpetas = set()
        for s in sonidos:
            partes = s.split("/")[:-1]
            carpetas.update("/".join(partes[:i]) for i in range(1, len(partes) + 1))
        out = []
        for c in sorted(carpetas):
            for nombre in SOUND_DEFAULTS:
                ruta = f"{c}/{nombre}"
                if ruta in escritos:
                    continue
                e = next((v for idx in (index, fallback) if idx is not None for v in idx.versions(ruta)
                          if v.source.module.lower() != self.name.lower()), None)
                if e is not None:
                    out.append((ruta, e.read()))
        return out

    def missing_disabled_icons(self, index: Index) -> list[tuple[str, bytes]]:
        """Íconos de `art/ui/ingame` del parche sin su versión gris (`art/ui/ingame_disabled`, la que usa el
        botón cuando no se puede pulsar) en ningún módulo: el botón queda como un cuadro morado (comprobado
        el 2026-12-01 al cambiar el arma del Venerable trasplantado). La versión gris se busca suelta en los
        mods de los que se trajeron archivos (operaciones `traer` de las recetas)."""
        from dawn_tool.patch.recipes import RecipeBook
        raiz = self.data / "art" / "ui" / "ingame"
        if not raiz.is_dir():
            return []
        try:
            book = RecipeBook.load(self.recipes_path, self.base)
        except DawnToolError:
            return []
        mods = sorted({str(o.valor).split(":", 1)[0] for _r, o in book.operations()
                       if o.op == "traer" and ":" in str(o.valor)})
        out = []
        for p in sorted(raiz.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(raiz).as_posix().lower()
            ruta = f"art/ui/ingame_disabled/{rel}"
            if index.versions(ruta) or (self.data / ruta).is_file():
                continue
            for m in mods:
                f = self.game_dir / m / "Data" / ruta
                if f.is_file():
                    out.append((ruta, f.read_bytes()))
                    break
        return out

    def missing_files(self, index: Index) -> list[tuple[str, bytes]]:
        """Archivos que le faltan al parche para que el juego use bien lo que tiene (sonido e íconos)."""
        return self.missing_sound_defaults(index) + self.missing_disabled_icons(index)

    def needs_repair(self, index: Index | None = None) -> bool:
        """¿Hay algo que reparar? El .module de una versión anterior y, con `index`, archivos que faltan."""
        return self.module_outdated() or (index is not None and bool(self.missing_files(index)))

    def plan_repair(self, index: Index | None = None) -> ChangePlan:
        """Plan (con vista previa y deshacer) que reescribe el .module del parche con el formato actual y, con
        `index`, agrega los archivos que falten (`missing_files`)."""
        p = find_module_file(self.game_dir, self.name)
        if p is None:
            raise DawnToolError(f"No existe {self.name}.module.")
        plan = ChangePlan(self.game_dir, f"Reparar {self.name}")
        if self.module_outdated():
            plan.write(p.name, self.module_text().encode("utf-8"))
        if index is not None:
            for ruta, data in self.missing_files(index):
                plan.write(f"{self.name}/{self.data_rel(ruta)}", data)
        return plan

    def plan(self, description: str) -> ChangePlan:
        """Plan que escribe dentro del parche. Las rutas de datos van con `data_rel`."""
        return ChangePlan(self.folder, description)

    @staticmethod
    def data_rel(original: str) -> str:
        return "Data/" + original.replace("\\", "/").lstrip("/")
