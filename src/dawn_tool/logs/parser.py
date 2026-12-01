"""Lector de warnings.log de Dark Crusade.

Formato comprobado (docs/REFERENCIA.md, sección 0, "warnings.log real"):

    18:46:56.06   MOD -- Initializing Mod dow3g_data_dc, 3.2.5
    18:51:52.63   Error: D3DERR_INVALIDCALL
       Desc: Invalid call                  <- continuación, sin hora
    Application closed without errors      <- cierre normal, sin hora

- Hora `HH:MM:SS.cc`, tres espacios y el mensaje.
- La categoría va antes de ` -- ` o ` - ` (`LOCALIZER`, `RENDER ANIM`, `Lobby`...).
  Hay líneas sin categoría.
- Las líneas sin hora son continuación de la anterior (errores de D3D, pilas
  de SCAR), salvo la de cierre.
- Un log puede tener varios mods: al cambiar de mod el juego se reinicia en la
  misma sesión. Se separa en bloques `Initializing Mod` / `Shutting down Mod`.
  Las líneas de LOCALIZER con la misma hora justo antes de `Initializing Mod`
  pertenecen a ese mod (el juego carga los .ucs antes de anunciarlo).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

_STAMP = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\.(\d{2}) {1,3}(.*)$")
_CAT = re.compile(r"^([A-Za-z][A-Za-z0-9_]*(?: [A-Za-z][A-Za-z0-9_]*)?) --? (.*)$")
_INIT = re.compile(r"^Initializing Mod (.+?)(?:, (.+))?$")
_SHUT = re.compile(r"^Shutting down Mod '?([^'.]+)")
_STARTED = re.compile(r"^(\w+) started at (\d{4}-\d{2}-\d{2} \d{2}:\d{2})")
CLOSED_OK = "Application closed without errors"


@dataclass
class LogEntry:
    line: int                 # número de línea en el archivo, desde 1
    stamp: str                # 'HH:MM:SS.cc', o '' si la línea no tiene hora
    time: float | None        # segundos desde el inicio del día (sigue contando tras la medianoche)
    category: str             # 'LOCALIZER', 'RENDER ANIM', '' si no tiene
    message: str              # lo que sigue a la categoría
    extra: list[str] = field(default_factory=list)  # líneas de continuación

    @property
    def text(self) -> str:
        return f"{self.category} -- {self.message}" if self.category else self.message

    def full(self) -> str:
        cab = f"{self.stamp}   {self.text}" if self.stamp else self.text
        return "\n".join([cab, *self.extra])


@dataclass
class ModBlock:
    name: str
    version: str
    start: int                # índice de la primera entrada en WarningsLog.entries
    end: int                  # índice exclusivo
    shutdown: bool            # se vio 'Shutting down Mod'


@dataclass
class WarningsLog:
    entries: list[LogEntry]
    blocks: list[ModBlock]
    closed_ok: bool
    path: Path | None = None
    game: str = ""            # 'DARKCRUSADE'
    started: datetime | None = None
    run_options: str = ""
    working_dir: str = ""

    # ------------------------------------------------------------ lectura

    @classmethod
    def read(cls, path: str | Path) -> "WarningsLog":
        p = Path(path)
        log = cls.parse(p.read_bytes().decode("latin-1"))
        log.path = p
        return log

    @classmethod
    def parse(cls, text: str) -> "WarningsLog":
        entries: list[LogEntry] = []
        closed = False
        day = 0.0
        prev_t: float | None = None
        for n, raw in enumerate(text.splitlines(), 1):
            line = raw.rstrip("\r")
            m = _STAMP.match(line)
            if m:
                h, mi, s, cc, msg = m.groups()
                t = int(h) * 3600 + int(mi) * 60 + int(s) + int(cc) / 100 + day
                if prev_t is not None and t < prev_t - 3600:  # pasó la medianoche
                    day += 86400
                    t += 86400
                prev_t = t
                msg = msg.rstrip()
                cm = _CAT.match(msg)
                cat, body = (cm.group(1), cm.group(2)) if cm else ("", msg)
                entries.append(LogEntry(n, f"{h}:{mi}:{s}.{cc}", t, cat, body))
            elif line.strip() == CLOSED_OK:
                closed = True
                entries.append(LogEntry(n, "", None, "", CLOSED_OK))
            elif not line.strip():
                continue
            elif entries and entries[-1].message != CLOSED_OK:
                entries[-1].extra.append(line)
            else:
                entries.append(LogEntry(n, "", None, "", line.strip()))
        log = cls(entries, _blocks(entries), closed)
        log._header()
        return log

    def _header(self) -> None:
        for e in self.entries[:12]:
            m = _STARTED.match(e.message)
            if m:
                self.game = m.group(1)
                try:
                    self.started = datetime.strptime(m.group(2), "%Y-%m-%d %H:%M")
                    if e.time is not None:  # agregar los segundos de la primera hora
                        self.started = self.started.replace(second=int(e.time) % 60)
                except ValueError:
                    pass
            elif e.message.startswith("RUN-OPTIONS"):
                self.run_options = e.message[len("RUN-OPTIONS"):].strip()
            elif e.message.startswith("WORKING-DIR"):
                self.working_dir = e.message[len("WORKING-DIR"):].strip()

    # ------------------------------------------------------------ consulta

    def block_of(self, i: int) -> ModBlock | None:
        for b in self.blocks:
            if b.start <= i < b.end:
                return b
        return None

    def last(self, n: int = 10) -> list[LogEntry]:
        return self.entries[-n:]

    def phase_before(self, i: int) -> LogEntry | None:
        """Última fase de carga (`GAME -- Algo...`) en o antes de la entrada i."""
        for e in reversed(self.entries[: i + 1]):
            if e.category == "GAME" and e.message.endswith("..."):
                return e
        return None


def _blocks(entries: list[LogEntry]) -> list[ModBlock]:
    blocks: list[ModBlock] = []
    cur: ModBlock | None = None
    for i, e in enumerate(entries):
        if e.category != "MOD":
            continue
        m = _INIT.match(e.message)
        if m:
            if cur is not None:
                cur.end = _start_of(entries, i)
                blocks.append(cur)
            cur = ModBlock(m.group(1).strip(), (m.group(2) or "").strip(), _start_of(entries, i), len(entries),
                           False)
            continue
        m = _SHUT.match(e.message)
        if m and cur is not None:
            cur.end = i + 1
            cur.shutdown = True
            blocks.append(cur)
            cur = None
    if cur is not None:
        blocks.append(cur)
    return blocks


def _start_of(entries: list[LogEntry], i: int) -> int:
    """Incluye las líneas de LOCALIZER con la misma hora justo antes de `Initializing Mod`."""
    stamp = entries[i].stamp
    j = i
    while j > 0 and entries[j - 1].category == "LOCALIZER" and entries[j - 1].stamp == stamp:
        j -= 1
    return j
