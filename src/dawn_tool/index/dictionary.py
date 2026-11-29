"""Genera el diccionario de nombres de RGD para un mod indexado, con caché.

Fuentes, en orden de prioridad (si dos nombres chocan, gana el primero):
1. Textos del mod y del juego que estén en el índice: .lua, .nil, .scar, .ai.
2. Cadenas de los ejecutables y DLL de la raíz del juego.
3. Archivos RGD_DIC que el usuario ponga en %APPDATA%\\DawnTool\\diccionarios.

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


def _signature(index: Index, game_dir: Path) -> str:
    h = hashlib.sha1(b"rgd-dic-v1")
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

