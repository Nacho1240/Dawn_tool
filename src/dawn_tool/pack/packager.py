"""Empaquetador (herramienta 8): valida el .module y arma una copia del mod lista para publicar.

Nunca escribe en la carpeta del juego: genera en `out` (una carpeta aparte)

    out/<Mod>.module                   el .module con ArchiveFile.1 apuntando al SGA
    out/<ModFolder>/<ModFolder>Data.sga  lo que estaba suelto en las DataFolder sin variables
    out/<ModFolder>/Locale/...         los textos, sueltos como siempre

Antes de empaquetar se revisa:

- el .module: campos más largos de lo que acepta el juego, nombre del archivo,
  mods requeridos que no existen, carpetas de datos que faltan;
- archivos que no van al paquete: basura de desarrollo (`.bak`, `.svn`, `.rar`…);
- archivos idénticos a la versión del juego base (copias que no hace falta
  publicar; se pueden excluir con `skip_redundant`).

Las DataFolder con variables (`Data_Whm\\%MODEL-LEVEL%`) quedan sueltas: se
avisa para copiarlas a mano, porque mezclarlas cambiaría qué nivel de detalle
usa el juego.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.module import FILENAME_MAX, ModuleFile
from dawn_tool.formats.sga_writer import SgaInput, write_sga
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import find_module_file
from dawn_tool.vfs import paths as vpaths

GAME_MODULES = {"w40k", "wxp", "dxp2", "dxp3", "engine"}
JUNK_EXTS = {".ds_store", ".svn-base", ".bak", ".rar", ".zip", ".7z", ".psp", ".pdn", ".psd", ".scar_backup",
             ".aibackup", ".log", ".tmp", ".orig", ".db"}
JUNK_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
JUNK_DIRS = {".svn", ".git", "__macosx"}

Progress = Callable[[str, int, int], None]


@dataclass
class PackIssue:
    severity: str        # 'error' (no se puede empaquetar) o 'aviso'
    text: str


@dataclass
class PackPlan:
    module: str
    mod_folder: str
    archive_name: str                      # sin .sga: va en ArchiveFile.1
    files: list[tuple[str, Path]] = field(default_factory=list)   # (ruta en el SGA, archivo en disco)
    junk: list[str] = field(default_factory=list)
    redundant: list[str] = field(default_factory=list)            # iguales al juego base
    loose_folders: list[str] = field(default_factory=list)        # DataFolder que quedan sueltas
    issues: list[PackIssue] = field(default_factory=list)
    module_text: str = ""
    source_folder: str = ""                # ModFolder del mod instalado (de ahí se copia Locale)

    @property
    def errors(self) -> list[PackIssue]:
        return [i for i in self.issues if i.severity == "error"]


TEST_PREFIX = "DTprueba_"


def test_variant(index: Index, pp: PackPlan) -> PackPlan:
    """El mismo paquete como módulo de prueba aparte (`DTprueba_<mod>`), para instalarlo sin tocar el mod:
    sus datos están solo en el SGA, así que si el juego muestra los cambios, es que leyó el SGA."""
    m = index.resolved.module(pp.module)
    base = pp.module[len(pk_prefix()):] if pp.module.lower().startswith(pk_prefix().lower()) else pp.module
    name = (TEST_PREFIX + base)[:FILENAME_MAX - len(".module")]
    tv = PackPlan(name, name, f"{name}Data", list(pp.files), list(pp.junk), list(pp.redundant),
                  list(pp.loose_folders), list(pp.issues), source_folder=pp.source_folder)
    ui = (m.ui_name or base).removeprefix("DT: ")
    ui = ("SGA " + ui)[:31].rstrip()         # el juego acepta hasta 31 caracteres
    tv.module_text = _module_text(m, tv, overrides={"UIName": ui, "ModFolder": name})
    return tv


TEST_MAX_BYTES = 400 * 1024 * 1024


def plan_test_install(index: Index, pp: PackPlan, work: Path | str):
    """Arma el paquete de prueba en `work` (fuera del juego) y devuelve (ChangePlan, nombre del módulo) para
    instalarlo en la carpeta del juego con respaldo y deshacer. El mod y su parche no se tocan."""
    from dawn_tool.safety.transaction import ChangePlan

    total = sum(p.stat().st_size for _r, p in pp.files)
    if total > TEST_MAX_BYTES:
        raise DawnToolError(f"El paquete tiene {total / 1e6:.0f} MB; la prueba automática es para mods de hasta "
                            f"{TEST_MAX_BYTES / 1e6:.0f} MB. Empaquétalo en una carpeta y pruébalo a mano.")
    tv = test_variant(index, pp)
    game = index.resolved.game_dir
    if find_module_file(game, tv.module) is not None or (game / tv.mod_folder).exists():
        raise DawnToolError(f"Ya existe {tv.module} en la carpeta del juego: deshaz la prueba anterior desde "
                            "«Errores» → «Historial» o bórralo.")
    work = Path(work)
    pack(index, tv, work)
    plan = ChangePlan(game, f"Instalar el módulo de prueba {tv.module} (paquete SGA de {pp.module})")
    for p in sorted(work.rglob("*")):
        if p.is_file():
            plan.write(str(p.relative_to(work)).replace("\\", "/"), p.read_bytes())
    return plan, tv.module


def pk_prefix() -> str:
    from dawn_tool.patch.patchmod import PREFIX
    return PREFIX


def is_junk(rel: str) -> bool:
    parts = rel.lower().split("/")
    if any(p in JUNK_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    if name in JUNK_NAMES:
        return True
    ext = os.path.splitext(name)[1]
    return ext in JUNK_EXTS or ext == ""


def validate_module(index: Index, module: str) -> list[PackIssue]:
    r = index.resolved
    m = r.module(module)
    out: list[PackIssue] = []
    if m is None:
        return [PackIssue("error", f"{module} no está en la cadena del mod abierto.")]
    for k, n, mx in m.too_long():
        out.append(PackIssue("error", f"{k} tiene {n} caracteres y el juego acepta hasta {mx}: rechazaría el mod."))
    if len(f"{m.name}.module") > FILENAME_MAX:
        out.append(PackIssue("error", f"{m.name}.module pasa de {FILENAME_MAX} caracteres; el juego no lo lee."))
    for req in m.required_mods:
        if find_module_file(r.game_dir, req) is None:
            out.append(PackIssue("error", f"Requiere {req}, que no está instalado."))
    for s in r.sources:
        if s.module.lower() == module.lower() and not s.exists and "%" not in s.template:
            out.append(PackIssue("aviso", f"{s.key} = {s.template}: no existe ({s.path})."))
    return out


def plan_pack(index: Index, module: str, *, skip_redundant: bool = False) -> PackPlan:
    r = index.resolved
    m = r.module(module)
    if m is None:
        raise DawnToolError(f"{module} no está en la cadena del mod abierto.")
    if module.lower() in GAME_MODULES:
        raise DawnToolError("No se empaqueta el juego base.")
    folder = m.mod_folder or m.name
    pp = PackPlan(m.name, folder, f"{folder}Data", source_folder=folder)
    pp.issues = validate_module(index, module)
    vistos: set[str] = set()
    for s in r.sources:
        if s.module.lower() != module.lower():
            continue
        if s.kind == "sga":
            if s.exists:
                pp.issues.append(PackIssue("aviso", f"{s.key} ya es un SGA ({s.path.name}): se mantiene y no se "
                                                    "vuelve a empaquetar."))
            continue
        if "%" in s.template:
            if s.exists:
                pp.loose_folders.append(s.template)
            continue
        if not s.exists:
            continue
        for dirpath, dirs, names in os.walk(s.path):
            for d in [d for d in dirs if d.lower() in JUNK_DIRS]:
                pp.junk.append(str((Path(dirpath) / d).relative_to(s.path)).replace("\\", "/") + "/")
            dirs[:] = [d for d in dirs if d.lower() not in JUNK_DIRS]
            for n in names:
                p = Path(dirpath) / n
                rel = str(p.relative_to(s.path)).replace("\\", "/")
                key = vpaths.normalize(rel)
                if key in vistos:
                    continue   # una DataFolder de más prioridad ya trae este archivo
                vistos.add(key)
                if is_junk(rel):
                    pp.junk.append(rel)
                    continue
                base = next((e for e in index.versions(key) if e.source.module.lower() in GAME_MODULES), None)
                if base is not None and base.size == p.stat().st_size and base.read() == p.read_bytes():
                    pp.redundant.append(rel)
                    if skip_redundant:
                        continue
                pp.files.append((rel, p))
    if pp.loose_folders:
        pp.issues.append(PackIssue("aviso", "Estas carpetas de datos usan variables y quedan sueltas; cópialas a "
                                            "mano junto al paquete: " + ", ".join(pp.loose_folders)))
    if not pp.files:
        pp.issues.append(PackIssue("error", "No hay archivos sueltos que empaquetar."))
    pp.module_text = _module_text(m, pp)
    return pp


def _module_text(m: ModuleFile, pp: PackPlan, overrides: dict[str, str] | None = None) -> str:
    ov = {k.lower(): (k, v) for k, v in (overrides or {}).items()}
    generales = [(k, ov.pop(k.lower())[1] if k.lower() in ov else (m.get(k) or "")) for k in m.keys()
                 if not k.lower().startswith(("datafolder.", "archivefile.", "requiredmod."))]
    generales += list(ov.values())
    lineas = ["[global]", ""] + [f"{k} = {v}" for k, v in generales] + [""]
    datos = [v for _n, v in m.numbered("DataFolder") if v and "%" in v]
    for i, v in enumerate(datos, 1):
        lineas.append(f"DataFolder.{i} = {v}")
    if datos:
        lineas.append("")
    archivos = [pp.archive_name] + [v for _n, v in m.numbered("ArchiveFile") if v]
    for i, v in enumerate(archivos, 1):
        lineas.append(f"ArchiveFile.{i} = {v}")
    lineas.append("")
    for i, v in enumerate(m.required_mods, 1):
        lineas.append(f"RequiredMod.{i} = {v}")
    return "\r\n".join(lineas) + "\r\n"


def pack(index: Index, pp: PackPlan, out: Path | str, *, progress: Progress | None = None) -> dict[str, object]:
    """Escribe el paquete en `out`, que tiene que estar fuera de la carpeta del juego."""
    out = Path(out)
    game = index.resolved.game_dir.resolve()
    try:
        out.resolve().relative_to(game)
        raise DawnToolError("El paquete se arma fuera de la carpeta del juego, para no tocar el mod instalado. "
                            "Elige otra carpeta.")
    except ValueError:
        pass
    if pp.errors:
        raise DawnToolError("No se puede empaquetar: " + " ".join(i.text for i in pp.errors))
    t0 = time.perf_counter()
    raiz = out / pp.mod_folder
    if raiz.exists() and any(raiz.iterdir()):
        raise DawnToolError(f"{raiz} ya existe y no está vacía; elige una carpeta vacía.")
    raiz.mkdir(parents=True, exist_ok=True)
    entradas = [SgaInput(rel, (lambda p=p: p.read_bytes()), int(p.stat().st_mtime)) for rel, p in pp.files]
    res = write_sga(raiz / f"{pp.archive_name}.sga", entradas, name=pp.archive_name, progress=progress)
    (out / f"{pp.module}.module").write_bytes(pp.module_text.encode("utf-8"))
    loc = index.resolved.game_dir / (pp.source_folder or pp.mod_folder) / "Locale"
    textos = 0
    if loc.is_dir():
        for p in loc.rglob("*"):
            if p.is_file() and not is_junk(str(p.relative_to(loc)).replace("\\", "/")):
                dest = raiz / "Locale" / p.relative_to(loc)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                textos += 1
    res.update({"textos": textos, "segundos": round(time.perf_counter() - t0, 1), "carpeta": str(out)})
    return res
