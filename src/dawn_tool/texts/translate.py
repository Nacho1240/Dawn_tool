"""Asistente de traducción (herramienta 12).

Compara cada `.ucs` del mod en un idioma de origen (por defecto inglés) con el
idioma activo del juego y dice qué falta traducir. Las traducciones se guardan
en el mod de parches:

- `DawnTool_<mod>\\Locale\\<Idioma>\\<archivo>.ucs`: copia completa del archivo,
  con los IDs del original; los que no tienen traducción llevan el texto
  original, para que el juego muestre algo. Comprobado en el juego
  (2026-12-01): esa copia reemplaza a la del mod por el cruce de rangos.
- `DawnTool_<mod>\\traducciones.json`: la memoria, con el texto original que
  tenía cada ID cuando se tradujo. Así, cuando el mod se actualiza:
  - si el original de un ID cambió, la traducción se marca para revisar;
  - si un ID nuevo tiene el mismo texto original que otro ya traducido, se
    sugiere esa traducción (emparejar por texto original).

Como todo queda en el parche, la traducción sobrevive aunque una actualización
del mod borre o pise su carpeta de idioma.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from dawn_tool.errors import DawnToolError
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.resolver import ResolvedMod, _find_child_ci
from dawn_tool.texts.catalog import GAME_MODULES

MEMORY_FILE = "traducciones.json"
MEMORY_VERSION = 1

TRADUCIDO = "traducido"
SIN_TRADUCIR = "sin traducir"
CAMBIO = "el original cambió"
STATES = (SIN_TRADUCIR, CAMBIO, TRADUCIDO)


@dataclass
class Memory:
    source: str = ""
    target: str = ""
    files: dict[str, dict[int, tuple[str, str]]] = field(default_factory=dict)   # archivo → ID → (original, traducción)

    @classmethod
    def load(cls, path: Path) -> "Memory":
        if not path.is_file():
            return cls()
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise DawnToolError(f"No se pudo leer {path}: {e}. Revisa el archivo o restáuralo desde un respaldo.") \
                from e
        if obj.get("version") != MEMORY_VERSION:
            raise DawnToolError(f"{path} es de una versión que esta versión de Dawn Tool no conoce.")
        files = {name.lower(): {int(i): (d["original"], d["traduccion"]) for i, d in ids.items()}
                 for name, ids in obj.get("archivos", {}).items()}
        return cls(obj.get("origen", ""), obj.get("destino", ""), files)

    def to_bytes(self) -> bytes:
        obj = {"version": MEMORY_VERSION, "origen": self.source, "destino": self.target,
               "archivos": {name: {str(i): {"original": o, "traduccion": t} for i, (o, t) in sorted(ids.items())}
                            for name, ids in sorted(self.files.items())}}
        return (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


@dataclass
class Row:
    id: int
    source: str                 # texto en el idioma de origen (el de hoy)
    target: str | None          # texto en el idioma activo (None: el archivo no lo trae)
    state: str
    suggestion: str | None = None
    remembered: str | None = None   # el original que tenía cuando se tradujo (si cambió)


@dataclass
class FilePair:
    name: str                   # 'DOW3G.ucs'
    module: str                 # módulo del archivo de origen
    source_path: Path
    source: UcsFile
    target_path: Path | None    # el archivo del idioma activo que hoy gana (del parche o del mod)
    target: UcsFile | None
    rows: list[Row] = field(default_factory=list)
    extra: dict[int, str] = field(default_factory=dict)   # IDs que solo tiene la traducción

    def count(self, state: str) -> int:
        return sum(1 for r in self.rows if r.state == state)


@dataclass
class Translation:
    source_lang: str
    target_lang: str
    target_folder: str          # nombre de la carpeta de destino ('Spanish')
    pairs: list[FilePair]
    memory: Memory

    def pair(self, name: str) -> FilePair | None:
        return next((p for p in self.pairs if p.name.lower() == name.lower()), None)


def _lang_dir(game_dir: Path, folder: str, lang: str) -> Path:
    return _find_child_ci(game_dir / folder / "Locale", lang)


def mod_folders(resolved: ResolvedMod) -> list[tuple[str, str]]:
    """(módulo, carpeta) de los módulos del mod, sin el juego, en orden de prioridad."""
    out = []
    for m in resolved.modules:
        if m.name.lower() in GAME_MODULES:
            continue
        out.append((m.name, m.mod_folder or m.name))
    return out


def source_languages(resolved: ResolvedMod) -> list[str]:
    """Idiomas que trae el mod (carpetas de Locale con algún .ucs), sin el activo."""
    langs: dict[str, str] = {}
    for _m, folder in mod_folders(resolved):
        loc = resolved.game_dir / folder / "Locale"
        if loc.is_dir():
            for d in loc.iterdir():
                if d.is_dir() and any(d.glob("*.ucs")) and d.name.lower() != resolved.language.lower():
                    langs.setdefault(d.name.lower(), d.name)
    return sorted(langs)


def _folder_name(resolved: ResolvedMod, lang: str) -> str:
    """Nombre de carpeta para el idioma destino: el que ya use el mod o el juego, o con mayúscula inicial."""
    for _m, folder in [*mod_folders(resolved), ("DXP2", "DXP2")]:
        d = _lang_dir(resolved.game_dir, folder, lang)
        if d.is_dir():
            return d.name
    return lang[:1].upper() + lang[1:]


def _has_letters(s: str) -> bool:
    return any(c.isalpha() for c in s)


def load(resolved: ResolvedMod, patch, source_lang: str = "english", memory: Memory | None = None) -> Translation:
    """Empareja los .ucs del mod en `source_lang` con los del idioma activo y calcula el estado de cada ID."""
    target = resolved.language.lower()
    if source_lang.lower() == target:
        raise DawnToolError("El idioma de origen es el mismo que el del juego.")
    mem = memory if memory is not None else (Memory.load(patch.folder / MEMORY_FILE) if patch else Memory())
    patch_name = patch.name.lower() if patch else ""
    folders = mod_folders(resolved)
    pairs: list[FilePair] = []
    vistos: set[str] = set()
    for module, folder in folders:
        if module.lower() == patch_name:
            continue
        src_dir = _lang_dir(resolved.game_dir, folder, source_lang)
        if not src_dir.is_dir():
            continue
        for sp in sorted(src_dir.glob("*.ucs"), key=lambda p: p.name.lower()):
            if sp.name.lower() in vistos:
                continue   # un módulo de más prioridad ya trae ese archivo
            vistos.add(sp.name.lower())
            try:
                src = UcsFile.read(sp)
            except Exception:
                continue
            tp, tgt = None, None
            # El que gana en el idioma activo: el del parche o, si no, el del módulo de más prioridad.
            candidatos = ([patch.folder / "Locale" / _folder_name(resolved, target) / sp.name] if patch else [])
            candidatos += [_lang_dir(resolved.game_dir, f, target) / sp.name for _m, f in folders
                           if _m.lower() != patch_name]
            for c in candidatos:
                real = _find_child_ci(c.parent, c.name) if c.parent.is_dir() else c
                if real.is_file():
                    try:
                        tp, tgt = real, UcsFile.read(real)
                        break
                    except Exception:
                        continue
            pairs.append(FilePair(sp.name, module, sp, src, tp, tgt))
    tr = Translation(source_lang.lower(), target, _folder_name(resolved, target), pairs, mem)
    _classify(tr)
    return tr


def _classify(tr: Translation) -> None:
    # Traducciones conocidas por texto original, para sugerir en IDs nuevos o movidos.
    by_text: dict[str, str] = {}
    for ids in tr.memory.files.values():
        for o, t in ids.values():
            if t != o:
                by_text.setdefault(o, t)
    for p in tr.pairs:
        src, tgt = p.source.to_dict(), (p.target.to_dict() if p.target else {})
        for i, s in src.items():
            t = tgt.get(i)
            if t is not None and t != s:
                by_text.setdefault(s, t)
    for p in tr.pairs:
        mem = tr.memory.files.get(p.name.lower(), {})
        src, tgt = p.source.to_dict(), (p.target.to_dict() if p.target else {})
        p.rows = []
        for i, s in sorted(src.items()):
            t = tgt.get(i)
            m = mem.get(i)
            if m is not None and m[0] != s:
                p.rows.append(Row(i, s, t, CAMBIO, by_text.get(s) or m[1], m[0]))
            elif not _has_letters(s):
                p.rows.append(Row(i, s, t, TRADUCIDO))      # vacío o solo números: nada que traducir
            elif t is None or t == s:
                p.rows.append(Row(i, s, t, SIN_TRADUCIR, by_text.get(s) or (m[1] if m else None)))
            else:
                p.rows.append(Row(i, s, t, TRADUCIDO))
        p.extra = {i: t for i, t in tgt.items() if i not in src}


@dataclass
class TranslationSave:
    plan: object
    files: list[str]
    changed: int


def plan_save(tr: Translation, patch, edits: dict[tuple[str, int], str], *, files: list[str] | None = None,
              description: str = "") -> TranslationSave:
    """Plan que guarda en el parche las copias traducidas y la memoria.

    `edits` mapea (archivo, ID) → traducción. Se escriben los archivos con
    cambios y los de `files` (por ejemplo, para guardar en el parche una
    traducción que hoy solo está en la carpeta del mod)."""
    if patch is None:
        raise DawnToolError("Hace falta el mod de parches para guardar traducciones.")
    nombres = {n.lower() for n, _i in edits} | {f.lower() for f in (files or [])}
    if not nombres:
        raise DawnToolError("No hay traducciones que guardar.")
    mem = Memory(tr.source_lang, tr.target_lang, {k: dict(v) for k, v in tr.memory.files.items()})
    plan = patch.plan(description or f"Traducción al {tr.target_lang}: {', '.join(sorted(nombres))}")
    escritos, cambios = [], 0
    for p in tr.pairs:
        if p.name.lower() not in nombres:
            continue
        actual = p.target.to_dict() if p.target else {}
        out = UcsFile.parse(p.source.to_bytes())          # mismos IDs, orden y saltos que el original
        recuerdo = mem.files.setdefault(p.name.lower(), {})
        for r in p.rows:
            t = edits.get((p.name, r.id), edits.get((p.name.lower(), r.id)))
            if t is not None:
                cambios += t != (r.target if r.target is not None else r.source)
            else:
                t = actual.get(r.id, r.source)
            out.set_text(r.id, t)
            if t != r.source and t.strip():
                recuerdo[r.id] = (r.source, t)
            else:
                recuerdo.pop(r.id, None)
        for i, t in sorted(p.extra.items()):
            out.set_text(i, t)                             # IDs que solo tenía la traducción: se conservan
        rel = f"Locale/{tr.target_folder}/{p.name}"
        plan.write(rel, out.to_bytes())
        escritos.append(rel)
        if not recuerdo:
            mem.files.pop(p.name.lower(), None)
    plan.write(MEMORY_FILE, mem.to_bytes())
    return TranslationSave(plan, escritos, cambios)
