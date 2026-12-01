"""Copias con fecha de warnings.log.

El juego sobrescribe warnings.log en cada ejecución, así que antes de
analizarlo (y antes de lanzar el juego otra vez) se guarda una copia en
%LOCALAPPDATA%\\DawnTool\\logs. El nombre sale de la hora de inicio que trae
el propio log (`DARKCRUSADE started at ...`); si no la tiene, de la fecha del
archivo. Copiar dos veces el mismo log no crea un duplicado.
"""

from __future__ import annotations

import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from dawn_tool import config
from dawn_tool.logs.parser import WarningsLog

LOG_NAMES = ("warnings.log", "warnings.txt")


def logs_dir() -> Path:
    return config.data_dir() / "logs"


def find_log(game_dir: Path) -> Path | None:
    """warnings.log (o warnings.txt, que reportan algunos usuarios) en la raíz del juego."""
    if not game_dir.is_dir():
        return None
    by_name = {p.name.lower(): p for p in game_dir.iterdir() if p.is_file()}
    for n in LOG_NAMES:
        if n in by_name:
            return by_name[n]
    return None


def _digest(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def archive(src: Path, dest: Path | None = None) -> Path:
    """Copia el log con fecha y devuelve la copia (o la que ya existía con el mismo contenido)."""
    dest = dest or logs_dir()
    dest.mkdir(parents=True, exist_ok=True)
    started = WarningsLog.read(src).started
    when = started or datetime.fromtimestamp(src.stat().st_mtime)
    base = f"warnings_{when:%Y-%m-%d_%H%M%S}"
    digest = _digest(src)
    n = 1
    while True:
        cand = dest / (f"{base}.log" if n == 1 else f"{base}_{n}.log")
        if not cand.exists():
            shutil.copy2(src, cand)
            return cand
        if _digest(cand) == digest:
            return cand
        n += 1  # mismo inicio pero otro contenido: el juego siguió escribiendo


def archived(dest: Path | None = None) -> list[Path]:
    """Copias guardadas, la más nueva primero."""
    d = dest or logs_dir()
    if not d.is_dir():
        return []
    return sorted(d.glob("warnings_*.log"), key=lambda p: p.name, reverse=True)
