"""Lector perezoso de archivos SGA v2 (Dawn of War: Dark Crusade).

Al abrir solo se lee la cabecera y el índice; el contenido de cada archivo se
lee y se descomprime cuando se pide. Distribución del formato: docs/REFERENCIA.md,
sección 5. Solo lectura.
"""

from __future__ import annotations

import hashlib
import os
import struct
import threading
import zlib
from dataclasses import dataclass
from typing import BinaryIO

from dawn_tool.errors import FormatError
from dawn_tool.vfs.paths import normalize

STORE, ZLIB_BUFFER, ZLIB_STREAM = 0, 16, 32

_SIGNATURE = b"_ARCHIVE"
_HEADER_POS = 180  # inicio de la cabecera (el índice) dentro del archivo
_PREAMBLE = 264  # bytes antes de los datos de cada archivo
_HEADER_EIGEN = b"DFC9AF62-FC1B-4180-BC27-11CCE87D3EFF"
_FILE_EIGEN = b"E01519D6-2DB7-4640-AF54-0A23319C56C3"
_TOC = struct.Struct("<IHIHIHIH")
_DRIVE = struct.Struct("<64s64s5H")
_FOLDER = struct.Struct("<I4H")
_FILE = struct.Struct("<5I")


@dataclass(frozen=True)
class SgaFile:
    path: str  # ruta dentro de la unidad, con '/', mayúsculas originales
    drive: str  # alias de la unidad: 'data'
    storage: int  # 0, 16 o 32 (otros valores se conservan; fallan al leer)
    offset: int  # posición ABSOLUTA de los datos (tras el preámbulo de 264 B)
    packed_size: int
    size: int  # tamaño descomprimido


def _cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("latin-1")


