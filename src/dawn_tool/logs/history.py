"""Historial de errores ligado a cambios (herramienta 14).

Compara un log con la ejecución anterior del mismo mod (la copia guardada más
reciente que empezó antes) y con las transacciones aplicadas entre las dos:

- **problemas nuevos:** hallazgos del log actual con al menos una línea cuyo
  mensaje no estaba en el log anterior;
- **sospechosos:** de los cambios hechos entre las dos ejecuciones, los que
  tocaron un archivo que el hallazgo nombra; si ninguno lo toca, se muestran
  todos los cambios del intervalo como posibles causas;
- **resueltos:** mensajes de error del log anterior que ya no aparecen.

Los mensajes se comparan sin la hora y con los espacios juntados, así que
`Failed to load blueprint X` es el mismo problema en las dos ejecuciones.
Las transacciones guardan su fecha; los logs, la hora de inicio que escribe el
juego (`DARKCRUSADE started at ...`, con precisión de segundos solo en la
primera línea). Una transacción deshecha no guarda cuándo se deshizo: se
muestra con su estado para que se juzgue a mano.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from dawn_tool.logs import store
from dawn_tool.logs.parser import CLOSED_OK, LogEntry, WarningsLog
from dawn_tool.logs.rules import _ERRORISH, Diagnosis, Finding
from dawn_tool.safety.transaction import ESTADO_APLICADA, Transaction, list_transactions
from dawn_tool.vfs import paths as vpaths

_SPACES = re.compile(r"\s+")
_HEX = re.compile(r"0x[0-9a-fA-F]{6,}")
_STAMP_NAME = re.compile(r"warnings_(\d{4}-\d{2}-\d{2}_\d{6})")
_PATH = re.compile(r"[A-Za-z0-9_:\\/.\-]+\.(?:rgd|lua|whm|whe|rsh|rtx|wtp|scar|ai|events|ucs|teamcolour|sgb|nis|tga|dds)\b",
                   re.IGNORECASE)
MAX_PREVIOUS = 15   # copias que se leen como mucho para encontrar la anterior del mismo mod


def signature(e: LogEntry) -> str:
    """Mensaje comparable entre ejecuciones (sin hora, sin direcciones de memoria)."""
    body = _HEX.sub("0x?", _SPACES.sub(" ", e.message.strip()))
    return f"{e.category}|{body}"


def _errorish(e: LogEntry) -> bool:
    return e.message != CLOSED_OK and bool(_ERRORISH.search(e.message))


def log_mods(log: WarningsLog) -> set[str]:
    return {b.name.lower() for b in log.blocks}


def _when(log: WarningsLog) -> datetime | None:
    if log.started is not None:
        return log.started
    if log.path is not None:
        m = _STAMP_NAME.search(log.path.name)
        if m:
            return datetime.strptime(m.group(1), "%Y-%m-%d_%H%M%S")
        try:
            return datetime.fromtimestamp(log.path.stat().st_mtime)
        except OSError:
            return None
    return None


def tx_time(tx: Transaction) -> datetime | None:
    """Fecha de la transacción en hora local sin zona (como la del log)."""
    try:
        d = datetime.fromisoformat(tx.created)
    except ValueError:
        return None
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def tx_game_paths(tx: Transaction) -> list[str]:
    """Rutas normalizadas de lo que tocó la transacción, relativas a su raíz."""
    out = []
    for f in tx.files:
        try:
            out.append(vpaths.normalize(f.rel))
        except ValueError:
            continue
    return out


def touches(tx_paths: list[str], game_path: str) -> bool:
    """¿Alguna ruta de la transacción es `game_path`? La raíz puede ser el mod
    de parches (`data/attrib/...`) o la carpeta de datos (`attrib/...`)."""
    g = game_path.lower()
    return any(p == g or p.endswith("/" + g) for p in tx_paths)


def finding_paths(f: Finding, entries: list[LogEntry]) -> list[str]:
    """Rutas del juego que nombra un hallazgo: las suyas y las que aparecen en sus líneas del log."""
    out = list(dict.fromkeys(f.files))
    for e in entries:
        for m in _PATH.finditer(e.message):
            raw = m.group(0)
            try:
                g = vpaths.normalize(raw)
            except ValueError:
                continue
            if g and g not in out:
                out.append(g)
    return out


def previous_log(current: WarningsLog, archived: list[Path] | None = None) -> WarningsLog | None:
    """La copia guardada más reciente que empezó antes que `current` y cargó alguno de sus mods."""
    when = _when(current)
    if when is None:
        return None
    mods = log_mods(current)
    cur_path = current.path.resolve() if current.path else None
    leidos = 0
    for p in archived if archived is not None else store.archived():
        if cur_path is not None and p.resolve() == cur_path:
            continue
        m = _STAMP_NAME.search(p.name)
        if m and datetime.strptime(m.group(1), "%Y-%m-%d_%H%M%S") >= when:
            continue   # el nombre ya dice que es posterior: no hace falta leerlo
        if leidos >= MAX_PREVIOUS:
            break
        leidos += 1
        try:
            log = WarningsLog.read(p)
        except OSError:
            continue
        w = _when(log)
        if w is None or w >= when:
            continue
        if not mods or log_mods(log) & mods:
            return log
    return None


@dataclass
class Suspect:
    tx: Transaction
    files: list[str]          # archivos del hallazgo que tocó (vacío: solo coincide en el tiempo)

    @property
    def applied(self) -> bool:
        return self.tx.status == ESTADO_APLICADA


@dataclass
class NewProblem:
    finding: Finding
    new_lines: list[int]
    suspects: list[Suspect] = field(default_factory=list)

    @property
    def by_file(self) -> bool:
        return any(s.files for s in self.suspects)


@dataclass
class History:
    current: WarningsLog
    previous: WarningsLog | None
    changes: list[Transaction]                    # entre las dos ejecuciones, la más antigua primero
    new: list[NewProblem]
    resolved: list[str]                           # mensajes de error del log anterior que ya no salen
    newly_crashed: bool                           # antes cerró bien y ahora no

    @property
    def baseline(self) -> bool:
        return self.previous is not None

    def summary(self) -> str:
        if self.previous is None:
            return ("No hay una ejecución anterior de este mod guardada: no se puede saber qué es nuevo. "
                    "Las próximas pruebas se compararán con esta.")
        pw = _when(self.previous)
        cuando = f"{pw:%d-%m-%Y %H:%M}" if pw else Path(str(self.previous.path)).name
        partes = [f"Comparado con la ejecución del {cuando}: {len(self.new)} problemas nuevos, "
                  f"{len(self.resolved)} mensajes de error que ya no salen y {len(self.changes)} cambios "
                  f"aplicados entre las dos."]
        if self.newly_crashed:
            partes.append("Antes el juego se cerraba normalmente y ahora no.")
        culpables = {s.tx.id for p in self.new for s in p.suspects if s.files}
        if culpables:
            partes.append(f"{len(culpables)} de esos cambios tocaron archivos que nombran los problemas nuevos.")
        return " ".join(partes)


def changes_between(start: datetime | None, end: datetime | None, transactions: list[Transaction], *,
                    game_dir: Path | None = None, folders: set[str] | None = None) -> list[Transaction]:
    """Transacciones con fecha en (start, end], de las carpetas `folders` (nombres en minúsculas, relativos
    a `game_dir`) si se indican. Sin `start` no hay intervalo y no se devuelve nada."""
    if start is None or end is None:
        return []
    out = []
    for tx in transactions:
        t = tx_time(tx)
        if t is None or not (start < t <= end):
            continue
        if folders is not None and game_dir is not None:
            try:
                top = tx.root.resolve().relative_to(game_dir.resolve()).parts
            except ValueError:
                continue
            if not top or top[0].lower() not in folders:
                continue
        out.append(tx)
    out.sort(key=lambda t: (t.created_ns, t.id))
    return out


def build(diag: Diagnosis, *, previous: WarningsLog | None = None, find_previous: bool = True,
          archived: list[Path] | None = None, transactions: list[Transaction] | None = None,
          game_dir: Path | None = None, folders: set[str] | None = None) -> History:
    """Arma el historial del log de `diag` (ya diagnosticado)."""
    cur = diag.log
    if previous is None and find_previous:
        previous = previous_log(cur, archived)
    if previous is None:
        return History(cur, None, [], [], [], False)

    before = {signature(e) for e in previous.entries}
    txs = transactions if transactions is not None else list_transactions()
    changes = changes_between(_when(previous), _when(cur), txs, game_dir=game_dir, folders=folders)
    paths = {tx.id: tx_game_paths(tx) for tx in changes}

    by_line = {e.line: e for e in cur.entries}
    nuevos: list[NewProblem] = []
    for f in diag.findings:
        if f.severity in ("ruido", "info") and f.rule != "cierre":
            continue
        if f.rule == "cierre":
            if cur.closed_ok or not previous.closed_ok:
                continue   # el cierre solo es "nuevo" si antes cerraba bien
            lines = list(f.lines)
        else:
            lines = [n for n in f.lines if n in by_line and signature(by_line[n]) not in before]
        if not lines:
            continue
        nombres = finding_paths(f, [by_line[n] for n in f.lines if n in by_line])
        sus = []
        for tx in changes:
            hit = [g for g in nombres if touches(paths[tx.id], g)]
            if hit:
                sus.append(Suspect(tx, hit))
        if not sus:
            sus = [Suspect(tx, []) for tx in changes]
        nuevos.append(NewProblem(f, lines, sus))
    nuevos.sort(key=lambda p: (not p.by_file, p.finding.severity != "error", -len(p.new_lines)))

    now = {signature(e) for e in cur.entries}
    resueltos = sorted({signature(e) for e in previous.entries
                        if _errorish(e) and signature(e) not in now})
    return History(cur, previous, changes, nuevos, resueltos,
                   newly_crashed=previous.closed_ok and not cur.closed_ok)


def folders_for(resolved) -> set[str]:
    """Carpetas del juego que pertenecen al mod abierto (sus módulos, sin los del juego)."""
    from dawn_tool.logs.rules import GAME_FOLDERS
    out = set()
    for m in resolved.modules:
        f = (m.mod_folder or m.name or "").strip().lower()
        if f and f not in GAME_FOLDERS:
            out.add(f)
    return out
