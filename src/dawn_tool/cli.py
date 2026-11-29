"""Interfaz de consola de Dawn Tool.

    dawn-tool config                 muestra la configuración y las instalaciones detectadas
    dawn-tool config --juego RUTA    guarda la carpeta del juego
    dawn-tool config --mod NOMBRE    guarda el mod (nombre del .module sin extensión)
    dawn-tool indexar                resuelve el mod, muestra sus orígenes y los problemas encontrados
    dawn-tool buscar TEXTO           busca en rutas, campos y valores de RGD y textos
    dawn-tool versiones RUTA         todas las versiones de un archivo y cuál gana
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


def _abrir_indice(args: argparse.Namespace):
    from dawn_tool.errors import ConfigError
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve

    cfg = config.load()
    game = cfg.require_game_dir()
    mod = getattr(args, "mod", None) or cfg.mod
    if not mod:
        raise ConfigError("No hay mod elegido. Usa `dawn-tool config --mod NOMBRE` o `--mod` en este comando.")
    r = resolve(game, mod)

    def prog(etq: str, hechos: int, total: int) -> None:
        print(f"\rIndexando {hechos}/{total} {etq[:40]:40}", end="", file=sys.stderr, flush=True)

    idx = Index.build(r, progress=prog if sys.stderr.isatty() else None)
    if sys.stderr.isatty():
        print("\r" + " " * 70 + "\r", end="", file=sys.stderr)
    return r, idx


def _cmd_indexar(args: argparse.Namespace) -> int:
    r, idx = _abrir_indice(args)
    print(f"Mod: {r.name}  ({' → '.join(m.name for m in r.modules)})")
    print(f"Idioma: {r.language}  ·  " + ", ".join(f"{k}={v}" for k, v in r.variables.items() if k != "LOCALE"))
    print("\nOrígenes (en orden de prioridad"
          + ("" if r.priority_verified else "; el orden entre carpetas y SGA no está verificado") + "):")
    for si in idx.sources:
        estado = f"{si.count:6} archivos" if si.spec.exists else "     no existe"
        if si.error:
            estado = f"  ERROR: {si.error}"
        print(f"  {si.rank + 1:2}. {si.spec.module:16} {si.spec.key:14} {estado}  {si.spec.path}")
    st = idx.stats()
    print(f"\n{st['rutas']} rutas, {st['versiones']} versiones, {st['pisadas']} pisadas por otro archivo "
          f"({st['segundos']} s)")
    if r.issues:
        print("\nProblemas:")
        for i in r.issues:
            print(f"  [{i.severity}] {i.message}")
    idx.close()
    return 0


def _cmd_buscar(args: argparse.Namespace) -> int:
    from dawn_tool.index.dictionary import build_dictionary
    from dawn_tool.search import Query, search

    _r, idx = _abrir_indice(args)
    dic = build_dictionary(idx)
    q = Query(args.texto, number=args.numero, paths=not args.solo_valores, fields=not args.solo_valores,
              values=True, texts=not args.sin_textos, folder=args.carpeta or "", limit=args.limite)
    res = search(idx, q, dic)
    ultimo = None
    for h in res.hits:
        if h.path != ultimo:
            print(f"\n{h.path}  [{idx.winner(h.path).source.label}]")
            ultimo = h.path
        if h.kind != "ruta":
            print(f"    {h.kind:5} {h.field} = {h.value!r}")
    print(f"\n{len(res.hits)} resultados en {res.files_scanned} archivos ({res.seconds:.1f} s)"
          + ("; se cortó en el límite" if res.truncated else ""))
    if res.errors:
        print(f"{len(res.errors)} archivos no se pudieron leer:")
        for p, e in res.errors[:10]:
            print(f"  {p}: {e}")
    idx.close()
    return 0


def _cmd_versiones(args: argparse.Namespace) -> int:
    _r, idx = _abrir_indice(args)
    v = idx.versions(args.ruta)
    if not v:
        print(f"'{args.ruta}' no existe en el mod ni en sus requeridos.")
        parecidas = idx.similar(args.ruta)
        if parecidas:
            print("¿Quisiste decir?")
            for p in parecidas:
                print(f"  {p}")
        idx.close()
        return 1
    for n, e in enumerate(v):
        print(f"{'gana ' if n == 0 else '     '} {e.source.label:42} {e.size:10} B  {e.original}")
    idx.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="dawn-tool", description="Herramientas para mods de Dark Crusade.")
    ap.add_argument("--version", action="version", version=f"dawn-tool {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("config", help="ver o cambiar la configuración local")
    c.add_argument("--juego", metavar="RUTA", help="carpeta de Dark Crusade")
    c.add_argument("--mod", metavar="NOMBRE", help="nombre del .module sin extensión")
    c.set_defaults(func=_cmd_config)

    i = sub.add_parser("indexar", help="resolver el mod y mostrar orígenes y problemas")
    i.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    i.set_defaults(func=_cmd_indexar)

    b = sub.add_parser("buscar", help="buscar en todo el mod")
    b.add_argument("texto", help="texto, patrón con * o número (con --numero)")
    b.add_argument("--numero", action="store_true", help="buscar un valor numérico")
    b.add_argument("--solo-valores", action="store_true", help="no buscar en rutas ni nombres de campo")
    b.add_argument("--sin-textos", action="store_true", help="no buscar dentro de .lua, .ai, .scar")
    b.add_argument("--carpeta", metavar="RUTA", help="limitar a una carpeta, por ejemplo attrib/ebps")
    b.add_argument("--limite", type=int, default=2000, help="máximo de resultados (2000)")
    b.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    b.set_defaults(func=_cmd_buscar)

    v = sub.add_parser("versiones", help="todas las versiones de un archivo")
    v.add_argument("ruta")
    v.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    v.set_defaults(func=_cmd_versiones)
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
