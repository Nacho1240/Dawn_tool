"""Lector y escritor de Relic Chunky (versión 1.1, la de Dark Crusade).

Contenedor de .rgd, .rsh, .whm, .wtp, .rtx y otros. Distribución comprobada
con archivos reales (docs/REFERENCIA.md, secciones 0 y 5):

    "Relic Chunky\\r\\n\\x1a\\0"  uint32 1  uint32 1
    chunk*: tipo[4] ("FOLD"/"DATA")  id[4]  uint32 versión  uint32 tamaño
            uint32 largo_nombre  nombre[largo_nombre]  contenido[tamaño]

En un FOLD el contenido son otros chunks que ocupan exactamente su tamaño.
Un FOLD puede tener varios hijos con el mismo id y nombre, así que el árbol es
una lista ordenada. El nombre se guarda crudo (bytes) para que la ida y vuelta
sea exacta; `name` es la versión legible.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from typing import Iterator, Union

from dawn_tool.errors import FormatError

MAGIC = b"Relic Chunky\r\n\x1a\x00"
SUPPORTED_VERSION = (1, 1)
_HEAD = struct.Struct("<4s4s3I")  # tipo, id, versión, tamaño, largo del nombre
_FILE_HEAD = len(MAGIC) + 8


def _name_bytes(name: str) -> bytes:
    return (name.encode("ascii") + b"\0") if name else b""


@dataclass(eq=False)
class DataChunk:
    id: str
    data: bytes = b""
    version: int = 1
    name_raw: bytes = b""

    @property
    def name(self) -> str:
        return self.name_raw.split(b"\0", 1)[0].decode("cp1252")

    @name.setter
    def name(self, value: str) -> None:
        self.name_raw = _name_bytes(value)

    @classmethod
    def make(cls, id: str, data: bytes = b"", version: int = 1, name: str = "") -> "DataChunk":
        return cls(id, data, version, _name_bytes(name))

    def __repr__(self) -> str:
        return f"DataChunk({self.id!r}, v{self.version}, {self.name!r}, {len(self.data)} B)"


@dataclass(eq=False)
class FolderChunk:
    id: str
    children: list["Chunk"] = field(default_factory=list)
    version: int = 1
    name_raw: bytes = b""

    name = DataChunk.name  # misma propiedad

    @classmethod
    def make(cls, id: str, children: list["Chunk"] | None = None, version: int = 1,
             name: str = "") -> "FolderChunk":
        return cls(id, list(children or []), version, _name_bytes(name))

    def find(self, id: str, name: str | None = None) -> "Chunk | None":
        return _find(self.children, id, name)

    def find_all(self, id: str, name: str | None = None) -> list["Chunk"]:
        return _find_all(self.children, id, name)

    def walk(self) -> Iterator[tuple[str, "Chunk"]]:
        return _walk(self.children, self.id)

    def __repr__(self) -> str:
        return f"FolderChunk({self.id!r}, v{self.version}, {self.name!r}, {len(self.children)} hijos)"


Chunk = Union[DataChunk, FolderChunk]


def _match(c: Chunk, id: str, name: str | None) -> bool:
    return c.id == id and (name is None or c.name.lower() == name.lower())


def _find(chunks: list[Chunk], id: str, name: str | None) -> Chunk | None:
    return next((c for c in chunks if _match(c, id, name)), None)


def _find_all(chunks: list[Chunk], id: str, name: str | None) -> list[Chunk]:
    return [c for c in chunks if _match(c, id, name)]


def _walk(chunks: list[Chunk], prefix: str) -> Iterator[tuple[str, Chunk]]:
    """Recorre en profundidad; da ('FOLD/HIJO/...', chunk)."""
    for c in chunks:
        path = f"{prefix}/{c.id}" if prefix else c.id
        yield path, c
        if isinstance(c, FolderChunk):
            yield from _walk(c.children, path)


@dataclass(eq=False)
class ChunkyFile:
    chunks: list[Chunk] = field(default_factory=list)
    version: tuple[int, int] = SUPPORTED_VERSION
    trailer: bytes = b""
    """Bytes sueltos al final del archivo, menos que un encabezado de chunk.
    Pasa en archivos reales (`tau_wg_build_02.rsh` del mod 3rd Generation
    termina con un byte de más) y el juego los tolera. Se conservan al escribir."""
    issues: list[str] = field(default_factory=list)

    # ------------------------------------------------------------- lectura

    @classmethod
    def parse(cls, data: bytes, source: str | None = None) -> "ChunkyFile":
        if not data.startswith(MAGIC):
            raise FormatError("No es un archivo Relic Chunky (falta la firma 'Relic Chunky')",
                              source=source, offset=0)
        if len(data) < _FILE_HEAD:
            raise FormatError("Archivo chunky truncado: falta la versión", source=source, offset=len(MAGIC))
        version = struct.unpack_from("<2I", data, len(MAGIC))
        if version != SUPPORTED_VERSION:
            raise FormatError(
                f"Versión de chunky {version[0]}.{version[1]} no soportada. Dark Crusade usa 1.1; "
                "la 3.x es de Company of Heroes",
                source=source, offset=len(MAGIC))
        mv = memoryview(data)
        chunks, stop = _parse_list(mv, _FILE_HEAD, len(data), source, top=True)
        trailer = bytes(mv[stop:])
        issues = []
        if trailer:
            issues.append(f"El archivo termina con {len(trailer)} bytes sueltos después del último chunk "
                          f"(byte {stop}). El juego suele ignorarlos; se conservan tal cual.")
        return cls(chunks, version, trailer, issues)

    @classmethod
    def read(cls, path: str | os.PathLike) -> "ChunkyFile":
        with open(path, "rb") as fh:
            return cls.parse(fh.read(), source=str(path))

    # ----------------------------------------------------------- escritura

    def to_bytes(self) -> bytes:
        out = bytearray(MAGIC)
        out += struct.pack("<2I", *self.version)
        for c in self.chunks:
            _write(c, out)
        out += self.trailer
        return bytes(out)

    def write(self, path: str | os.PathLike) -> None:
        """Escribe de forma atómica. Para escribir en el mod, usar safety.transaction."""
        path = os.fspath(path)
        tmp = f"{path}.dawntmp"
        with open(tmp, "wb") as fh:
            fh.write(self.to_bytes())
        os.replace(tmp, path)

    # ------------------------------------------------------------ consultas

    def find(self, id: str, name: str | None = None) -> Chunk | None:
        return _find(self.chunks, id, name)

    def find_all(self, id: str, name: str | None = None) -> list[Chunk]:
        return _find_all(self.chunks, id, name)

    def walk(self) -> Iterator[tuple[str, Chunk]]:
        return _walk(self.chunks, "")

    def get(self, path: str) -> Chunk | None:
        """Primer chunk que sigue una ruta de ids: 'RSGM/MSGR/MSLC'."""
        level: list[Chunk] = self.chunks
        found: Chunk | None = None
        for part in path.split("/"):
            found = _find(level, part, None)
            if found is None:
                return None
            level = found.children if isinstance(found, FolderChunk) else []
        return found


@dataclass(frozen=True)
class ChunkHeader:
    path: tuple[str, ...]   # ids desde la raíz: ('RSGM', 'SSHR')
    type: str               # 'FOLD' o 'DATA'
    version: int
    name: str
    offset: int             # inicio de los datos del chunk
    size: int


def iter_headers(data: bytes, source: str | None = None) -> Iterator[ChunkHeader]:
    """Recorre solo los encabezados de un chunky, sin copiar datos. Para revisar miles
    de archivos rápido (por ejemplo, qué texturas pide cada modelo)."""
    if not data.startswith(MAGIC) or len(data) < _FILE_HEAD:
        raise FormatError("No es un archivo Relic Chunky", source=source, offset=0)
    stack: list[tuple[int, int, tuple[str, ...]]] = [(_FILE_HEAD, len(data), ())]
    while stack:
        pos, end, prefix = stack.pop()
        while pos + _HEAD.size <= end:
            typ, cid, ver, size, nlen = _HEAD.unpack_from(data, pos)
            body = pos + _HEAD.size + nlen
            if body + size > end or typ not in (b"FOLD", b"DATA"):
                raise FormatError("Encabezado de chunk no válido", source=source, offset=pos)
            ident = cid.decode("latin-1")
            name = data[pos + _HEAD.size:body].split(b"\0", 1)[0].decode("cp1252")
            yield ChunkHeader(prefix + (ident,), typ.decode(), ver, name, body, size)
            if typ == b"FOLD":
                stack.append((body + size, end, prefix))
                stack.append((body, body + size, prefix + (ident,)))
                break
            pos = body + size


def _parse_list(mv: memoryview, start: int, end: int, source: str | None,
                top: bool = False) -> tuple[list[Chunk], int]:
    """Lee chunks entre start y end. Devuelve (chunks, posición donde paró).

    En el nivel superior se toleran menos de 20 bytes sobrantes al final (ver
    ChunkyFile.trailer). Dentro de un FOLD, los hijos tienen que ocupar
    exactamente su tamaño.
    """
    out: list[Chunk] = []
    pos = start
    while pos < end:
        if end - pos < _HEAD.size:
            if top:
                break
            raise FormatError(f"Quedan {end - pos} bytes sueltos, menos que un encabezado de chunk",
                              source=source, offset=pos)
        typ, cid, ver, size, nlen = _HEAD.unpack_from(mv, pos)
        body = pos + _HEAD.size + nlen
        if body + size > end:
            raise FormatError(
                f"El chunk {typ.decode('latin-1')} {cid.decode('latin-1')} dice medir {size} bytes "
                f"pero se sale de su contenedor", source=source, offset=pos)
        try:
            ident = cid.decode("ascii")
        except UnicodeDecodeError:
            raise FormatError(f"Id de chunk no válido: {cid!r}", source=source, offset=pos + 4) from None
        name_raw = bytes(mv[pos + _HEAD.size:body])
        if typ == b"DATA":
            out.append(DataChunk(ident, bytes(mv[body:body + size]), ver, name_raw))
        elif typ == b"FOLD":
            out.append(FolderChunk(ident, _parse_list(mv, body, body + size, source)[0], ver, name_raw))
        else:
            raise FormatError(f"Tipo de chunk desconocido {typ!r} (se esperaba FOLD o DATA)",
                              source=source, offset=pos)
        pos = body + size
    return out, pos


def _write(c: Chunk, out: bytearray) -> None:
    ident = c.id.encode("ascii")
    if len(ident) != 4:
        raise ValueError(f"El id de un chunk tiene que tener 4 caracteres: {c.id!r}")
    if isinstance(c, DataChunk):
        out += _HEAD.pack(b"DATA", ident, c.version, len(c.data), len(c.name_raw))
        out += c.name_raw
        out += c.data
    else:
        head_at = len(out)
        out += _HEAD.pack(b"FOLD", ident, c.version, 0, len(c.name_raw))
        out += c.name_raw
        body_at = len(out)
        for child in c.children:
            _write(child, out)
        struct.pack_into("<I", out, head_at + 12, len(out) - body_at)
