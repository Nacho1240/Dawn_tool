"""Resolver: de un .module a la lista ordenada de carpetas y SGA que usa el juego.

Pasos:
1. Lee el .module del mod y, en forma recursiva, los de sus RequiredMod.
2. Resuelve las variables %LOCALE%, %TEXTURE-LEVEL%, %SOUND-LEVEL% y
   %MODEL-LEVEL% con Regions.ini y Local.ini.
3. Arma la lista de orígenes en orden de prioridad.

Orden de prioridad (docs/REFERENCIA.md, sección 3):
- Dentro de un .module, el índice más bajo se busca primero **[confirmado]**.
- El mod va antes que sus requeridos, y los requeridos en el orden en que
  aparecen, en profundidad y sin repetir.
- Dentro de cada módulo, las carpetas sueltas (DataFolder) van antes que los
  SGA (ArchiveFile): un archivo suelto gana sobre el del .sga del mismo módulo
  si tiene la misma ruta; entre módulos manda el orden de los módulos.
  **[confirmado por el usuario en el juego, 2026-11-29]**
"""

from __future__ import annotations

import configparser
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dawn_tool.errors import ConfigError
from dawn_tool.formats.module import ModuleFile

PRIORITY_VERIFIED = True
"""Comprobado en el juego el 2026-11-29 (ver docstring del módulo)."""

# Local.ini guarda 0, 1 o 2. El 2 está comprobado con warnings.log (el juego buscó
# Data_Whm\High, Data_Sound\Full y Data_Shared_Textures\Full). 0 y 1 son suposiciones.
_LEVELS = {
    "MODEL-LEVEL": ("modeldetail", {0: "Low", 1: "Medium", 2: "High"}),
    "SOUND-LEVEL": ("sound_quality", {0: "Low", 1: "Med", 2: "Full"}),
    "TEXTURE-LEVEL": ("texturedetail", {0: "Low", 1: "Med", 2: "Full"}),
}
_LEVELS_VERIFIED = {2}
_VAR = re.compile(r"%([A-Za-z\-]+)%")

Severity = Literal["error", "aviso", "info"]


@dataclass(frozen=True)
class Issue:
    severity: Severity
    message: str
    module: str = ""


@dataclass(frozen=True)
class SourceSpec:
    """Un origen declarado en un .module, ya con las variables resueltas."""

    module: str
    kind: Literal["folder", "sga"]
    key: str          # 'DataFolder.2'
    template: str     # valor original: '%LOCALE%\\Data'
    path: Path
    exists: bool


@dataclass(frozen=True)
class LocaleDir:
    module: str
    path: Path
    exists: bool
    ucs_files: tuple[str, ...]


@dataclass
class ResolvedMod:
    name: str
    game_dir: Path
    modules: list[ModuleFile]        # en orden de prioridad
    sources: list[SourceSpec]        # en orden de prioridad
    language: str                    # 'spanish'
    variables: dict[str, str]        # LOCALE = 'Locale\\spanish'
    variable_notes: dict[str, str]
    locale_dirs: list[LocaleDir]
    issues: list[Issue] = field(default_factory=list)
    priority_verified: bool = PRIORITY_VERIFIED

    def module(self, name: str) -> ModuleFile | None:
        return next((m for m in self.modules if m.name.lower() == name.lower()), None)


# ------------------------------------------------------------------ utilidades


def _read_ini(path: Path) -> configparser.ConfigParser | None:
    if not path.is_file():
        return None
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read_string(path.read_text(encoding="utf-8", errors="replace"))
    except configparser.Error:
        return None
    return cp


def find_module_file(game_dir: Path, name: str) -> Path | None:
    """`<juego>/<nombre>.module` sin distinguir mayúsculas."""
    direct = game_dir / f"{name}.module"
    if direct.is_file():
        return direct
    low = f"{name}.module".lower()
    for p in game_dir.glob("*.module"):
        if p.name.lower() == low:
            return p
    return None


def list_modules(game_dir: Path) -> list[ModuleFile]:
    return [ModuleFile.read(p) for p in sorted(game_dir.glob("*.module"))]


