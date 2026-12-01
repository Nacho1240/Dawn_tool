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

    def needs_repair(self) -> bool:
        """¿El .module del parche no es el que genera esta versión de Dawn Tool?"""
        p = find_module_file(self.game_dir, self.name)
        if p is None:
            return False
        try:
            return p.read_bytes() != self.module_text().encode("utf-8")
        except (OSError, DawnToolError):
            return False

    def plan_repair(self) -> ChangePlan:
        """Plan (con vista previa y deshacer) que reescribe el .module del parche con el formato actual."""
        p = find_module_file(self.game_dir, self.name)
        if p is None:
            raise DawnToolError(f"No existe {self.name}.module.")
        plan = ChangePlan(self.game_dir, f"Reparar {self.name}.module")
        plan.write(p.name, self.module_text().encode("utf-8"))
        return plan

    def plan(self, description: str) -> ChangePlan:
        """Plan que escribe dentro del parche. Las rutas de datos van con `data_rel`."""
        return ChangePlan(self.folder, description)

    @staticmethod
    def data_rel(original: str) -> str:
        return "Data/" + original.replace("\\", "/").lstrip("/")