class SgaArchive:
    def __init__(self, stream: BinaryIO, *, source: str = "<flujo>", owns_stream: bool = False) -> None:
        self._stream = stream
        self._source = source
        self._owns = owns_stream
        self._lock = threading.Lock()
        self._files: list[SgaFile] = []
        self._by_path: dict[str, dict[str, SgaFile]] | None = None
        self.drives: list[str] = []
        try:
            self._load()
        except BaseException:
            self.close()
            raise

    # ------------------------------------------------------------ apertura

    @classmethod
    def open(cls, path: str | os.PathLike) -> "SgaArchive":
        fh = open(path, "rb")
        try:
            return cls(fh, source=os.fspath(path), owns_stream=True)
        except BaseException:
            fh.close()
            raise

    def close(self) -> None:
        if self._owns:
            try:
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass

    def __enter__(self) -> "SgaArchive":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _err(self, msg: str, offset: int | None = None) -> FormatError:
        return FormatError(msg, source=self._source, offset=offset)

    def _read_at(self, pos: int, n: int) -> bytes:
        with self._lock:
            self._stream.seek(pos)
            return self._stream.read(n)

    def _load(self) -> None:
        pre = self._read_at(0, _HEADER_POS)
        if pre[:8] != _SIGNATURE:
            raise self._err("No es un archivo SGA (la firma '_ARCHIVE' no coincide).", 0)
        if len(pre) < _HEADER_POS:
            raise self._err(
                f"El archivo SGA está truncado: tiene {len(pre)} bytes y la cabecera necesita {_HEADER_POS}.",
                len(pre),
            )
        major, minor = struct.unpack_from("<2H", pre, 8)
        if (major, minor) != (2, 0):
            raise self._err(
                f"Versión de SGA {major}.{minor} no admitida: Dark Crusade usa la 2.0 "
                "(la 4 es de Company of Heroes y la 5 de Dawn of War II).",
                8,
            )
        self._file_md5 = pre[12:28]
        self.name = pre[28:156].decode("utf-16-le", errors="replace").split("\0", 1)[0]
        self._header_md5 = pre[156:172]
        self._header_size, self._data_pos = struct.unpack_from("<2I", pre, 172)
        self.version = (major, minor)

        hsize = self._header_size
        hdr = self._read_at(_HEADER_POS, hsize)
        if len(hdr) < hsize:
            raise self._err(
                f"El archivo SGA está truncado: la cabecera dice medir {hsize} bytes y solo hay {len(hdr)}.",
                _HEADER_POS + len(hdr),
            )
        if hsize < _TOC.size:
            raise self._err("La cabecera del SGA es demasiado pequeña para tener índice.", _HEADER_POS)
        self._hdr = hdr
        self._parse_index(hdr)

    def _parse_index(self, hdr: bytes) -> None:
        hsize = len(hdr)
        d_off, d_n, f_off, f_n, e_off, e_n, n_off, _n_n = _TOC.unpack_from(hdr, 0)

        def check(nombre: str, off: int, n: int, size: int) -> None:
            if off < _TOC.size or off + n * size > hsize:
                raise self._err(
                    f"El índice del SGA es inválido: la tabla de {nombre} ({n} elementos en la posición {off}) "
                    f"se sale de la cabecera ({hsize} bytes).",
                    _HEADER_POS + off,
                )

        check("unidades", d_off, d_n, _DRIVE.size)
        check("carpetas", f_off, f_n, _FOLDER.size)
        check("archivos", e_off, e_n, _FILE.size)
        if n_off > hsize:
            raise self._err("El índice del SGA es inválido: la tabla de nombres se sale de la cabecera.",
                            _HEADER_POS + n_off)

        def name_at(rel: int) -> str:
            pos = n_off + rel
            if pos >= hsize:
                raise self._err("Un nombre del índice del SGA apunta fuera de la cabecera.", _HEADER_POS + pos)
            end = hdr.find(b"\0", pos)
            if end < 0:
                end = hsize
            return hdr[pos:end].decode("latin-1")

        folders = list(_FOLDER.iter_unpack(hdr[f_off:f_off + f_n * _FOLDER.size]))
        raw_files = list(_FILE.iter_unpack(hdr[e_off:e_off + e_n * _FILE.size]))
        out: list[SgaFile] = []
        for i, rec in enumerate(_DRIVE.iter_unpack(hdr[d_off:d_off + d_n * _DRIVE.size])):
            alias, _nm, f1, f2, a1, a2, root = rec
            alias_s = _cstr(alias)
            self.drives.append(alias_s)
            if f1 > f2 or f2 > f_n or a1 > a2 or a2 > e_n or (f2 > f1 and not f1 <= root < f2):
                raise self._err(
                    f"El índice del SGA es inválido: los rangos de la unidad '{alias_s}' se salen de las tablas.",
                    _HEADER_POS + d_off + i * _DRIVE.size,
                )
            # recorrido desde la carpeta raíz
            seen: set[int] = set()
            stack = [root] if f2 > f1 else []
            while stack:
                fi = stack.pop()
                if fi in seen:
                    continue
                seen.add(fi)
                _nm_o, s1, s2, x1, x2 = folders[fi]
                if s1 > s2 or s2 > f_n or x1 > x2 or x2 > e_n:
                    raise self._err(
                        f"El índice del SGA es inválido: los rangos de la carpeta {fi} se salen de las tablas.",
                        _HEADER_POS + f_off + fi * _FOLDER.size,
                    )
                stack.extend(range(s1, s2))
            for fi in sorted(seen):
                nm_o, _s1, _s2, x1, x2 = folders[fi]
                folder = name_at(nm_o).replace("\\", "/")
                for k in range(x1, x2):
                    fn_o, storage, off, packed, size = raw_files[k]
                    fname = name_at(fn_o)
                    out.append(SgaFile(
                        path=f"{folder}/{fname}" if folder else fname,
                        drive=alias_s,
                        storage=storage,
                        offset=self._data_pos + off,
                        packed_size=packed,
                        size=size,
                    ))
        self._files = out

    # ------------------------------------------------------------- consulta

    def files(self) -> list[SgaFile]:
        return list(self._files)

    def _index(self) -> dict[str, dict[str, SgaFile]]:
        if self._by_path is None:
            idx: dict[str, dict[str, SgaFile]] = {}
            for f in self._files:
                idx.setdefault(f.drive, {}).setdefault(normalize(f.path), f)
            self._by_path = idx
        return self._by_path

    def find(self, path: str, drive: str | None = None) -> SgaFile | None:
        key = normalize(path)
        idx = self._index()
        if drive is not None:
            return idx.get(drive, {}).get(key)
        for d in self.drives:
            f = idx.get(d, {}).get(key)
            if f is not None:
                return f
        return None

    def read(self, f: SgaFile | str, *, verify: bool = False) -> bytes:
        if isinstance(f, str):
            found = self.find(f)
            if found is None:
                raise KeyError(f"El archivo '{f}' no existe en el SGA '{self._source}'.")
            f = found
        raw = self._read_at(f.offset, f.packed_size)
        if len(raw) < f.packed_size:
            raise self._err(f"Datos truncados de '{f.path}': faltan bytes al final del archivo.", f.offset)
        if f.storage == STORE:
            data = raw
        elif f.storage in (ZLIB_BUFFER, ZLIB_STREAM):
            try:
                data = zlib.decompress(raw)
            except zlib.error as e:
                if f.packed_size == f.size:
                    data = raw
                else:
                    raise self._err(f"No se pudo descomprimir '{f.path}' (zlib: {e}).", f.offset) from e
        else:
            raise self._err(
                f"Tipo de almacenamiento {f.storage} desconocido en '{f.path}': solo se conocen 0, 16 y 32.",
                f.offset,
            )
        if len(data) != f.size:
            raise self._err(
                f"'{f.path}' mide {len(data)} bytes y el índice dice {f.size}.", f.offset)
        if verify:
            _n, _t, crc = self.preamble(f)
            if zlib.crc32(data) != crc:
                raise self._err(f"El CRC32 de '{f.path}' no coincide con el guardado en el archivo.", f.offset)
        return data

    def preamble(self, f: SgaFile) -> tuple[str, int, int]:
        pos = f.offset - _PREAMBLE
        raw = self._read_at(pos, _PREAMBLE) if pos >= 0 else b""
        if len(raw) < _PREAMBLE:
            raise self._err(f"No se pudo leer el preámbulo de '{f.path}'.", max(pos, 0))
        mtime, crc = struct.unpack_from("<2I", raw, 256)
        return _cstr(raw[:256]), mtime, crc

    # ---------------------------------------------------------- verificación

    def verify_header(self) -> bool:
        return hashlib.md5(_HEADER_EIGEN + self._hdr).digest() == self._header_md5

    def verify_file(self) -> bool:
        h = hashlib.md5(_FILE_EIGEN)
        pos = _HEADER_POS
        while True:
            block = self._read_at(pos, 1 << 20)
            if not block:
                break
            h.update(block)
            pos += len(block)
        return h.digest() == self._file_md5
