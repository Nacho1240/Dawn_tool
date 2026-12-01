"""Intérprete de warnings.log: cada regla dice la causa y qué hacer, revisando el mod.

Las reglas no se quedan en el texto del log: cruzan cada línea con el índice
del mod (si el archivo existe, si hay uno parecido, quién lo usa) y con los
.ucs de cada idioma. Sin índice funcionan igual, con menos detalle.

Severidades: `error` (algo no funciona en el juego), `aviso` (probablemente
un problema), `info` (para saber) y `ruido` (aparece también sin mods; no es
un error). Lo que tiene pinta de error y ninguna regla reconoce va a
"sin regla", nunca se descarta.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.indexer import Index
from dawn_tool.logs import refs
from dawn_tool.logs.parser import CLOSED_OK, LogEntry, WarningsLog
from dawn_tool.vfs import paths as vpaths

Severity = Literal["error", "aviso", "info", "ruido"]
SEVERITY_ORDER = {"error": 0, "aviso": 1, "info": 2, "ruido": 3}
Progress = Callable[[str, int, int], None]

# Carpetas de los juegos de Relic (no del mod) en la raíz de la instalación.
GAME_FOLDERS = {"w40k", "wxp", "dxp2", "dxp3", "engine", "graphicsoptions"}
SLOW_PHASE = 15.0   # segundos: fases de carga más largas se informan
_ERRORISH = re.compile(r"error|fail|unable|invalid|cannot|can't|could not|not found|bad |null|missing|"
                       r"exception|crash|assert|fatal", re.IGNORECASE)


@dataclass
class Finding:
    rule: str
    severity: Severity
    title: str
    cause: str
    action: str
    lines: list[int] = field(default_factory=list)     # líneas del log
    files: list[str] = field(default_factory=list)     # rutas del juego (normalizadas) para abrir en «Archivos»
    details: list[str] = field(default_factory=list)   # filas de detalle
    block: str = ""                                    # mod del bloque del log

    @property
    def count(self) -> int:
        return len(self.lines)


@dataclass
class Diagnosis:
    log: WarningsLog
    findings: list[Finding]
    seconds: float = 0.0

    def by_severity(self, *sev: Severity) -> list[Finding]:
        return [f for f in self.findings if f.severity in sev]


@dataclass
class _UcsInfo:
    path: Path
    rel: str          # 'DOW3G_Assets\\Locale\\Spanish\\DOW3G.ucs'
    language: str     # 'spanish'
    ids: set[int]
    lo: int
    hi: int


class _Ctx:
    def __init__(self, log: WarningsLog, index: Index | None, game_dir: Path | None,
                 progress: Progress | None, find_refs: bool) -> None:
        self.log = log
        self.index = index
        self.resolved = index.resolved if index else None
        self.game_dir = game_dir or (self.resolved.game_dir if self.resolved else None)
        if self.game_dir is None and log.working_dir:
            wd = Path(log.working_dir)
            self.game_dir = wd if wd.is_dir() else None
        self.progress = progress
        self.find_refs = find_refs
        self.used: set[int] = set()       # índices de entradas ya explicadas
        self.findings: list[Finding] = []
        self._ucs: list[_UcsInfo] | None = None

    def add(self, f: Finding) -> None:
        self.findings.append(f)

    def take(self, i: int) -> LogEntry:
        self.used.add(i)
        return self.log.entries[i]

    def block_name(self, i: int) -> str:
        b = self.log.block_of(i)
        return b.name if b else ""

    @property
    def language(self) -> str:
        if self.resolved:
            return self.resolved.language.lower()
        if self.game_dir is not None:
            from dawn_tool.index.resolver import locale_for
            mod = self.log.blocks[-1].name if self.log.blocks else ""
            return locale_for(self.game_dir, mod)[0].lower()
        return ""

    def ucs_files(self) -> list[_UcsInfo]:
        """Todos los .ucs de todos los idiomas, del juego y del mod."""
        if self._ucs is not None:
            return self._ucs
        out: list[_UcsInfo] = []
        g = self.game_dir
        if g is not None:
            folders: list[str] = []
            if self.resolved:
                folders = [m.mod_folder or m.name for m in self.resolved.modules]
            folders += ["Engine"]
            seen = set()
            for f in folders:
                loc = g / f / "Locale"
                if f.lower() in seen or not loc.is_dir():
                    continue
                seen.add(f.lower())
                for lang in loc.iterdir():
                    if not lang.is_dir():
                        continue
                    for p in sorted(lang.glob("*.ucs")):
                        try:
                            ids = UcsFile.read(p).ids()
                        except Exception:
                            continue
                        if ids:
                            out.append(_UcsInfo(p, str(p.relative_to(g)), lang.name.lower(), ids,
                                                min(ids), max(ids)))
        self._ucs = out
        return out


# ===================================================================== reglas


def _r_cierre(c: _Ctx) -> None:
    log = c.log
    for i, e in enumerate(log.entries):
        if e.message == CLOSED_OK:
            c.used.add(i)
    if log.closed_ok:
        c.add(Finding("cierre", "info", "El juego se cerró normalmente",
                      "La última línea es «Application closed without errors».", "Nada que hacer."))
        return
    if not log.entries:
        return
    ult = log.entries[-1]
    if ult.message.startswith("Shutting down Mod"):
        # 2026-12-01: tras 12 minutos de partida sin errores, «Salir a Windows» dejó el juego congelado con el
        # ratón capturado y hubo que cerrarlo desde el Administrador de tareas. El log termina aquí.
        jugo = any(e.message.startswith("Starting mission") for e in log.entries)
        c.add(Finding(
            "cierre", "aviso", "El juego se colgó al cerrarse",
            ("La partida se jugó y terminó; " if jugo else "") + "el log se corta al apagar el mod («Shutting down "
            "Mod»), sin «Application closed without errors». El juego se congeló al salir (o lo cerraste a la fuerza "
            "en ese momento). Los datos del mod ya se habían cargado y usado sin fallar, así que no apunta a un "
            "archivo concreto.",
            "Si vuelve a pasar, sal primero al menú principal y desde ahí a Windows. Para saber si lo causa un cambio "
            "del parche, repite una partida corta con el mod original (sin el parche) y sal igual: si también se "
            "congela, es del juego o del mod, no del parche. Con mods grandes suele influir la memoria del juego "
            "(32 bits) **[probable, sin comprobar]**.",
            lines=[e.line for e in log.last(5)], details=[e.full() for e in log.last(5)]))
        return
    fase = log.phase_before(len(log.entries) - 1)
    donde = f" durante «{fase.message}» ({fase.stamp})" if fase else ""
    c.add(Finding(
        "cierre", "error", f"El juego no se cerró normalmente{donde}",
        "Falta la línea final «Application closed without errors». El juego se colgó, se cerró solo "
        "(crash), lo cerraste a la fuerza o sigue abierto. La causa suele estar en las últimas líneas: "
        f"la última es la {ult.line}, «{ult.text[:120]}».",
        "Si el juego sigue abierto, ciérralo y vuelve a analizar. Si se colgó en una fase de carga, revisa "
        "los errores anteriores a esa fase (texturas, modelos o scripts que carga ahí). Con mods grandes, una "
        "causa probable es la memoria: el juego es de 32 bits y sin el parche de 4 GB (Large Address Aware) "
        "solo usa 2 GB; si no lo tienes, actívalo y vuelve a probar **[probable, sin comprobar]**. Para repetir "
        "la prueba, usa el lanzador de Dawn Tool: guarda cada log y lo analiza al cerrar el juego.",
        lines=[e.line for e in log.last(10)],
        details=[e.full() for e in log.last(10)]))


def _r_tiempos(c: _Ctx) -> None:
    ents = c.log.entries
    lentas = []
    for i, e in enumerate(ents):
        if not (e.category == "GAME" and e.message.endswith("...") and e.time is not None):
            continue
        # hasta la fase siguiente: los errores sueltos llevan la misma hora que la fase en curso
        nxt = next((x for x in ents[i + 1:] if x.time is not None and x.category in ("GAME", "APP")), None)
        if nxt is None:
            continue
        dur = nxt.time - e.time
        if dur >= SLOW_PHASE:
            lentas.append((e, dur))
    if lentas:
        c.add(Finding(
            "tiempos", "info", f"{len(lentas)} fases de carga tardaron más de {SLOW_PHASE:.0f} s",
            "Tiempos medidos entre una fase y la línea siguiente. Con mods grandes es normal que "
            "«Preloading all models» o «Initializing SCAR» tarden decenas de segundos.",
            "Solo para comparar entre pruebas: si una fase empieza a tardar mucho más que antes, el último "
            "cambio en esa área es sospechoso (modelos, texturas o scripts).",
            lines=[e.line for e, _ in lentas],
            details=[f"{d:6.1f} s  {e.message} ({e.stamp})" for e, d in lentas]))


_MODINIT = re.compile(r"^Initializing Mod ")


_BAD_MODULE = re.compile(r"^\(mod manager\) Failed to read field from MOD definition file '(.+?)'")
_NO_MOD = re.compile(r"^Unable to load MOD '(.+?)' -- trying to use default MOD")


def _r_mod_rechazado(c: _Ctx) -> None:
    """El juego no pudo leer un .module (2026-12-01: el parche tenía un UIName de 39 caracteres)."""
    from dawn_tool.formats.module import FIELD_MAX, ModuleFile
    malos: dict[str, list[int]] = {}
    for i, e in enumerate(c.log.entries):
        m = _BAD_MODULE.match(e.message) if e.category == "MOD" else None
        if m:
            c.used.add(i)
            malos.setdefault(m.group(1), []).append(e.line)
    sin_cargar = []
    for i, e in enumerate(c.log.entries):
        m = _NO_MOD.match(e.message) if e.category == "GAME" else None
        if m:
            c.used.add(i)
            sin_cargar.append((m.group(1), e.line))
    for archivo, lines in malos.items():
        nombre = archivo.removesuffix(".module")
        no = [ln for n, ln in sin_cargar if n.lower() == nombre.lower()]
        parche = nombre.lower().startswith("dawntool_")
        largos: list[tuple[str, int, int]] = []
        ruta = c.game_dir / archivo if c.game_dir is not None else None
        if ruta is not None and ruta.is_file():
            try:
                largos = ModuleFile.read(ruta).too_long()
            except Exception:
                largos = []
        cause = (f"El juego no pudo leer un campo de {archivo} y no cargó ese mod"
                 + (": abrió Dark Crusade sin mod (dxp2). Si después elegiste otro mod en el menú, jugaste con ese, "
                    "no con este." if no else "."))
        if largos:
            cause += " Campos más largos de lo que el juego acepta: " + "; ".join(
                f"{k} tiene {n} caracteres (máximo {mx})" for k, n, mx in largos) + "."
        elif ruta is not None and ruta.is_file():
            cause += " El archivo actual ya no tiene campos demasiado largos: si lo cambiaste después, vuelve a probar."
        if parche:
            cause += " Es el mod de parches de Dawn Tool: ningún cambio del parche llegó al juego."
            action = ("En la pestaña «Parche», usa «Reparar el parche» y vuelve a lanzar la prueba "
                      "desde «Errores».")
        else:
            action = ("Acorta los campos indicados" if largos else
                      f"Compara {archivo} con un .module que funcione (por ejemplo DXP2.module)") + (
                      f". Topes del juego: " + ", ".join(f"{k} {v}" for k, v in FIELD_MAX.items()) + " caracteres.")
        c.add(Finding("mod_rechazado", "error", f"El juego no aceptó {archivo}", cause, action,
                      lines=lines + no, files=[]))
    for nombre, ln in sin_cargar:
        if not any(a.removesuffix(".module").lower() == nombre.lower() for a in malos):
            c.add(Finding("mod_rechazado", "error", f"El juego no pudo cargar el mod {nombre}",
                          f"El juego no cargó «{nombre}» y abrió Dark Crusade sin mod.",
                          f"Revisa que exista {nombre}.module en la carpeta del juego y que el nombre de -modname "
                          "sea el del archivo sin extensión.", lines=[ln]))


def _r_mod(c: _Ctx) -> None:
    for i, e in enumerate(c.log.entries):
        if e.category == "MOD" and (_MODINIT.match(e.message) or e.message.startswith("Shutting down Mod")):
            c.used.add(i)
        if e.category == "MOD" and e.message.startswith("Loading Win Condition"):
            c.used.add(i)
    if not c.log.blocks:
        c.add(Finding("mod", "aviso", "El log no dice qué mod se cargó",
                      "No hay ninguna línea «MOD -- Initializing Mod». El juego se cerró antes de cargar "
                      "un mod o el log está incompleto.", "Vuelve a abrir el juego con el mod y revisa el log nuevo."))
        return
    for b in c.log.blocks:
        e = c.log.entries[b.start]
        esperado = c.resolved.name.lower() if c.resolved else ""
        otro = esperado and b.name.lower() != esperado
        sev: Severity = "aviso" if otro else "info"
        cause = f"El juego cargó «{b.name}», versión {b.version or '?'}."
        if otro:
            cause += (f" No es el mod abierto en Dawn Tool ({c.resolved.name}): las reglas que revisan "
                      "archivos miran el mod abierto, no el del log.")
        if b.name.lower() == "dxp2":
            cause += " Es el juego sin mod: el mod no se eligió o no se pudo cargar."
        c.add(Finding("mod", sev, f"Mod cargado: {b.name} {b.version}".strip(), cause,
                      "Abre en Dawn Tool el mismo mod del log." if otro else "Nada que hacer.",
                      lines=[e.line], block=b.name))


_FOLDER = re.compile(r"^Warning: Failed to (open|map) folder '(.+?)'\.?$")
_ARCHIVE = re.compile(r"^Warning: Failed to load archive '(.+?)'")
_FSFAIL = re.compile(r"^filepath failure, path does not exist '(.+?)'")


def _source_for(c: _Ctx, rel: str):
    if not c.resolved or not c.game_dir:
        return None
    want = rel.replace("/", "\\").lower().rstrip("\\")
    for s in c.resolved.sources:
        try:
            r = str(s.path.relative_to(c.game_dir)).lower()
        except ValueError:
            continue
        if r == want:
            return s
    return None


def _r_carpetas(c: _Ctx) -> None:
    ruido_carpetas: list[tuple[int, str]] = []
    grupos: dict[str, Finding] = {}
    for i, e in enumerate(c.log.entries):
        if e.category == "FILESYSTEM" and _FSFAIL.match(e.message):
            p = _FSFAIL.match(e.message).group(1)
            if p.lower().startswith("engine\\"):
                c.used.add(i)
                ruido_carpetas.append((e.line, p))
            continue
        if e.category not in ("MOD", "GAME"):
            continue
        m = _FOLDER.match(e.message)
        if m:
            p = m.group(2)
            top = p.split("\\", 1)[0].lower()
            spec = _source_for(c, p)
            c.used.add(i)
            if spec is not None and spec.exists:
                grupos.setdefault("ahora", Finding(
                    "carpeta", "info", "Carpetas que faltaban cuando se generó el log y ahora existen",
                    "El juego no las encontró, pero hoy están en el disco: el log es anterior a ese cambio.",
                    "Vuelve a probar el juego para tener un log al día.")).lines.append(e.line)
                grupos["ahora"].details.append(p)
            elif top in GAME_FOLDERS or (spec is not None and "%" in spec.template):
                ruido_carpetas.append((e.line, p))
            else:
                f = grupos.setdefault("falta", Finding(
                    "carpeta", "aviso", "Carpetas del mod que el juego no encontró",
                    "El .module declara estas carpetas (DataFolder) y no existen. Si son opcionales "
                    "(idioma, niveles de detalle) no pasa nada; si deberían tener datos, el juego no los ve.",
                    "Revisa en «Resumen» los orígenes del mod: crea la carpeta, corrige la ruta en el "
                    ".module o borra esa línea."))
                f.lines.append(e.line)
                f.details.append(p)
            continue
        m = _ARCHIVE.match(e.message)
        if m:
            p = m.group(1)
            c.used.add(i)
            name = p.rsplit("\\", 1)[-1]
            top = p.split("\\", 1)[0]
            if name.lower() == ".sga":
                f = grupos.setdefault("vacio", Finding(
                    "sga_vacio", "aviso", "Líneas ArchiveFile vacías en los .module",
                    "Un «ArchiveFile.N =» sin valor hace que el juego busque un archivo llamado «.sga». "
                    "Es inofensivo, pero ensucia el log.",
                    "Borra la línea «ArchiveFile.N =» vacía de cada .module indicado (con respaldo previo)."))
                f.lines.append(e.line)
                f.details.append(f"{top}.module (pide '{p}')")
            elif name.lower() == "w40kdatagoty.sga" or top.lower() in GAME_FOLDERS:
                ruido_carpetas.append((e.line, p))
            else:
                f = grupos.setdefault("sga", Finding(
                    "sga", "error", "Archivos .sga del mod que no se pudieron cargar",
                    "El .module declara un ArchiveFile que no existe o está dañado: todo lo que traiga "
                    "ese .sga falta en el juego.",
                    "Comprueba que el .sga exista con ese nombre exacto, o corrige o borra la línea "
                    "ArchiveFile del .module."))
                f.lines.append(e.line)
                f.details.append(p)
    for f in grupos.values():
        c.add(f)
    if ruido_carpetas:
        c.add(Finding(
            "carpeta", "ruido", f"{len(ruido_carpetas)} carpetas o archivos opcionales que no existen",
            "El juego prueba carpetas de idioma, de niveles de detalle (Full, High) y el W40kDataGOTY.sga de "
            "la versión en caja. En la versión de Steam no existen y aparecen igual sin mods.",
            "Nada que hacer.", lines=[n for n, _ in ruido_carpetas], details=[p for _, p in ruido_carpetas]))


_OVERLAP = re.compile(r"^Failed to load file (.+?) due to overlapping range with (.+?)\s*$")


def _ucs_by_rel(c: _Ctx, rel: str) -> _UcsInfo | None:
    low = rel.replace("/", "\\").lower()
    return next((u for u in c.ucs_files() if u.rel.lower() == low), None)


def _r_ucs_superpuesto(c: _Ctx) -> None:
    pares: dict[tuple[str, str], list[int]] = {}
    for i, e in enumerate(c.log.entries):
        if e.category == "LOCALIZER":
            m = _OVERLAP.match(e.message)
            if m:
                c.used.add(i)
                pares.setdefault((m.group(1), m.group(2)), []).append(e.line)
    for (a, b), lines in pares.items():
        ua, ub = _ucs_by_rel(c, a), _ucs_by_rel(c, b)
        title = f"{a} no se carga: su rango de IDs choca con {b}"
        base = ("El juego mira el rango de cada .ucs (del ID menor al mayor) y no carga un archivo si su "
                "rango se cruza con el de otro ya cargado, aunque no repitan IDs.")
        if ua is None or ub is None:
            c.add(Finding("ucs_rango", "aviso", title, base + " No se pudieron leer los archivos para comparar.",
                          "Revisa los dos .ucs: renumera uno a un rango libre o junta sus textos en uno.",
                          lines=lines))
            continue
        det = [f"{a}: {len(ua.ids)} textos, IDs {ua.lo}–{ua.hi}",
               f"{b}: {len(ub.ids)} textos, IDs {ub.lo}–{ub.hi}"]
        faltan = ua.ids - ub.ids
        if not faltan:
            juego = a.split("\\", 1)[0].lower() in GAME_FOLDERS
            if juego:
                accion = ("Nada que hacer: el mod trae su propia copia de ese archivo y la usa en lugar de "
                          "la del juego.")
            else:
                accion = (f"Se puede sacar {a} de la carpeta Locale (con respaldo): todos sus textos ya "
                          f"están en {b}, así que solo genera esta advertencia.")
            c.add(Finding("ucs_rango", "info", title,
                          base + f" Aquí no se pierde nada: {b} ya trae los {len(ua.ids)} textos de {a}.",
                          accion, lines=lines, details=det))
        else:
            ej = ", ".join(str(x) for x in sorted(faltan)[:8])
            c.add(Finding("ucs_rango", "error", title,
                          base + f" {len(faltan)} textos de {a} no están en {b} y no se ven en el juego "
                                 f"(por ejemplo {ej}).",
                          f"Pasa esos textos a {b}, o renumera {a} a un rango que no se cruce con ningún "
                          "otro .ucs (y cambia los $ID que los usan).",
                          lines=lines, details=det + [f"falta en {b}: {x}" for x in sorted(faltan)[:200]]))


_NOEXIST = re.compile(r"^Requested string ID '(\d+)' does not exist!")
_NORANGE = re.compile(r"^Requested string ID '(\d+)' does not fit in a valid key range!")


def _es_juego(u: _UcsInfo) -> bool:
    return u.rel.split("\\", 1)[0].lower() in GAME_FOLDERS


def _ampliable(activos: list[_UcsInfo], i: int) -> _UcsInfo | None:
    """El .ucs del mod que puede crecer hasta i sin que su rango se cruce con otro."""
    best: tuple[int, _UcsInfo] | None = None
    for u in activos:
        if _es_juego(u):
            continue
        lo, hi = min(u.lo, i), max(u.hi, i)
        # Solo cuentan los rangos que hoy no se cruzan con u: los que ya chocan no cambian al ampliarlo.
        if any(o.path != u.path and not (o.lo <= u.hi and u.lo <= o.hi) and o.lo <= hi and lo <= o.hi
               for o in activos):
            continue
        d = min(abs(i - u.lo), abs(i - u.hi))
        if best is None or d < best[0]:
            best = (d, u)
    return best[1] if best else None


def _r_textos(c: _Ctx) -> None:
    noex: dict[int, list[int]] = defaultdict(list)
    norange: dict[int, list[int]] = defaultdict(list)
    for i, e in enumerate(c.log.entries):
        if e.category != "LOCALIZER":
            continue
        m = _NOEXIST.match(e.message)
        if m:
            c.used.add(i)
            noex[int(m.group(1))].append(e.line)
            continue
        m = _NORANGE.match(e.message)
        if m:
            c.used.add(i)
            norange[int(m.group(1))].append(e.line)
    if not noex and not norange:
        return
    buscado = c.index is not None and c.find_refs
    usos: dict[int, list[str]] = {}
    if buscado:
        usos = refs.find_ucs_refs(c.index, set(noex) | set(norange), progress=c.progress)
    ucs = c.ucs_files()
    lang = c.language
    activos = [u for u in ucs if not lang or u.language == lang]
    otros = [u for u in ucs if lang and u.language != lang]

    def en_otro_idioma(i: int) -> _UcsInfo | None:
        return next((u for u in otros if i in u.ids), None)

    def dueno(i: int) -> _UcsInfo | None:
        """El .ucs cargado cuyo rango cubre el ID (primero los del mod)."""
        return next((u for u in activos if u.lo <= i <= u.hi and not _es_juego(u)), None) or \
            next((u for u in activos if u.lo <= i <= u.hi), None)

    def fila(i: int, extra: str = "") -> str:
        u = usos.get(i, [])
        if u:
            donde = f"lo usa {u[0]}" + (f" (+{len(u) - 1} más)" if len(u) > 1 else "")
        else:
            donde = "ningún RGD, .ai ni .scar lo nombra" if buscado else ""
        return f"${i}" + (f": {donde}" if donde else "") + extra

    def archivos(ids_: list[int]) -> list[str]:
        return sorted({p for i in ids_ for p in usos.get(i, [])})

    def lineas(tabla: dict[int, list[int]], ids_: list[int]) -> list[int]:
        return sorted(n for i in ids_ for n in tabla[i])

    sin_uso_txt = " no aparecen en ningún RGD, .ai ni .scar: los pide la interfaz, un .lua o un mapa."

    # 1. Existen en otro idioma: a la traducción le faltan (vale para los dos mensajes del juego).
    todos = {**noex, **norange}
    traducir = {i: u for i in todos if (u := en_otro_idioma(i)) is not None}
    if traducir:
        lista = sorted(traducir)
        origen = sorted({u.rel for u in traducir.values()})
        c.add(Finding(
            "texto_sin_traducir", "error",
            f"{len(lista)} textos existen en otro idioma pero faltan en el activo ({lang})",
            "El juego los pide y no están en los .ucs del idioma activo, pero sí en los de otro idioma: a la "
            "traducción le faltan esas entradas (o le falta un archivo entero).",
            f"Copia esas líneas desde {', '.join(origen)} al .ucs equivalente de Locale\\{lang.capitalize()} y "
            "tradúcelas.",
            lines=sorted(n for i in lista for n in todos[i]), files=archivos(lista),
            details=[fila(i, f" — está en {traducir[i].rel}") for i in lista]))

    # 2. Dentro del rango de un .ucs cargado, pero sin texto.
    nadie = sorted(i for i in noex if i not in traducir)
    del_juego = [i for i in nadie if (u := dueno(i)) is not None and _es_juego(u)]
    del_mod = [i for i in nadie if i not in del_juego]
    if del_mod:
        sin_uso = [i for i in del_mod if buscado and i not in usos]
        c.add(Finding(
            "texto_inexistente", "aviso", f"{len(del_mod)} textos que ningún .ucs del mod define",
            "El juego pide estos textos y ningún .ucs los define, en ningún idioma: el mod los nombra con $ID "
            "pero nunca se escribieron. En el juego se ven vacíos o como «$ID»."
            + (f" De ellos, {len(sin_uso)}{sin_uso_txt}" if sin_uso else ""),
            "Agrega cada ID al .ucs indicado en su fila (su rango ya lo cubre), o cambia el $ID en el archivo "
            "que lo usa por uno que exista. Doble clic en una fila abre el archivo.",
            lines=lineas(noex, del_mod), files=archivos(del_mod),
            details=[fila(i, f" — agrégalo a {u.rel}" if (u := dueno(i)) else "") for i in del_mod]))
    if del_juego:
        por_archivo = sorted({dueno(i).rel for i in del_juego})
        copias = set()
        for rel in por_archivo:
            nombre = rel.rsplit("\\", 1)[-1].lower()
            copia = next((u for u in activos if not _es_juego(u) and u.rel.lower().endswith("\\" + nombre)), None)
            if copia:
                copias.add(copia.rel)
        sin_uso = [i for i in del_juego if buscado and i not in usos]
        accion = ("No sirve agregarlos en un .ucs nuevo del mod: su rango se cruzaría con el del juego y no se "
                  "cargaría. ")
        if copias:
            accion += "El mod ya trae su propia copia: agrégalos en " + ", ".join(sorted(copias)) + ". "
        accion += ("Si no, haz que el mod traiga su copia de ese .ucs del juego con estos textos agregados (la "
                   "copia del mod se carga primero), o cambia el $ID en los archivos que lo usan por IDs del "
                   "rango del mod.")
        c.add(Finding(
            "texto_rango_juego", "aviso",
            f"{len(del_juego)} textos que faltan en el rango de los .ucs del juego base",
            "El mod pide IDs que caen dentro del rango de " + ", ".join(por_archivo) + ", pero no están "
            "ahí. Suele pasar con datos copiados de otra versión del juego o de otro mod."
            + (f" De ellos, {len(sin_uso)}{sin_uso_txt}" if sin_uso else ""),
            accion, lines=lineas(noex, del_juego), files=archivos(del_juego),
            details=[fila(i, f" — rango de {dueno(i).rel}") for i in del_juego]))

    # 3. Fuera del rango de todos los .ucs cargados.
    fuera = sorted(i for i in norange if i not in traducir)
    if fuera:
        locale_issue = next((x for x in (c.resolved.issues if c.resolved else [])
                             if "Locale" in x.message and x.severity == "error"), None)
        if locale_issue is not None:
            sev: Severity = "error"
            cause = locale_issue.message
            action = "Copia la carpeta de idioma del mod o cambia el idioma, como indica la causa."
        else:
            sev = "aviso"
            cause = ("Ningún .ucs cargado tiene un rango que cubra estos IDs y no existen en ningún idioma: el "
                     "mod los nombra pero nadie escribió el texto.")
            action = ("Agrega cada ID al .ucs del mod indicado en su fila: ampliar su rango hasta ese número no "
                      "lo cruza con ningún otro. O cambia el $ID en el archivo que lo usa.")

        def donde(i: int) -> str:
            if locale_issue is not None:
                return ""
            u = _ampliable(activos, i)
            return f" — se puede agregar a {u.rel}" if u else " — ningún .ucs del mod puede crecer hasta ese ID"

        c.add(Finding(
            "texto_fuera_de_rango", sev, f"{len(fuera)} textos fuera del rango de los .ucs cargados", cause,
            action, lines=lineas(norange, fuera), files=archivos(fuera),
            details=[fila(i, donde(i)) for i in fuera]))


_BLUEPRINT = re.compile(r"^Failed to load blueprint for (.+?)!?\s*$")
_FAILED_LOAD = re.compile(r"^Failed to load '(.+?)'")
_UNABLE = re.compile(r"^(.*?): Unable to open file!?$")
_MISSION = re.compile(r"^Beginning (?:skirmish )?mission '(.+?)'")


def _r_archivos(c: _Ctx) -> None:
    mision = ""  # el último mapa que empezó a cargarse antes de la línea
    grupos: dict[str, Finding] = {}
    for i, e in enumerate(c.log.entries):
        mm = _MISSION.match(e.message) if e.category == "GAME" else None
        if mm:
            mision = mm.group(1)
            continue
        m = _BLUEPRINT.match(e.message) or (_FAILED_LOAD.match(e.message) if e.category == "GAME" else None)
        if not m:
            continue
        c.take(i)
        raw = m.group(1)
        path = vpaths.normalize(raw)
        lines = [e.line]
        # La línea siguiente con la misma hora suele ser la consecuencia (modelo vacío).
        if i + 1 < len(c.log.entries):
            n = c.log.entries[i + 1]
            if n.stamp == e.stamp and _UNABLE.match(n.message):
                c.used.add(i + 1)
                lines.append(n.line)
        cause, action, sev, files = _explicar_archivo(c, path, raw, mision)
        f = grupos.setdefault(path, Finding("archivo", sev, f"No se pudo cargar {raw}", cause, action,
                                            files=files, block=c.block_name(i)))
        f.lines.extend(lines)
    for f in grupos.values():
        c.add(f)
    # «Unable to open file» sueltos
    sueltos = [(i, e) for i, e in enumerate(c.log.entries) if i not in c.used and _UNABLE.match(e.message)]
    if sueltos:
        for i, _ in sueltos:
            c.used.add(i)
        c.add(Finding("archivo", "aviso", f"{len(sueltos)} archivos que el juego no pudo abrir",
                      "El juego intentó abrir estos archivos y no los encontró. Una ruta que termina en «/» "
                      "indica que el nombre llegó vacío (un campo sin valor en un RGD).",
                      "Busca la ruta en «Buscar» para ver qué archivo la pide.",
                      lines=[e.line for _, e in sueltos], details=[e.text for _, e in sueltos]))


def _explicar_archivo(c: _Ctx, path: str, raw: str, mision: str) -> tuple[str, str, Severity, list[str]]:
    idx = c.index
    # Un ebps que falla al cargar una partida suele ser un objeto del mapa (árboles, ruinas).
    donde = f" Se pidió al cargar el mapa «{mision}»." if mision and path.startswith("attrib/ebps/") else ""
    if idx is None:
        return ("El juego no encontró el archivo o no pudo leerlo." + donde,
                "Abre el mod en Dawn Tool para revisar si existe y buscar nombres parecidos.", "error", [])
    if path in idx:
        return ("El archivo existe en el mod, pero el juego no pudo cargarlo: puede estar dañado o le falta "
                "algo que necesita (su modelo o una tabla de la que hereda)." + donde,
                "Ábrelo en «Archivos» y revisa si se lee bien; compáralo con una versión que funcione.",
                "error", [path])
    files: list[str] = []
    extra = ""
    lua = path.rsplit(".", 1)[0] + ".lua"
    if path.endswith(".rgd") and lua in idx:
        extra = (f" Existe {lua}, pero no su versión compilada (.rgd): el juego lee los RGD, así que falta "
                 "compilar ese .lua.")
        files.append(lua)
    sim = [s for s in idx.similar(path) if s != path]
    if sim:
        extra += " Archivos parecidos: " + ", ".join(sim[:5]) + "."
        files.extend(sim[:5])
    action = ("Crea el archivo (por ejemplo, clonando uno parecido), corrige el nombre en quien lo pide o "
              "quita el objeto del mapa.") if donde else \
        "Crea el archivo o corrige la ruta en el archivo que lo pide (búscala en «Buscar»)."
    return ("El archivo no existe en el mod, en sus mods requeridos ni en el juego base." + extra + donde,
            action, "error", files)


_D3D = re.compile(r"^Error: (D3DERR_\w+|E_\w+)")


def _r_d3d(c: _Ctx) -> None:
    grupos: dict[tuple[str, str], Finding] = {}
    for i, e in enumerate(c.log.entries):
        m = _D3D.match(e.message)
        if not m:
            continue
        c.used.add(i)
        call = next((x.strip()[len("Call: "):].strip("[]") for x in e.extra if x.strip().startswith("Call:")), "")
        fase = c.log.phase_before(i)
        key = (m.group(1), call)
        if key not in grupos:
            cause = f"Error de Direct3D {m.group(1)}" + (f" en «{call}»" if call else "") + \
                (f", durante «{fase.message}»" if fase else "") + "."
            action = "Revisa las líneas cercanas del log."
            if "LockRect" in call:
                cause += (" El juego no pudo bloquear una textura para cargarla en la tarjeta. Suele pasar con "
                          "texturas que la tarjeta no acepta: tamaño que no es potencia de 2, DXT con lados que "
                          "no son múltiplo de 4, o un .rsh, .wtp o .dds dañado. **[probable, sin comprobar]**")
                action = ("Revisa los modelos en «Texturas» y los archivos dañados. Si coincide con un cambio "
                          "reciente de texturas, prueba sin él. Si el juego funciona bien, puede ser solo una "
                          "advertencia del controlador.")
            grupos[key] = Finding("d3d", "aviso", f"Error de gráficos {m.group(1)}", cause, action,
                                  details=[e.full()], block=c.block_name(i))
        grupos[key].lines.append(e.line)
    for f in grupos.values():
        f.title += f" ({f.count} veces)"
        c.add(f)


_SONIDO_RAIZ = re.compile(r"SOUND -- missing root default files for file (\S+)", re.IGNORECASE)


def _r_sonido_raiz(c: _Ctx) -> None:
    """Una carpeta `Data\\sound` sin `_default.rat`/`_default.fda`: en vez de cada sonido, un pitido
    (comprobado el 2026-12-01: el parche tenía los sonidos del Venerable trasplantado y no los _default)."""
    lineas = []
    for i, e in enumerate(c.log.entries):
        if _SONIDO_RAIZ.search(e.text):
            c.used.add(i)
            lineas.append(e.line)
    if not lineas:
        return
    sin = []
    if c.game_dir is not None:
        for p in sorted(c.game_dir.iterdir()):
            snd = next((x for x in (p / "Data").glob("[Ss]ound")), None) if (p / "Data").is_dir() else None
            if snd is not None and snd.is_dir() and not (snd / "_default.rat").is_file():
                sin.append(f"{p.name}\\Data\\sound no tiene _default.rat")
    c.add(Finding("sonido_raiz", "error", "Una carpeta de sonido sin sus archivos _default",
                  "La carpeta «sound» de un módulo no tiene _default.rat y _default.fda (los valores por defecto "
                  "de los sonidos). Cada sonido que el juego busca ahí suena como un pitido. Pasa al copiar "
                  "sonidos a un mod que no tenía la carpeta, por ejemplo con un trasplante.",
                  "Si es el mod de parches, usa «Reparar el parche» en la pestaña «Parche». Si no, copia "
                  "_default.rat y _default.fda de la carpeta sound de otro mod (y el _default.rat de cada "
                  "subcarpeta).", lines=lineas, details=sin))


_SCAR_START = re.compile(r"SCAR ERROR|FATAL Scar Error|OnFatalScarError|Could not execute rule|"
                         r"Error loading script file|attempt to (call|index|perform|compare)", re.IGNORECASE)
_LUA_LINE = re.compile(r"Lua\s+(\S+?)\s+Ln\s+(\d+)|\[string \"(.+?)\"\]:(\d+)|([\w:/\\.-]+\.(?:scar|lua|ai))"
                       r"\D{0,3}(\d+)", re.IGNORECASE)


def _r_scar(c: _Ctx) -> None:
    ents = c.log.entries
    i = 0
    while i < len(ents):
        e = ents[i]
        if not _SCAR_START.search(e.text):
            i += 1
            continue
        grupo = [i]
        j = i + 1
        # la pila de llamadas sigue en las líneas siguientes (con o sin hora)
        while j < len(ents) and (_LUA_LINE.search(ents[j].text) or "Callstack" in ents[j].text
                                 or _SCAR_START.search(ents[j].text)) and j - i < 40:
            grupo.append(j)
            j += 1
        textos = []
        for k in grupo:
            c.used.add(k)
            textos.append(ents[k].full())
        archivos: list[str] = []
        det = []
        for t in textos:
            for m in _LUA_LINE.finditer(t):
                f = m.group(1) or m.group(3) or m.group(5)
                ln = m.group(2) or m.group(4) or m.group(6)
                p = vpaths.normalize(f)
                existe = c.index is not None and p in c.index
                det.append(f"{f}, línea {ln}" + ("" if c.index is None else (" (existe)" if existe else
                                                                               " (no está en el índice)")))
                if existe and p not in archivos:
                    archivos.append(p)
        nil = re.search(r"attempt to call (?:global|field|method) '(\w+)' \(a nil value\)", "\n".join(textos))
        cause = "Error en un script SCAR/Lua."
        action = "Abre el archivo en la línea indicada (la primera de la pila es donde falló)."
        if nil:
            cause += (f" Se llamó a «{nil.group(1)}», que no existe: nombre mal escrito o falta el import "
                      "del archivo que la define.")
            action += f" Busca «{nil.group(1)}» en «Buscar» (Textos) para ver dónde se define."
        if any("FATAL" in t for t in textos):
            cause += " El juego pausó la simulación por este error."
        c.add(Finding("scar", "error", f"Error de script: {e.text[:90]}", cause, action,
                      lines=[ents[k].line for k in grupo], files=archivos, details=det + textos,
                      block=c.block_name(i)))
        i = j


_BAD_ABILITY = re.compile(r"bad ability name: (\w+)")


def _r_ia(c: _Ctx) -> None:
    nombres: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(c.log.entries):
        m = _BAD_ABILITY.search(e.text)
        if m:
            c.used.add(i)
            nombres[m.group(1)].append(e.line)
    for nombre, lines in nombres.items():
        idx = c.index
        if idx is None:
            c.add(Finding("ia", "aviso", f"La IA pide la habilidad «{nombre}» y no la encuentra",
                          "Un script de IA (.ai) usa ese nombre de habilidad.",
                          "Abre el mod en Dawn Tool para revisar si la habilidad existe y quién la usa.",
                          lines=lines))
            continue
        rgd = f"attrib/abilities/{nombre.lower()}.rgd"
        ais = refs.find_word(idx, nombre, exts=(".ai",))
        rgds = [p for p in refs.find_word(idx, f"abilities\\{nombre}", exts=(".rgd",)) if p != rgd]
        if rgd not in idx:
            sim = idx.similar(rgd)
            cause = f"No existe {rgd}." + (f" Parecidos: {', '.join(sim[:5])}." if sim else "")
            action = "Corrige el nombre en los .ai o crea la habilidad."
            files = ais + sim[:5]
        elif not rgds:
            cause = (f"La habilidad existe ({rgd}), pero ninguna unidad ni edificio la tiene en sus "
                     "habilidades: la IA busca las habilidades entre las de sus unidades y no la encuentra. "
                     "**[probable]**")
            action = ("Agrega la habilidad a la unidad que debe usarla (ability_ext en su ebps), o quita la "
                      "táctica de los .ai indicados.")
            files = [rgd] + ais
        else:
            cause = (f"La habilidad existe ({rgd}) y la tienen {len(rgds)} entidades, pero la IA de esta raza no "
                     "la encuentra: quizá la unidad que la tiene no es de la raza cuya IA la pide, o no está "
                     "en el juego cuando la IA la busca. **[probable]**")
            action = "Compara la raza de los .ai que la piden con la de las unidades que la tienen."
            files = [rgd] + ais + rgds[:10]
        c.add(Finding("ia", "aviso", f"La IA pide la habilidad «{nombre}» y no la encuentra", cause, action,
                      lines=lines, files=files,
                      details=[f"la pide {p}" for p in ais] + [f"la tiene {p}" for p in rgds[:10]]))


_FATAL_PRE = re.compile(r"^Fatal Data Error loading (\w+?)Prerequisite - (.+?) '(.+?)' does not exist!")
_FATAL_EXT = re.compile(r"^Fatal Data Error for (\w+) '(.+?)' '(.+?)' extension!")
_FATAL_FIN = re.compile(r"(Failed load for step: 'MOD Data Validation'|Failed load for step: 'Mod Init'|"
                        r"Failed to initialize MOD '.+?'!|Failed to init MOD!)")


def _r_datos_fatales(c: _Ctx) -> None:
    """Un requisito que nombra algo que no existe: el juego no arranca (2026-12-01, un trasplante con requisitos
    a edificios e investigaciones que el destino no tiene; uno estaba en una ranura required_none con el campo
    sobrante, y el juego lo leyó igual)."""
    faltan, archivos, lines = [], [], []
    for i, e in enumerate(c.log.entries):
        m = _FATAL_PRE.match(e.message)
        if m:
            c.used.add(i)
            lines.append(e.line)
            faltan.append(f"{m.group(3)} ({m.group(2)})")
            continue
        m = _FATAL_EXT.match(e.message)
        if m:
            c.used.add(i)
            lines.append(e.line)
            try:
                archivos.append(vpaths.normalize(m.group(2)))
            except ValueError:
                archivos.append(m.group(2))
            continue
        if lines and _FATAL_FIN.search(e.full()):
            c.used.add(i)
            lines.append(e.line)
    if not lines:
        return
    quien = ", ".join(vpaths.name(a) for a in archivos) or "un archivo del mod"
    c.add(Finding(
        "datos_fatales", "error", "El juego no arrancó: un requisito nombra algo que no existe",
        f"{quien} pide {', '.join(faltan) or 'algo'}, que no existe en el mod. Al validar los datos, el juego se "
        "detiene con «Fatal Data Error» y no abre el mod. El juego lee los campos del requisito aunque su $REF diga "
        "required_none, así que un campo que quedó en una ranura vacía también cuenta.",
        "En «Árbol», calcula el árbol y mira el grupo «Hacen que el juego no arranque»: elige el archivo y usa "
        "«Quitar requisito…» (o «Cambiar requisito…» para que pida algo que sí existe). Guarda en el parche y vuelve "
        "a probar.", lines=lines, files=[a for a in archivos if a.endswith(".rgd")]))


def _r_sin_regla(c: _Ctx) -> None:
    resto = [(i, e) for i, e in enumerate(c.log.entries) if i not in c.used and _ERRORISH.search(e.full())]
    if not resto:
        return
    tipos = Counter(re.sub(r"\d+", "N", e.text)[:100] for _, e in resto)
    c.add(Finding("sin_regla", "aviso", f"{len(resto)} líneas con pinta de error que ninguna regla reconoce",
                  "Dawn Tool todavía no sabe interpretarlas. No significa que sean graves.",
                  "Revisa el texto; si se repiten entre pruebas, vale la pena investigarlas.",
                  lines=[e.line for _, e in resto],
                  details=[f"{n}×  {t}" for t, n in tipos.most_common(50)]))


RULES = [_r_datos_fatales, _r_cierre, _r_mod_rechazado, _r_mod, _r_carpetas, _r_ucs_superpuesto, _r_textos, _r_archivos, _r_d3d, _r_sonido_raiz, _r_scar, _r_ia,
         _r_tiempos, _r_sin_regla]


def diagnose(log: WarningsLog, index: Index | None = None, *, game_dir: Path | None = None,
             progress: Progress | None = None, find_refs: bool = True) -> Diagnosis:
    """Aplica todas las reglas. `index` (el mod abierto) permite revisar archivos y quién los usa."""
    t0 = time.perf_counter()
    c = _Ctx(log, index, game_dir, progress, find_refs)
    for rule in RULES:
        rule(c)
    c.findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], -f.count))
    return Diagnosis(log, c.findings, time.perf_counter() - t0)
