"""Lanzador de pruebas: abre Dark Crusade con el mod y, al cerrarlo, guarda el log.

    darkcrusade.exe -modname <mod> -dev -nomovies

Antes de abrir el juego se guarda una copia del warnings.log anterior, porque
el juego lo sobrescribe. Al terminar el proceso se espera a que no quede
ningún darkcrusade.exe abierto (Steam puede volver a lanzar el juego en otro
proceso) y se copia el log nuevo.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Callable

from dawn_tool import config
from dawn_tool.errors import ConfigError
from dawn_tool.logs import store


def command(game_dir: Path, mod: str, *, dev: bool = True, nomovies: bool = True,
            extra: tuple[str, ...] = ()) -> list[str]:
    exe = next((p for p in game_dir.iterdir() if p.name.lower() == config.GAME_EXE), None) \
        if game_dir.is_dir() else None
    if exe is None:
        raise ConfigError(f"No está {config.GAME_EXE} en {game_dir}.")
    cmd = [str(exe), "-modname", mod.removesuffix(".module")]
    if dev:
        cmd.append("-dev")
    if nomovies:
        cmd.append("-nomovies")
    return cmd + list(extra)


def game_running() -> bool:
    """¿Hay algún darkcrusade.exe abierto? (con tasklist, sin dependencias)."""
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {config.GAME_EXE}", "/NH"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return config.GAME_EXE in out.lower()


STEAM_GRACE = 60.0   # segundos que se espera a que Steam vuelva a lanzar el juego


def run_and_collect(game_dir: Path, mod: str, *, dev: bool = True, nomovies: bool = True,
                    progress: Callable[[str], None] | None = None,
                    popen: Callable[..., subprocess.Popen] = subprocess.Popen,
                    running: Callable[[], bool] = game_running,
                    poll: float = 2.0, grace: float = STEAM_GRACE,
                    clock: Callable[[], float] = time.monotonic,
                    sleep: Callable[[float], None] = time.sleep) -> Path | None:
    """Abre el juego, espera a que se cierre y devuelve la copia del log nuevo (o None).

    Con Steam abierto, `darkcrusade.exe` termina en el acto y Steam lo vuelve a lanzar unos segundos después
    (comprobado el 2026-12-01: el módulo de prueba se desinstaló antes de que arrancara el juego). Por eso,
    si el primer proceso termina sin haber escrito el log, se espera hasta `grace` segundos a que aparezca el
    juego relanzado, y después a que se cierre."""
    say = progress or (lambda _t: None)
    if running():
        raise ConfigError("Dark Crusade ya está abierto. Ciérralo antes de lanzar la prueba: "
                          "si no, el log mezclaría las dos sesiones.")
    old = store.find_log(game_dir)
    old_mtime = None
    if old is not None:
        store.archive(old)  # el juego lo va a sobrescribir
        old_mtime = old.stat().st_mtime
    cmd = command(game_dir, mod, dev=dev, nomovies=nomovies)
    say("Juego abierto; se espera a que lo cierres…")
    proc = popen(cmd, cwd=str(game_dir))
    proc.wait()

    def log_cambio() -> bool:
        actual = store.find_log(game_dir)
        return actual is not None and (old_mtime is None or actual.stat().st_mtime != old_mtime)

    if not running() and not log_cambio():
        # el proceso terminó sin jugar: probablemente Steam lo está relanzando
        say("Esperando a que Steam abra el juego…")
        fin = clock() + grace
        while clock() < fin and not running() and not log_cambio():
            sleep(poll)
    while running():
        sleep(poll)
    new = store.find_log(game_dir)
    if new is None:
        say("El juego no dejó warnings.log.")
        return None
    if old_mtime is not None and new.stat().st_mtime == old_mtime:
        say("El warnings.log no cambió: el juego no llegó a arrancar.")
        return None
    return store.archive(new)
