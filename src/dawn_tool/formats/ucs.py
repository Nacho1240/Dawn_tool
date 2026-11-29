"""Lector y escritor de archivos de texto `.ucs` (UTF-16 LE, líneas `ID<TAB>texto`).

Leer y volver a escribir sin cambios da un archivo idéntico byte por byte:
no se recorta nada y se conservan los saltos de línea originales.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from dawn_tool.errors import FormatError

_BOM = b"\xff\xfe"
_LINEA = re.compile(r"([^\r\n]*)(\r\n|\r|\n|$)")
_ID = re.compile(r"[0-9]+")


@dataclass
class UcsLine:
    id: int | None  # None = línea en blanco
    text: str  # lo que sigue al separador ('' si no hay)
    newline: str  # "\r\n", "\n", "\r" o "" (última línea sin salto)
    sep: str = "\t"  # separador original: "\t", " " o "" (línea con solo el ID)
    id_raw: str | None = None  # dígitos originales si difieren de str(id)


@dataclass
class UcsFile:
    lines: list[UcsLine] = field(default_factory=list)
    bom: bool = True

    # ------------------------------------------------------------- lectura
    @classmethod
    def parse(cls, data: bytes, source: str | None = None) -> "UcsFile":
        data = bytes(data)
        bom = False
        if data[:2] == b"\xfe\xff":
            raise FormatError(
                "El archivo está en UTF-16 big endian; el juego usa UTF-16 LE. "
                "Guárdalo como UTF-16 LE.",
                source=source,
                offset=0,
            )
        if data[:2] == _BOM:
            bom = True
            cuerpo = data[2:]
            base = 2
        else:
            cuerpo = data
            base = 0
            if cuerpo and b"\x00" not in cuerpo[:200]:
                raise FormatError(
                    "El archivo parece guardado en UTF-8/ANSI; hay que guardarlo "
                    "en UTF-16 LE.",
                    source=source,
                    offset=0,
                )
        if len(cuerpo) % 2:
            raise FormatError(
                "El largo del archivo es impar: no es UTF-16 válido (¿está truncado?).",
                source=source,
                offset=len(data) - 1,
            )
        try:
            texto = cuerpo.decode("utf-16-le")
        except UnicodeDecodeError as e:
            raise FormatError(
                f"No se pudo decodificar como UTF-16 LE: {e.reason}.",
                source=source,
                offset=base + e.start,
            ) from None

        lines: list[UcsLine] = []
        pos = 0
        n = len(texto)
        num = 0
        while pos < n:
            m = _LINEA.match(texto, pos)
            contenido, nl = m.group(1), m.group(2)
            pos = m.end()
            num += 1
            if contenido == "":
                lines.append(UcsLine(id=None, text="", newline=nl, sep=""))
                continue
            d = _ID.match(contenido)
            if not d:
                raise FormatError(
                    f"La línea debe empezar con el ID numérico; empieza con "
                    f"{contenido[:40]!r}. No hay líneas de continuación.",
                    source=source,
                    line=num,
                )
            dig = d.group(0)
            resto = contenido[d.end():]
            if resto == "":
                sep, txt = "", ""
            elif resto[0] in ("\t", " "):
                sep, txt = resto[0], resto[1:]
            else:
                raise FormatError(
                    f"Después del ID debe haber un tabulador o un espacio, no "
                    f"{resto[0]!r} (línea {contenido[:40]!r}).",
                    source=source,
                    line=num,
                )
            idv = int(dig)
            lines.append(
                UcsLine(
                    id=idv,
                    text=txt,
                    newline=nl,
                    sep=sep,
                    id_raw=None if str(idv) == dig else dig,
                )
            )
        return cls(lines=lines, bom=bom)

    @classmethod
    def read(cls, path: str | os.PathLike) -> "UcsFile":
        with open(path, "rb") as f:
            data = f.read()
        return cls.parse(data, source=os.fspath(path))

    @classmethod
    def new(cls, entries: Iterable[tuple[int, str]] = ()) -> "UcsFile":
        f = cls(lines=[], bom=True)
        for i, t in entries:
            _validar_texto(t)
            f.lines.append(UcsLine(id=i, text=t, newline="\r\n"))
        return f

    # ----------------------------------------------------------- escritura
    def to_bytes(self) -> bytes:
        partes = []
        for l in self.lines:
            if l.id is None:
                partes.append(l.newline)
            else:
                partes.append((l.id_raw or str(l.id)) + l.sep + l.text + l.newline)
        datos = "".join(partes).encode("utf-16-le")
        return (_BOM + datos) if self.bom else datos

    def write(self, path: str | os.PathLike) -> None:
        """Escritura atómica: archivo temporal en la misma carpeta y os.replace."""
        destino = os.fspath(path)
        carpeta = os.path.dirname(os.path.abspath(destino))
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".ucs-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(self.to_bytes())
            os.replace(tmp, destino)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------ consulta
    def __len__(self) -> int:
        return sum(1 for l in self.lines if l.id is not None)

    def __contains__(self, id: object) -> bool:
        return any(l.id == id for l in self.lines if l.id is not None)

    def get(self, id: int, default: str | None = None) -> str | None:
        for l in self.lines:
            if l.id == id:
                return l.text
        return default

    def to_dict(self) -> dict[int, str]:
        d: dict[int, str] = {}
        for l in self.lines:
            if l.id is not None and l.id not in d:
                d[l.id] = l.text
        return d

    def ids(self) -> set[int]:
        return {l.id for l in self.lines if l.id is not None}

    def duplicates(self) -> dict[int, list[int]]:
        pos: dict[int, list[int]] = {}
        for n, l in enumerate(self.lines, 1):
            if l.id is not None:
                pos.setdefault(l.id, []).append(n)
        return {i: v for i, v in pos.items() if len(v) > 1}

    # ------------------------------------------------------------- edición
    def set_text(self, id: int, text: str) -> None:
        _validar_texto(text)
        for l in self.lines:
            if l.id == id:
                l.text = text
                return
        saltos = Counter(l.newline for l in self.lines if l.newline)
        nl = saltos.most_common(1)[0][0] if saltos else "\r\n"
        if self.lines and self.lines[-1].newline == "":
            self.lines[-1].newline = nl
        self.lines.append(UcsLine(id=id, text=text, newline=nl))

    def remove(self, id: int) -> int:
        antes = len(self.lines)
        self.lines = [l for l in self.lines if l.id != id]
        return antes - len(self.lines)


def _validar_texto(text: str) -> None:
    if "\r" in text or "\n" in text:
        raise ValueError("El texto no puede contener saltos de línea (\\r o \\n).")
