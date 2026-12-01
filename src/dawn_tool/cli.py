"""Interfaz de consola de Dawn Tool.

    dawn-tool config                 muestra la configuración y las instalaciones detectadas
    dawn-tool config --juego RUTA    guarda la carpeta del juego
    dawn-tool config --mod NOMBRE    guarda el mod (nombre del .module sin extensión)
    dawn-tool indexar                resuelve el mod, muestra sus orígenes y los problemas encontrados
    dawn-tool buscar TEXTO           busca en rutas, campos y valores de RGD y textos
    dawn-tool versiones RUTA         todas las versiones de un archivo y cuál gana
    dawn-tool diccionario            cuántos campos de los RGD tienen nombre; aprende nombres nuevos
    dawn-tool errores [LOG]         interpreta warnings.log (el último, o el indicado) con causa y acción
    dawn-tool lanzar                 abre el juego con el mod (-dev -nomovies) y al cerrarlo analiza el log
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


def _cmd_diccionario(args: argparse.Namespace) -> int:
    from dawn_tool.index.cache import DerivedCache
    from dawn_tool.index.coverage import analyze, save_names
    from dawn_tool.index.dictionary import build_dictionary

    r, idx = _abrir_indice(args)
    dic = build_dictionary(idx)
    cache = DerivedCache.for_mod(r.name)
    cov = analyze(idx, dic, cache)
    cache.save()
    print(f"{cov.files} RGD, {cov.hashes} campos distintos: {cov.named} con nombre ({cov.percent:.1f} %).")
    print(f"Apariciones sin nombre: {cov.unnamed_occurrences:,} de {cov.occurrences:,}.")
    if cov.learned:
        p = save_names(cov.learned)
        print(f"\nAprendidos {len(cov.learned)} nombres (guardados en {p}):")
        for h, n in sorted(cov.learned.items(), key=lambda x: x[1]):
            print(f"  0x{h:08x} = {n}")
    print(f"\nSiguen sin nombre ({len(cov.unknown)}), los más usados primero:")
    for u in cov.unknown[:args.mostrar]:
        print(f"  0x{u.hash:08x} {u.count:8,}  {u.context}   ({u.file})")
    idx.close()
    return 0


def _imprimir_diagnostico(diag, ruido: bool) -> None:
    log = diag.log
    print(f"Log: {log.path}  ({len(log.entries)} entradas"
          + (f", iniciado {log.started:%Y-%m-%d %H:%M:%S}" if log.started else "")
          + (f", opciones: {log.run_options}" if log.run_options else "") + ")")
    for f in diag.findings:
        if f.severity == "ruido" and not ruido:
            continue
        print(f"\n[{f.severity}] {f.title}  ({f.count} líneas)")
        print(f"  Causa: {f.cause}")
        print(f"  Qué hacer: {f.action}")
        for d in f.details[:15]:
            print("    " + d.replace("\n", "\n    "))
        if len(f.details) > 15:
            print(f"    … y {len(f.details) - 15} más")
    ocultos = len(diag.by_severity("ruido"))
    if ocultos and not ruido:
        print(f"\n({ocultos} grupos de ruido normal ocultos; usa --ruido para verlos)")


def _imprimir_historial(diag, game, idx) -> None:
    from dawn_tool.logs import history

    h = history.build(diag, game_dir=game, folders=history.folders_for(idx.resolved) if idx else None)
    print("\n== Historial ==\n" + h.summary())
    for p in h.new:
        print(f"\n[nuevo] {p.finding.title}  ({len(p.new_lines)} líneas nuevas)")
        for s in p.suspects[:10]:
            motivo = "tocó " + ", ".join(s.files) if s.files else "mismo intervalo"
            print(f"    {s.tx.created}  {s.tx.description}  [{s.tx.status}; {motivo}]  id {s.tx.id}")
    if h.new and any(s.applied for p in h.new for s in p.suspects):
        print("\nPara probar sin un cambio, deshazlo desde la subpestaña «Historial» de «Errores», en la interfaz.")


def _diagnosticar(args: argparse.Namespace, ruta: Path) -> int:
    from dawn_tool.logs import WarningsLog, diagnose

    idx = None
    if not args.sin_mod:
        _r, idx = _abrir_indice(args)
    game = config.load().game_dir
    diag = diagnose(WarningsLog.read(ruta), idx, game_dir=game)
    _imprimir_diagnostico(diag, args.ruido)
    _imprimir_historial(diag, game, idx)
    if idx:
        idx.close()
    return 1 if diag.by_severity("error") else 0


def _cmd_errores(args: argparse.Namespace) -> int:
    from dawn_tool.errors import ConfigError
    from dawn_tool.logs import store

    if args.log:
        ruta = Path(args.log)
    else:
        game = config.load().require_game_dir()
        actual = store.find_log(game)
        if actual is None:
            raise ConfigError(f"No hay warnings.log en {game}. Abre el juego una vez (o usa `dawn-tool lanzar`).")
        ruta = store.archive(actual)
        print(f"Copia guardada en {ruta}")
    return _diagnosticar(args, ruta)


def _cmd_lanzar(args: argparse.Namespace) -> int:
    from dawn_tool.errors import ConfigError
    from dawn_tool.logs import launcher

    cfg = config.load()
    game = cfg.require_game_dir()
    mod = args.mod or cfg.mod
    if not mod:
        raise ConfigError("No hay mod elegido. Usa `dawn-tool config --mod NOMBRE` o `--mod`.")
    print("Comando: " + " ".join(launcher.command(game, mod, dev=not args.sin_dev, nomovies=True)))
    ruta = launcher.run_and_collect(game, mod, dev=not args.sin_dev, progress=print)
    if ruta is None:
        return 1
    print(f"Log guardado en {ruta}")
    return _diagnosticar(args, ruta)


def _cmd_comparar(args: argparse.Namespace) -> int:
    from dawn_tool.diff import versions as v
    from dawn_tool.errors import ConfigError

    viejo, nuevo = Path(args.anterior), Path(args.nueva)
    for p in (viejo, nuevo):
        if not p.is_dir():
            raise ConfigError(f"No existe la carpeta {p}.")
    label = None
    if not args.sin_mod:
        _r, idx = _abrir_indice(args)
        from dawn_tool.index.dictionary import build_dictionary
        label = build_dictionary(idx).label
        idx.close()
    d = v.compare(viejo, nuevo, label=label, deep=args.contenido)
    print(d.summary())
    for kind in (v.CAMBIADO, v.NUEVO, v.BORRADO):
        fs = d.by_kind(kind)
        if fs:
            print(f"\n{kind} ({len(fs)}):")
        for f in fs[:args.mostrar]:
            print(f"  {f.rel}" + (" (por tamaño)" if f.by_size_only else ""))
            for c in d.fields.get(f.rel, [])[:10]:
                print(f"      {c.field}: {c.old!r} -> {c.new!r}")
        if len(fs) > args.mostrar:
            print(f"  … y {len(fs) - args.mostrar} más")
    if d.texts:
        print(f"\nTextos distintos ({len(d.texts)}):")
        for t in d.texts[:args.mostrar]:
            print(f"  {t.id} ({t.file}): {t.old!r} -> {t.new!r}")
    return 0


def _cmd_arbol(args: argparse.Namespace) -> int:
    from dawn_tool.attrib.squads import load_texts
    from dawn_tool.tech import tree as T

    _r, idx = _abrir_indice(args)
    tr = T.build(idx, load_texts(idx.resolved))
    razas = [args.raza] if args.raza else sorted(tr.races)
    errores = 0
    for race in razas:
        if race not in tr.races:
            print(f"No hay raza «{race}». Razas: {', '.join(sorted(tr.races))}")
            return 1
        ok, malos = tr.reachable(race)
        malas = [m for m in malos if m.category == T.ERROR]
        errores += len(malas)
        otras = len(malos) - len(malas)
        print(f"\n{race}: {len(ok)} se pueden conseguir, {len(malas)} no, {otras} de campaña, invocadas o sin usar")
        for m in malas:
            print(f"    {tr.label(m.path)}: {m.reason}")
        if args.todo:
            for m in malos:
                if m.category != T.ERROR:
                    print(f"    [{m.category}] {tr.label(m.path)}: {m.reason}")
    idx.close()
    return 1 if errores else 0


def _cmd_empaquetar(args: argparse.Namespace) -> int:
    from dawn_tool.pack import packager as pk

    _r, idx = _abrir_indice(args)
    pp = pk.plan_pack(idx, args.modulo, skip_redundant=args.sin_copias)
    print(f"{len(pp.files)} archivos al SGA {pp.mod_folder}\\{pp.archive_name}.sga; {len(pp.junk)} de desarrollo "
          f"fuera; {len(pp.redundant)} idénticos al juego base"
          + (" (fuera)." if args.sin_copias else " (incluidos; --sin-copias los deja fuera)."))
    for i in pp.issues:
        print(f"[{i.severity}] {i.text}")
    if args.revisar or pp.errors:
        idx.close()
        return 1 if pp.errors else 0
    res = pk.pack(idx, pp, Path(args.salida), progress=None)
    print(f"Listo en {res['carpeta']}: {res['archivos']} archivos, SGA de {res['tamano_sga'] / 1e6:.1f} MB, "
          f"{res['textos']} textos ({res['segundos']} s).")
    idx.close()
    return 0


def _cmd_conflictos(args: argparse.Namespace) -> int:
    from dawn_tool.diff import conflicts as c
    from dawn_tool.index.dictionary import build_dictionary
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve

    _r, a = _abrir_indice(args)
    b = Index.build(resolve(a.resolved.game_dir, args.otro))
    rep = c.detect(a, b, label=build_dictionary(a).label)
    print(rep.summary())
    for f in rep.real_conflicts[:args.mostrar]:
        print(f"\n{f.path}  ({f.kind}; A: {f.module_a}, B: {f.module_b})")
        for x in f.conflicts[:10]:
            print(f"    {x.field}: ancestro {x.base!r}, A {x.a!r}, B {x.b!r}")
    if len(rep.real_conflicts) > args.mostrar:
        print(f"\n… y {len(rep.real_conflicts) - args.mostrar} archivos más con conflicto")
    a.close()
    b.close()
    return 1 if rep.real_conflicts else 0


def _cmd_dependencias(args: argparse.Namespace) -> int:
    from collections import Counter

    from dawn_tool.index.dictionary import build_dictionary
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    from dawn_tool.texts.catalog import TextCatalog
    from dawn_tool.transplant import analysis as A
    from dawn_tool.transplant import deps as D

    rd, dst = _abrir_indice(args)
    if args.de:
        rs = resolve(dst.resolved.game_dir, args.de)
        src = Index.build(rs)
    else:
        rs, src = rd, dst
    raices = []
    for u in args.unidad:
        p = D.find_root(src, u)
        if p is None:
            print(f"No se encontró «{u}» en sbps ni en ebps de {rs.name}.")
            return 1
        raices.append(p)
    tree = D.build(src, raices, label=build_dictionary(src).label)
    an = A.analyze(tree, src, dst, TextCatalog.load(rs), TextCatalog.load(rd))
    print(f"{', '.join(raices)}\nde {rs.name} a {rd.name}: {an.summary()}")
    cuenta = Counter((f.dep.kind, f.status) for f in an.files)
    for kind in sorted({k for k, _s in cuenta}):
        print(f"  {kind:8} " + ", ".join(f"{s} {n}" for (k, s), n in sorted(cuenta.items()) if k == kind))
    if an.by_status(A.CHOCA):
        print("\nChocan con un archivo distinto del destino (se copiarán con otro nombre):")
        for f in an.by_status(A.CHOCA)[:args.mostrar]:
            print(f"    {f.dep.path}  (destino: {f.module_dst})")
    textos = [t for t in an.texts if t.status == A.TEXTO_CHOCA]
    if textos:
        print("\nTextos cuyo ID usa otro texto en el destino (se renumerarán):")
        for t in textos[:args.mostrar]:
            print(f"    ${t.id}: «{t.text[:50]}» / en el destino «{t.dst_text[:50]}»")
    rotos = {r.ref.target or r.ref.value: r for r in an.broken_requirements}
    if rotos:
        print("\nRequisitos que no existen en el destino (habrá que cambiarlos o traerlos también):")
        for k, r in list(rotos.items())[:args.mostrar]:
            print(f"    {k}  (lo pide {r.ref.source})")
    if tree.missing:
        print("\nReferencias que no existen ni en el origen:")
        for m in tree.missing[:args.mostrar]:
            print(f"    {m.source}: {m.field} = {m.value}")
    src.close()
    if src is not dst:
        dst.close()
    return 0


def _mostrar_y_aplicar(args, cp, plan) -> int:
    print(cp.summary())
    for w in cp.warnings:
        print(f"[aviso] {w}")
    for x in cp.dropped:
        print(f"[requisito quitado] {x}")
    filas = plan.preview()
    print(f"\nVista previa ({len(filas)} archivos en el parche):")
    for f in filas[:args.mostrar]:
        print(f"    {f.rel}")
    if len(filas) > args.mostrar:
        print(f"    … y {len(filas) - args.mostrar} más")
    if not args.aplicar:
        print("\nNo se escribió nada. Repite con --aplicar para guardarlo (con respaldo y deshacer).")
        return 0
    plan.apply()
    print("Listo. Se puede deshacer desde la pestaña «Parche».")
    return 0


def _destino_parche(args):
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    from dawn_tool.patch import PatchMod

    rd, dst = _abrir_indice(args)
    patch = PatchMod.for_index(dst)
    if patch is None:   # se abrió el mod original: trabajar sobre su parche, que lo tiene debajo
        patch = PatchMod(rd.game_dir, rd.name)
        if not patch.exists():
            PatchMod.require(dst)   # mismo mensaje que en la interfaz: hay que crear el parche
        dst.close()
        rd = resolve(rd.game_dir, patch.name)
        dst = Index.build(rd)
    return rd, dst, patch


def _cmd_trasplantar(args: argparse.Namespace) -> int:
    from dawn_tool.index.dictionary import build_dictionary
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    from dawn_tool.texts.catalog import TextCatalog
    from dawn_tool.transplant import analysis as A
    from dawn_tool.transplant import copier as C
    from dawn_tool.transplant import deps as D

    rd, dst, patch = _destino_parche(args)
    rs = resolve(rd.game_dir, args.de)
    src = Index.build(rs)
    raiz = D.find_root(src, args.unidad)
    if raiz is None:
        print(f"No se encontró «{args.unidad}» en {rs.name}.")
        return 1
    cat_d = TextCatalog.load(rd)
    an = A.analyze(D.build(src, [raiz], label=build_dictionary(src).label), src, dst, TextCatalog.load(rs), cat_d)
    cp = C.plan_transplant(an, src, dst, cat_d, prefix=args.prefijo or C.default_prefix(rs.name),
                           texts="destino" if args.textos_destino else "renumerar",
                           drop_broken=not args.conservar_requisitos)
    edificio = D.find_root(dst, args.edificio) if args.edificio else None
    if args.edificio and edificio is None:
        print(f"No se encontró el edificio «{args.edificio}» en el destino.")
        return 1
    produccion = [(edificio, cp.renames.get(raiz, raiz))] if edificio else []
    plan = C.build_plan(cp, patch, cat_d, label=build_dictionary(dst).label, production=produccion)
    return _mostrar_y_aplicar(args, cp, plan)


def _cmd_clonar(args: argparse.Namespace) -> int:
    from dawn_tool.index.dictionary import build_dictionary
    from dawn_tool.texts.catalog import TextCatalog
    from dawn_tool.transplant import copier as C
    from dawn_tool.transplant import deps as D

    rd, idx, patch = _destino_parche(args)
    raiz = D.find_root(idx, args.unidad)
    if raiz is None:
        print(f"No se encontró «{args.unidad}».")
        return 1
    cat = TextCatalog.load(rd)
    cp = C.plan_clone(idx, raiz, args.nuevo, entities=not args.sin_entidades, display=args.nombre, cat=cat)
    edificio = D.find_root(idx, args.edificio) if args.edificio else None
    produccion = [(edificio, cp.renames[raiz])] if edificio else []
    plan = C.build_plan(cp, patch, cat, label=build_dictionary(idx).label, production=produccion)
    return _mostrar_y_aplicar(args, cp, plan)


def _cmd_danados(args: argparse.Namespace) -> int:
    import time

    from dawn_tool.check import damaged as dm
    from dawn_tool.index.cache import DerivedCache
    from dawn_tool.patch import base_of

    r, idx = _abrir_indice(args)
    t = time.perf_counter()
    malos = dm.scan(idx, DerivedCache.for_mod(base_of(r.name) or r.name),
                    include_game=args.juego)
    print(f"{len(malos)} archivos dañados ({time.perf_counter() - t:.0f} s).")
    for d in malos:
        donde = "suelto" if d.removable else "dentro de un .sga"
        queda = f"; si se elimina, el juego usa la de {d.fallback}" if d.fallback else "; no hay otra versión"
        print(f"  {d.path}  [{d.module}, {donde}{queda}]\n      {d.error[:160]}")
    if not args.eliminar or not malos:
        idx.close()
        return 1 if malos else 0
    plan = dm.plan_delete(idx, malos)
    for p in plan.preview():
        print(f"    {p.kind.value}: {p.rel}")
    t2 = plan.apply()
    print(f"Eliminados, con respaldo en {t2.backup_dir}. Se puede deshacer desde «Archivos dañados» en la interfaz.")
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

    di = sub.add_parser("diccionario", help="cobertura del diccionario de campos y nombres aprendidos")
    di.add_argument("--mostrar", type=int, default=30, help="cuántos hashes sin nombre listar (30)")
    di.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    di.set_defaults(func=_cmd_diccionario)

    e = sub.add_parser("errores",help="interpretar warnings.log: causa y qué hacer")
    e.add_argument("log", nargs="?", help="log a revisar (por defecto, el warnings.log actual del juego)")
    e.add_argument("--ruido", action="store_true", help="mostrar también las advertencias normales")
    e.add_argument("--sin-mod", action="store_true", help="no abrir el mod (más rápido, menos detalle)")
    e.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    e.set_defaults(func=_cmd_errores)

    ar = sub.add_parser("arbol", help="árbol tecnológico: qué no se puede conseguir en cada raza y por qué")
    ar.add_argument("raza", nargs="?", help="solo esta raza (la carpeta: chaos, eldar…)")
    ar.add_argument("--todo", action="store_true", help="mostrar también lo de campaña y lo invocado")
    ar.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    ar.set_defaults(func=_cmd_arbol)

    em = sub.add_parser("empaquetar", help="validar el .module y armar en otra carpeta el mod con un SGA")
    em.add_argument("modulo", help="módulo a empaquetar (el .module sin extensión)")
    em.add_argument("salida", help="carpeta de salida (fuera de la carpeta del juego)")
    em.add_argument("--sin-copias", action="store_true", help="dejar fuera los archivos idénticos al juego base")
    em.add_argument("--revisar", action="store_true", help="solo revisar, sin escribir")
    em.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    em.set_defaults(func=_cmd_empaquetar)

    cf = sub.add_parser("conflictos", help="archivos y campos que chocan entre el mod y otro instalado")
    cf.add_argument("otro", help="nombre del otro mod (el .module sin extensión)")
    cf.add_argument("--mostrar", type=int, default=30, help="cuántos archivos con conflicto mostrar (30)")
    cf.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado como A")
    cf.set_defaults(func=_cmd_conflictos)

    de = sub.add_parser("dependencias", help="todo lo que necesita una unidad o un edificio y qué falta en el destino")
    de.add_argument("unidad", nargs="+", help="sbps o ebps: ruta (attrib/sbps/…) o nombre (chaos_marine_squad)")
    de.add_argument("--de", metavar="MOD", help="mod de origen (si no, el mismo: clonado)")
    de.add_argument("--mostrar", type=int, default=20, help="cuántos elementos mostrar por lista (20)")
    de.add_argument("--mod", metavar="NOMBRE", help="mod de destino en vez del configurado")
    de.set_defaults(func=_cmd_dependencias)

    da = sub.add_parser("danados", help="archivos del mod que no se pueden leer (modelos, texturas, eventos…)")
    da.add_argument("--eliminar", action="store_true", help="borrar los que están sueltos (con respaldo)")
    da.add_argument("--juego", action="store_true", help="revisar también los del juego base")
    da.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    da.set_defaults(func=_cmd_danados)

    tp = sub.add_parser("trasplantar", help="traer una unidad de otro mod al parche del mod (vista previa)")
    tp.add_argument("unidad", help="squad o entidad del otro mod: ruta o nombre")
    tp.add_argument("--de", metavar="MOD", required=True, help="mod de origen")
    tp.add_argument("--prefijo", help="prefijo para los archivos que chocan (por defecto, del nombre del origen)")
    tp.add_argument("--textos-destino", action="store_true",
                    help="si un ID de texto ya existe en el destino, usar su texto en vez de renumerar")
    tp.add_argument("--conservar-requisitos", action="store_true",
                    help="no quitar los requisitos a cosas que el destino no tiene (el juego no arrancará)")
    tp.add_argument("--edificio", help="edificio del destino que la produce (ruta o nombre)")
    tp.add_argument("--aplicar", action="store_true", help="escribir en el parche (si no, solo vista previa)")
    tp.add_argument("--mostrar", type=int, default=30, help="cuántos archivos de la vista previa mostrar (30)")
    tp.add_argument("--mod", metavar="NOMBRE", help="mod de destino en vez del configurado")
    tp.set_defaults(func=_cmd_trasplantar)

    cl = sub.add_parser("clonar", help="copiar un squad con otro nombre en el parche del mod (vista previa)")
    cl.add_argument("unidad", help="squad o entidad: ruta o nombre")
    cl.add_argument("nuevo", help="nombre de archivo de la copia (orden_squad_x_elite)")
    cl.add_argument("--nombre", help="nombre visible nuevo (texto del juego)")
    cl.add_argument("--sin-entidades", action="store_true", help="la copia usa las mismas entidades")
    cl.add_argument("--edificio", help="edificio que produce la copia (ruta o nombre)")
    cl.add_argument("--aplicar", action="store_true", help="escribir en el parche (si no, solo vista previa)")
    cl.add_argument("--mostrar", type=int, default=30, help="cuántos archivos de la vista previa mostrar (30)")
    cl.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    cl.set_defaults(func=_cmd_clonar)

    co = sub.add_parser("comparar", help="qué cambió entre dos versiones de un mod (dos carpetas)")
    co.add_argument("anterior", help="carpeta de la versión anterior")
    co.add_argument("nueva", help="carpeta de la versión nueva")
    co.add_argument("--contenido", action="store_true", help="comparar también modelos y texturas (lento)")
    co.add_argument("--mostrar", type=int, default=30, help="cuántas filas mostrar por grupo (30)")
    co.add_argument("--sin-mod", action="store_true", help="no abrir el mod (los campos salen como hash)")
    co.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    co.set_defaults(func=_cmd_comparar)

    la = sub.add_parser("lanzar", help="abrir el juego con el mod y analizar el log al cerrarlo")
    la.add_argument("--mod", metavar="NOMBRE", help="usar otro mod en vez del configurado")
    la.add_argument("--sin-dev", action="store_true", help="no pasar -dev al juego")
    la.add_argument("--ruido", action="store_true", help="mostrar también las advertencias normales")
    la.add_argument("--sin-mod", action="store_true", help="analizar sin abrir el mod")
    la.set_defaults(func=_cmd_lanzar)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # La consola de Windows (cp1252) no tiene «→» ni otros caracteres: que no corte el programa.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        return args.func(args)
    except DawnToolError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