def locale_for(game_dir: Path, mod_name: str) -> tuple[str, str]:
    """Idioma (valor de %LOCALE%) y de dónde salió."""
    cp = _read_ini(game_dir / "Regions.ini")
    if cp is not None:
        if cp.has_section("mods"):
            for k, v in cp.items("mods"):
                if k.lower() == mod_name.lower() and v.strip():
                    return v.strip(), f"Regions.ini, [mods] {k}"
        if cp.has_option("global", "lang") and cp.get("global", "lang").strip():
            return cp.get("global", "lang").strip(), "Regions.ini, [global] lang"
    return "english", "valor por defecto (no se encontró Regions.ini)"


def detail_levels(game_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    cp = _read_ini(game_dir / "Local.ini")
    values: dict[str, str] = {}
    notes: dict[str, str] = {}
    for var, (key, table) in _LEVELS.items():
        raw = cp.get("global", key, fallback=None) if cp is not None else None
        try:
            n = int(raw) if raw is not None else 2
        except ValueError:
            n = 2
        n = n if n in table else 2
        values[var] = table[n]
        src = f"Local.ini, {key}={raw}" if raw is not None else "valor por defecto"
        notes[var] = src + ("" if n in _LEVELS_VERIFIED else " [verificar: valor supuesto]")
    return values, notes


def substitute(template: str, variables: dict[str, str]) -> tuple[str, list[str]]:
    """Reemplaza %VAR%. Devuelve el texto y las variables desconocidas."""
    unknown: list[str] = []

    def rep(m: re.Match[str]) -> str:
        v = variables.get(m.group(1).upper())
        if v is None:
            unknown.append(m.group(1))
            return m.group(0)
        return v

    return _VAR.sub(rep, template), unknown


def _disk_path(base: Path, rel: str) -> Path:
    return base.joinpath(*[p for p in re.split(r"[\\/]+", rel) if p])


# --------------------------------------------------------------------- resolver


def resolve(game_dir: Path | str, mod_name: str, *, overrides: dict[str, str] | None = None) -> ResolvedMod:
    game_dir = Path(game_dir)
    mod_name = mod_name.removesuffix(".module")
    if find_module_file(game_dir, mod_name) is None:
        raise ConfigError(f"No existe {mod_name}.module en {game_dir}. "
                          "Revisa el nombre del mod con `dawn-tool config --mod`.")

    issues: list[Issue] = []
    locale, locale_note = locale_for(game_dir, mod_name)
    variables, notes = detail_levels(game_dir)
    # %LOCALE% incluye la carpeta Locale: warnings.log real dice
    # "Failed to open folder 'Locale\spanish\Data'" para DataFolder.1 = %LOCALE%\Data.
    variables["LOCALE"] = f"Locale\\{locale}"
    notes["LOCALE"] = locale_note
    for k, v in (overrides or {}).items():
        variables[k.upper()] = v
        notes[k.upper()] = "indicado por el usuario"

    # Cadena de módulos: en profundidad, sin repetir, con detección de ciclos.
    modules: list[ModuleFile] = []
    seen: set[str] = set()

    def visit(name: str, stack: tuple[str, ...], requested_by: str) -> None:
        low = name.lower()
        if low in (s.lower() for s in stack):
            issues.append(Issue("error", f"Dependencia circular: {' → '.join(stack + (name,))}.", requested_by))
            return
        if low in seen:
            return
        p = find_module_file(game_dir, name)
        if p is None:
            issues.append(Issue("error", f"{requested_by}.module pide RequiredMod '{name}', pero no existe "
                                         f"{name}.module en la carpeta del juego. Instala ese mod o corrige "
                                         "el nombre.", requested_by))
            return
        m = ModuleFile.read(p)
        seen.add(low)
        modules.append(m)
        for it in m.issues:
            issues.append(Issue("error" if it.severity == "error" else "aviso",
                                f"{m.name}.module: {it.message}", m.name))
        for req in m.required_mods:
            if req.lower() == "dxp3":
                continue  # ya avisado por ModuleFile
            visit(req, stack + (name,), m.name)

    visit(mod_name, (), mod_name)

    sources: list[SourceSpec] = []
    locale_dirs: list[LocaleDir] = []
    for m in modules:
        folder = m.mod_folder or m.name
        if not m.mod_folder:
            issues.append(Issue("aviso", f"{m.name}.module no tiene ModFolder; se usa '{m.name}'.", m.name))
        base = game_dir / folder
        if not base.is_dir():
            issues.append(Issue("error", f"No existe la carpeta del mod {base} (ModFolder de {m.name}.module).",
                                m.name))
        for kind, items in (("folder", m.numbered("DataFolder")), ("sga", m.numbered("ArchiveFile"))):
            label = "DataFolder" if kind == "folder" else "ArchiveFile"
            for n, raw in items:
                if not raw:
                    continue  # ya avisado por ModuleFile
                value, unknown = substitute(raw, variables)
                if unknown:
                    issues.append(Issue("aviso", f"{m.name}.module, {label}.{n}: variable desconocida "
                                                 f"{', '.join('%' + u + '%' for u in unknown)}.", m.name))
                path = _disk_path(base, value + (".sga" if kind == "sga" else ""))
                exists = path.is_dir() if kind == "folder" else path.is_file()
                sources.append(SourceSpec(m.name, kind, f"{label}.{n}", raw, path, exists))
        loc = _find_child_ci(base / "Locale", locale)
        ucs = tuple(sorted(p.name for p in loc.glob("*.ucs"))) if loc.is_dir() else ()
        locale_dirs.append(LocaleDir(m.name, loc, loc.is_dir(), ucs))

    # El motor (carpeta Engine): interfaz base, cursores, fuentes y algunos modelos y sonidos (1366 archivos en
    # Engine.sga). El juego la monta siempre (el log dice «Failed to map folder 'Engine\Locale\spanish\Data'» antes
    # de cargar ningún mod). Va al final, con la prioridad más baja, así que no puede pisar nada; el orden entre
    # EngineExt.sga y Engine.sga no está comprobado **[verificar]**.
    engine = _find_child_ci(game_dir, "Engine")
    if engine.is_dir():
        loc = _find_child_ci(engine / "Locale", locale) / "Data"
        for kind, key, path in (("folder", "Locale", loc), ("folder", "Data", _find_child_ci(engine, "Data")),
                                ("sga", "EngineExt", engine / "EngineExt.sga"), ("sga", "Engine", engine / "Engine.sga")):
            exists = path.is_dir() if kind == "folder" else path.is_file()
            if exists:
                sources.append(SourceSpec("Engine", kind, f"motor ({key})", key, path, True))

    issues.extend(_locale_issues(base_dir=game_dir, locale=locale, modules=modules, locale_dirs=locale_dirs))
    return ResolvedMod(mod_name, game_dir, modules, sources, locale, variables, notes, locale_dirs, issues)


def _find_child_ci(parent: Path, name: str) -> Path:
    """Subcarpeta sin distinguir mayúsculas; si no existe, la ruta esperada."""
    if parent.is_dir():
        for p in parent.iterdir():
            if p.is_dir() and p.name.lower() == name.lower():
                return p
    return parent / name


def _locale_issues(*, base_dir: Path, locale: str, modules: list[ModuleFile],
                   locale_dirs: list[LocaleDir]) -> list[Issue]:
    """Caso real de 3rd Generation: el mod trae Locale\\English y el juego está en español,
    así que sus .ucs no se cargan y faltan todos sus textos."""
    out: list[Issue] = []
    for m, ld in zip(modules, locale_dirs):
        if ld.ucs_files:
            continue
        otros = []
        locale_root = ld.path.parent
        if locale_root.is_dir():
            otros = sorted(p.name for p in locale_root.iterdir() if p.is_dir() and any(p.glob("*.ucs")))
        if otros:
            out.append(Issue(
                "error",
                f"{m.name} trae textos (.ucs) en {', '.join('Locale\\' + o for o in otros)}, pero el juego "
                f"está en '{locale}' y los busca en Locale\\{locale}. Sus textos no se van a ver y el "
                "warnings.log se llena de 'does not fit in a valid key range'. Solución: copiar "
                f"Locale\\{otros[0]} a Locale\\{locale.capitalize()} dentro de {m.mod_folder or m.name}, "
                f"o cambiar 'lang' en Regions.ini a '{otros[0].lower()}'.",
                m.name))
    return out
