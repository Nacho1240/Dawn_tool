"""Genera el diccionario de nombres de RGD para un mod indexado, con caché.

Fuentes, en orden de prioridad (si dos nombres chocan, gana el primero):
1. Textos del mod y del juego que estén en el índice: .lua, .nil, .scar, .ai.
2. Textos sueltos de los demás mods instalados (M2; la mtime de su carpeta
   entra en la firma).
3. Cadenas de los ejecutables y DLL de la raíz del juego.
4. Archivos RGD_DIC de %APPDATA%\\DawnTool\\diccionarios: los que ponga el
   usuario, y `aprendidos.rgd_dic` y `manuales.rgd_dic` de index.coverage.

Se guarda en la caché con una firma de las fuentes: si no cambian, se lee de
ahí en vez de recorrer todo otra vez.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from dawn_tool import config
from dawn_tool.formats.rgd_dict import RgdDictionary
from dawn_tool.index.indexer import Index

TEXT_EXTS = (".lua", ".nil", ".scar", ".ai")


def user_dic_dir() -> Path:
    return config.config_path().parent / "diccionarios"


def _binaries(game_dir: Path) -> list[Path]:
    return sorted(p for p in game_dir.iterdir() if p.is_file() and p.suffix.lower() in (".exe", ".dll"))


MAX_OTHER_FILES = 30000


def _other_mod_folders(index: Index, game_dir: Path) -> list[Path]:
    """Carpetas de los mods instalados que no están en la cadena del mod abierto (M2)."""
    from dawn_tool.index.resolver import list_modules
    en_cadena = {m.name.lower() for m in index.resolved.modules}
    out = []
    try:
        mods = list_modules(game_dir)
    except Exception:
        return out
    for m in mods:
        if m.name.lower() in en_cadena:
            continue
        p = game_dir / (m.mod_folder or m.name)
        if p.is_dir():
            out.append(p)
    return out


def _other_mod_texts(index: Index, game_dir: Path):
    n = 0
    for folder in _other_mod_folders(index, game_dir):
        for root, _dirs, files in os.walk(folder):
            for f in files:
                if f.lower().endswith(TEXT_EXTS):
                    yield Path(root) / f
                    n += 1
                    if n >= MAX_OTHER_FILES:
                        return


def _signature(index: Index, game_dir: Path) -> str:
    h = hashlib.sha1(b"rgd-dic-v2")
    for p in _other_mod_folders(index, game_dir):
        h.update(f"{p}|{p.stat().st_mtime_ns}\n".encode())
    for si in index.sources:
        if si.spec.exists:
            st = si.spec.path.stat()
            h.update(f"{si.spec.path}|{si.count}|{st.st_mtime_ns}\n".encode())
    for p in index.paths():
        if p.endswith(TEXT_EXTS):
            e = index.winner(p)
            h.update(f"{p}|{e.size}|{e.mtime_ns}\n".encode())
    for p in _binaries(game_dir):
        st = p.stat()
        h.update(f"{p.name}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    d = user_dic_dir()
    if d.is_dir():
        for p in sorted(d.glob("*")):
            st = p.stat()
            h.update(f"{p.name}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:16]


def build_dictionary(index: Index, *, use_cache: bool = True) -> RgdDictionary:
    game_dir = index.resolved.game_dir
    sig = _signature(index, game_dir)
    cache = config.cache_dir() / f"rgd_nombres_{index.resolved.name.lower()}_{sig}.rgd_dic"
    if use_cache and cache.is_file():
        return RgdDictionary.load(cache)

    d = RgdDictionary()
    for p in index.paths():
        if p.endswith(TEXT_EXTS):
            try:
                d.add_from_lua(index.read(p).decode("latin-1"))
            except Exception:  # un texto ilegible no debe impedir el resto
                continue
    for p in _other_mod_texts(index, game_dir):
        try:
            d.add_from_lua(p.read_bytes().decode("latin-1"))
        except OSError:
            continue
    for p in _binaries(game_dir):
        try:
            d.add_from_binary(p.read_bytes())
        except OSError:
            continue
    ud = user_dic_dir()
    if ud.is_dir():
        for p in sorted(ud.glob("*")):
            if p.is_file():
                for h, n in RgdDictionary.load(p).items():
                    d.add_hash(h, n)
    if use_cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        for old in cache.parent.glob(f"rgd_nombres_{index.resolved.name.lower()}_*.rgd_dic"):
            try:
                os.remove(old)
            except OSError:
                pass
        d.save(cache)
    return d

