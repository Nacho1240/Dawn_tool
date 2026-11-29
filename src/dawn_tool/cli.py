"""Interfaz de consola de Dawn Tool.

    dawn-tool config                 muestra la configuración y las instalaciones detectadas
    dawn-tool config --juego RUTA    guarda la carpeta del juego
    dawn-tool config --mod NOMBRE    guarda el mod (nombre del .module sin extensión)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dawn_tool import __version__, config
from dawn_tool.errors import DawnToolError


def _cmd_config(args: argparse.Namespace) -> int:
    cfg = config.load()
    changed = False
    if args.juego is not None:
        p = Path(args.juego)
        if not config.is_game_dir(p):
            print(f"Aviso: {p} no parece una instalación de Dark Crusade "
                  f"(no tiene {config.GAME_EXE} ni DXP2.module). Se guarda igual.")
        cfg.game_dir = p
        changed = True
    if args.mod is not None:
        cfg.mod = args.mod.removesuffix(".module")
        changed = True
    if changed:
        print(f"Configuración guardada en {config.save(cfg)}")
        cfg = config.load()

    print(f"Archivo de configuración: {config.config_path()}")
    print(f"Carpeta del juego: {cfg.game_dir or '(sin definir)'}")
    print(f"Mod: {cfg.mod or '(sin definir)'}")
    if cfg.game_dir and cfg.mod and not (cfg.game_dir / f"{cfg.mod}.module").is_file():
        print(f"Aviso: no existe {cfg.mod}.module en la carpeta del juego.")
    detectadas = config.detect_game_dirs()
    if detectadas:
        print("Instalaciones detectadas en Steam:")
        for d in detectadas:
            print(f"  {d}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="dawn-tool", description="Herramientas para mods de Dark Crusade.")
    ap.add_argument("--version", action="version", version=f"dawn-tool {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("config", help="ver o cambiar la configuración local")
    c.add_argument("--juego", metavar="RUTA", help="carpeta de Dark Crusade")
    c.add_argument("--mod", metavar="NOMBRE", help="nombre del .module sin extensión")
    c.set_defaults(func=_cmd_config)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except DawnToolError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
