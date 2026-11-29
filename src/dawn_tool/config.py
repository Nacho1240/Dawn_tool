"""Configuración local: dónde está el juego y qué mod se usa.

Nada de esto vive en el repositorio. Orden de prioridad:

1. Variables de entorno DAWN_GAME_DIR y DAWN_MOD.
2. %APPDATA%\\DawnTool\\config.toml.
3. Nada: la interfaz ofrece la ruta detectada de Steam como sugerencia, pero
   no la usa sin que el usuario la confirme.

Los datos generados (caché, respaldos) van a %LOCALAPPDATA%\\DawnTool, nunca
dentro de la carpeta del juego ni del mod.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dawn_tool.errors import ConfigError

ENV_GAME_DIR = "DAWN_GAME_DIR"
ENV_MOD = "DAWN_MOD"
GAME_EXE = "darkcrusade.exe"
STEAM_FOLDER = "Dawn of War Dark Crusade"


@dataclass
class Config:
    game_dir: Path | None = None
    mod: str | None = None
    """Nombre del .module sin extensión, por ejemplo 'DOW3G_Data_DC'."""

    def require_game_dir(self) -> Path:
        if self.game_dir is None:
            raise ConfigError(
                "No está configurada la carpeta de Dark Crusade. "
                f"Defínela con `dawn-tool config --juego RUTA` o con la variable {ENV_GAME_DIR}."
            )
        if not is_game_dir(self.game_dir):
            raise ConfigError(
                f"La carpeta {self.game_dir} no parece una instalación de Dark Crusade "
                f"(no tiene {GAME_EXE} ni DXP2.module)."
            )
        return self.game_dir


def _appdata() -> Path:
    base = os.environ.get("APPDATA")
    return Path(base) if base else Path.home() / "AppData" / "Roaming"


def _localappdata() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) if base else Path.home() / "AppData" / "Local"


def config_path() -> Path:
    return _appdata() / "DawnTool" / "config.toml"


def data_dir() -> Path:
    return _localappdata() / "DawnTool"


def cache_dir() -> Path:
    return data_dir() / "cache"


def backup_dir() -> Path:
    return data_dir() / "backups"


def is_game_dir(path: Path) -> bool:
    return (path / GAME_EXE).is_file() and (path / "DXP2.module").is_file()


def load() -> Config:
    """Carga la configuración (archivo y luego variables de entorno encima)."""
    cfg = Config()
    p = config_path()
    if p.is_file():
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
            raise ConfigError(f"El archivo de configuración {p} no es TOML válido: {e}") from e
        if isinstance(data.get("game_dir"), str) and data["game_dir"]:
            cfg.game_dir = Path(data["game_dir"])
        if isinstance(data.get("mod"), str) and data["mod"]:
            cfg.mod = data["mod"]
    if os.environ.get(ENV_GAME_DIR):
        cfg.game_dir = Path(os.environ[ENV_GAME_DIR])
    if os.environ.get(ENV_MOD):
        cfg.mod = os.environ[ENV_MOD]
    return cfg


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def save(cfg: Config) -> Path:
    """Guarda la configuración en %APPDATA%\\DawnTool\\config.toml."""
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Configuración local de Dawn Tool"]
    if cfg.game_dir is not None:
        lines.append(f"game_dir = {_toml_str(str(cfg.game_dir))}")
    if cfg.mod:
        lines.append(f"mod = {_toml_str(cfg.mod)}")
    tmp = p.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


# ------------------------------------------------------------------ detección

_VDF_PATH = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"', re.IGNORECASE)


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg

        for hive, key, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(Path(winreg.QueryValueEx(k, value)[0]))
            except OSError:
                pass
    except ImportError:  # no es Windows
        pass
    pf86 = os.environ.get("ProgramFiles(x86)")
    if pf86:
        roots.append(Path(pf86) / "Steam")
    return roots


def steam_libraries(steam_root: Path) -> list[Path]:
    """Bibliotecas de Steam según libraryfolders.vdf (incluye la raíz)."""
    libs = [steam_root]
    vdf = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        text = vdf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return libs
    for m in _VDF_PATH.finditer(text):
        libs.append(Path(m.group(1).replace("\\\\", "\\")))
    return libs


def detect_game_dirs() -> list[Path]:
    """Instalaciones de Dark Crusade encontradas en Steam, sin duplicados."""
    found: list[Path] = []
    seen: set[str] = set()
    for root in _steam_roots():
        for lib in steam_libraries(root):
            cand = lib / "steamapps" / "common" / STEAM_FOLDER
            key = os.path.normcase(str(cand))
            if key not in seen and is_game_dir(cand):
                seen.add(key)
                found.append(cand)
    return found
