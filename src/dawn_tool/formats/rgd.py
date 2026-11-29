"""Lector y escritor de RGD (attrib compilado) de Dark Crusade.

Un RGD es un Relic Chunky con un chunk DATA AEGD (versión 1, sin nombre). Sus
datos son: uint32 CRC32 del cuerpo, uint32 largo del cuerpo y el cuerpo, que es
una tabla. Tabla: uint32 cantidad, `cantidad` descriptores (uint32 hash,
uint32 tipo, uint32 posición relativa al inicio de los datos de la tabla) y
luego los datos. Comprobado con los 5316 RGD del mod 3rd Generation
(docs/REFERENCIA.md, sección 0):

- Tipos vistos: 0 float32, 2 booleano (1 byte), 3 texto ASCII con \\0,
  4 texto UTF-16 LE con \\0\\0, 100 tabla. Otros tipos se conservan como
  bytes crudos (RawValue) y no se pueden editar.
- Las claves van ordenadas por hash y los datos en ese mismo orden.
- La alineación no es regular: casi siempre floats y tablas quedan a 4 bytes
  del inicio de los datos de su tabla, pero hay excepciones y huecos raros.

Para que leer y volver a escribir dé el mismo archivo, cada tabla recuerda los
bytes originales de cada valor (hasta el siguiente valor, con relleno). Una
tabla sin cambios se escribe copiando esos bytes; una tabla modificada se arma
de nuevo con la regla más común.
"""

from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass
from enum import IntEnum
from typing import Iterator, Union

from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, DataChunk
from dawn_tool.formats.rgd_hash import name_hash


class RgdType(IntEnum):
    FLOAT = 0
    INT = 1          # [verificar] no visto en Dark Crusade
    BOOL = 2
    STRING = 3
    WSTRING = 4
    TABLE = 100
    TABLE_INT = 101  # [verificar] tabla con claves numéricas, no vista


class WStr(str):
    """Texto UTF-16 (tipo 4), por ejemplo una referencia a .ucs como '$98021'."""

    __slots__ = ()


@dataclass(frozen=True)
class RawValue:
    """Valor de un tipo desconocido: se conserva tal cual."""

    type: int
    data: bytes


Value = Union[float, int, bool, str, WStr, "RgdTable", RawValue]
Key = Union[int, str]

_U32 = struct.Struct("<I")
_DESC = struct.Struct("<3I")
_F32 = struct.Struct("<f")
_I32 = struct.Struct("<i")


def key_hash(key: Key) -> int:
    """Hash de una clave: un int se usa tal cual; un nombre se pasa por lookup2."""
    if isinstance(key, int) and not isinstance(key, bool):
        return key & 0xFFFFFFFF
    if isinstance(key, str):
        return name_hash(key)
    raise TypeError(f"Clave de RGD no válida: {key!r}")


def _encode_scalar(t: int, v: Value) -> bytes:
    if t == RgdType.FLOAT:
        return _F32.pack(float(v))  # type: ignore[arg-type]
    if t == RgdType.INT:
        return _I32.pack(int(v))  # type: ignore[arg-type]
    if t == RgdType.BOOL:
        return b"\x01" if v else b"\x00"
    if t == RgdType.STRING:
        return str(v).encode("ascii") + b"\0"
    if t == RgdType.WSTRING:
        return str(v).encode("utf-16-le") + b"\0\0"
    raise ValueError(t)


class RgdTable:
    """Tabla de un RGD. Mapea hash → (tipo, valor), ordenada por hash al escribir."""

    def __init__(self) -> None:
        self._entries: dict[int, tuple[int, Value]] = {}
        # Estado original para detectar cambios y escribir los bytes intactos.
        self._raw: dict[int, bytes] = {}
        self._lead = b""  # bytes antes del primer valor (si el primero no está en la posición 0)
        self._orig: dict[int, tuple[int, object]] | None = None

    # ------------------------------------------------------------- consulta

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: Key) -> bool:
        return key_hash(key) in self._entries

    def __getitem__(self, key: Key) -> Value:
        try:
            return self._entries[key_hash(key)][1]
        except KeyError:
            raise KeyError(f"La tabla no tiene la clave {key!r} ({key_hash(key):#010x})") from None

    def get(self, key: Key, default: Value | None = None) -> Value | None:
        e = self._entries.get(key_hash(key))
        return default if e is None else e[1]

    def type_of(self, key: Key) -> int:
        return self._entries[key_hash(key)][0]

    def hashes(self) -> list[int]:
        return sorted(self._entries)

    def items(self) -> Iterator[tuple[int, int, Value]]:
        """(hash, tipo, valor) ordenado por hash."""
        for h in sorted(self._entries):
            t, v = self._entries[h]
            yield h, t, v

    @property
    def ref(self) -> str | None:
        """Valor de `$REF`: el archivo de plantilla de esta tabla (p. ej. 'tables\\\\cost_table.lua')."""
        v = self.get("$REF")
        return v if isinstance(v, str) else None

    def walk(self, prefix: tuple[int, ...] = ()) -> Iterator[tuple[tuple[int, ...], int, Value]]:
        """Recorre en profundidad: (ruta de hashes, tipo, valor)."""
        for h, t, v in self.items():
            path = prefix + (h,)
            yield path, t, v
            if isinstance(v, RgdTable):
                yield from v.walk(path)

    # ------------------------------------------------------------- edición

    def __setitem__(self, key: Key, value: Value) -> None:
        h = key_hash(key)
        old = self._entries.get(h)
        self._entries[h] = (self._infer_type(value, old[0] if old else None), value)

    def set_typed(self, key: Key, type_: int, value: Value) -> None:
        self._entries[key_hash(key)] = (int(type_), value)

    def __delitem__(self, key: Key) -> None:
        del self._entries[key_hash(key)]

    @staticmethod
    def _infer_type(value: Value, old: int | None) -> int:
        if isinstance(value, RawValue):
            return value.type
        if isinstance(value, RgdTable):
            return old if old in (RgdType.TABLE, RgdType.TABLE_INT) else RgdType.TABLE
        if isinstance(value, bool):
            return RgdType.BOOL
        if isinstance(value, (int, float)):
            return old if old in (RgdType.FLOAT, RgdType.INT) else RgdType.FLOAT
        if isinstance(value, WStr):
            return RgdType.WSTRING
        if isinstance(value, str):
            return old if old in (RgdType.STRING, RgdType.WSTRING) else RgdType.STRING
        raise TypeError(f"Valor no admitido en un RGD: {value!r}")

    # --------------------------------------------------- cambios y escritura

    def _snapshot_of(self, t: int, v: Value) -> object:
        if isinstance(v, RgdTable):
            return v  # se compara por identidad y luego se mira si cambió por dentro
        if isinstance(v, RawValue):
            return v
        try:
            return _encode_scalar(t, v)
        except (ValueError, TypeError, UnicodeEncodeError, struct.error):
            return ("no codificable", t, repr(v))

    def is_modified(self) -> bool:
        if self._orig is None or self._orig.keys() != self._entries.keys():
            return True
        for h, (t, v) in self._entries.items():
            ot, osnap = self._orig[h]
            if ot != t:
                return True
            snap = self._snapshot_of(t, v)
            if isinstance(v, RgdTable):
                if snap is not osnap or v.is_modified():
                    return True
            elif snap != osnap:
                return True
        return False

    def to_bytes(self) -> bytes:
        """Bytes de la tabla (cantidad, descriptores y datos)."""
        hashes = sorted(self._entries)
        clean = not self.is_modified()
        data = bytearray(self._lead if clean else b"")
        descs = []
        for h in hashes:
            t, v = self._entries[h]
            if clean:
                off = len(data)
                data += self._raw[h]
            else:
                if t in (RgdType.FLOAT, RgdType.INT, RgdType.TABLE, RgdType.TABLE_INT):
                    data += b"\0" * (-len(data) % 4)
                off = len(data)
                if isinstance(v, RgdTable):
                    data += v.to_bytes()
                elif isinstance(v, RawValue):
                    data += v.data
                else:
                    try:
                        data += _encode_scalar(t, v)
                    except UnicodeEncodeError:
                        raise ValueError(f"El texto de la clave {h:#010x} no es ASCII: {v!r}. "
                                         "Usa WStr para texto UTF-16.") from None
            descs.append(_DESC.pack(h, t, off))
        return _U32.pack(len(hashes)) + b"".join(descs) + bytes(data)

    # --------------------------------------------------------------- lectura

    @classmethod
    def _parse(cls, buf: memoryview, base: int, end: int, source: str | None) -> "RgdTable":
        """Lee una tabla que empieza en `base` y no puede pasar de `end`."""
        if base + 4 > end:
            raise FormatError("Tabla de RGD truncada", source=source, offset=base)
        n = _U32.unpack_from(buf, base)[0]
        ds = base + 4 + n * _DESC.size
        if ds > end:
            raise FormatError(f"La tabla de RGD dice tener {n} claves y no caben", source=source, offset=base)
        recs = [_DESC.unpack_from(buf, base + 4 + i * _DESC.size) for i in range(n)]
        order = sorted(recs, key=lambda r: r[2])
        table = cls()
        if order:
            table._lead = bytes(buf[ds:ds + order[0][2]])
        orig: dict[int, tuple[int, object]] = {}
        for i, (h, t, off) in enumerate(order):
            p = ds + off
            nxt = ds + order[i + 1][2] if i + 1 < len(order) else end
            if not (ds <= p <= nxt <= end):
                raise FormatError(f"Posición de la clave {h:#010x} fuera de su tabla", source=source, offset=p)
            v = cls._parse_value(buf, t, p, nxt, source)
            if h in table._entries:
                raise FormatError(f"Clave repetida {h:#010x} en una tabla de RGD", source=source, offset=base)
            table._entries[h] = (t, v)
            table._raw[h] = bytes(buf[p:nxt])
            orig[h] = (t, table._snapshot_of(t, v))
        table._orig = orig
        return table

    @classmethod
    def _parse_value(cls, buf: memoryview, t: int, p: int, end: int, source: str | None) -> Value:
        def need(n: int) -> None:
            if p + n > end:
                raise FormatError(f"Valor de tipo {t} truncado", source=source, offset=p)

        if t == RgdType.FLOAT:
            need(4)
            return _F32.unpack_from(buf, p)[0]
        if t == RgdType.INT:
            need(4)
            return _I32.unpack_from(buf, p)[0]
        if t == RgdType.BOOL:
            need(1)
            if buf[p] > 1:
                return RawValue(t, bytes(buf[p:end]))  # booleano raro: no se toca
            return bool(buf[p])
        if t == RgdType.STRING:
            raw = bytes(buf[p:end])
            z = raw.find(b"\0")
            if z < 0:
                raise FormatError("Texto ASCII sin \\0 final", source=source, offset=p)
            try:
                return raw[:z].decode("ascii")
            except UnicodeDecodeError:
                return RawValue(t, raw)
        if t == RgdType.WSTRING:
            raw = bytes(buf[p:end])
            for z in range(0, len(raw) - 1, 2):
                if raw[z:z + 2] == b"\0\0":
                    try:
                        return WStr(raw[:z].decode("utf-16-le"))
                    except UnicodeDecodeError:
                        return RawValue(t, raw)
            raise FormatError("Texto UTF-16 sin \\0\\0 final", source=source, offset=p)
        if t in (RgdType.TABLE, RgdType.TABLE_INT):
            return cls._parse(buf, p, end, source)
        return RawValue(t, bytes(buf[p:end]))


def body_of(data: bytes) -> bytes:
    """Cuerpo (tabla raíz) de un RGD sin armar el árbol. Rápido: para búsquedas."""
    ch = ChunkyFile.parse(data)
    aegd = ch.find("AEGD")
    if not isinstance(aegd, DataChunk) or len(aegd.data) < 8:
        raise FormatError("El archivo no tiene un chunk DATA AEGD válido")
    return aegd.data[8:]


def scan(body: bytes) -> Iterator[tuple[tuple[int, ...], int, object]]:
    """Recorre los valores de un cuerpo de RGD sin crear RgdTable.

    Da (ruta de hashes, tipo, valor) para los valores que no son tablas:
    float, int, bool, str (ASCII o UTF-16) o bytes para tipos desconocidos.
    Es unas 5 veces más rápido que RgdFile.parse(...).root.walk(); no sirve
    para escribir. Si el cuerpo está dañado, lanza FormatError.
    """
    unpack_u32 = _U32.unpack_from
    unpack_desc = _DESC.unpack_from
    unpack_f = _F32.unpack_from
    n_body = len(body)
    stack: list[tuple[int, tuple[int, ...]]] = [(0, ())]
    while stack:
        base, prefix = stack.pop()
        if base + 4 > n_body:
            raise FormatError("Tabla de RGD truncada", offset=base)
        n = unpack_u32(body, base)[0]
        ds = base + 4 + 12 * n
        if ds > n_body:
            raise FormatError("Tabla de RGD con demasiadas claves", offset=base)
        for i in range(n):
            h, t, off = unpack_desc(body, base + 4 + 12 * i)
            p = ds + off
            if t == 0:
                yield prefix + (h,), t, unpack_f(body, p)[0]
            elif t == 3:
                z = body.find(b"\0", p)
                yield prefix + (h,), t, body[p:z].decode("latin-1")
            elif t == 4:
                z = p
                while body[z:z + 2] != b"\0\0":
                    z += 2
                    if z >= n_body:
                        raise FormatError("Texto UTF-16 sin fin", offset=p)
                yield prefix + (h,), t, body[p:z].decode("utf-16-le", "replace")
            elif t == 100 or t == 101:
                stack.append((p, prefix + (h,)))
            elif t == 2:
                yield prefix + (h,), t, body[p] != 0
            elif t == 1:
                yield prefix + (h,), t, _I32.unpack_from(body, p)[0]
            else:
                yield prefix + (h,), t, None


class RgdFile:
    """Un archivo .rgd: el contenedor chunky y la tabla raíz."""

    def __init__(self, root: RgdTable | None = None, chunky: ChunkyFile | None = None) -> None:
        self.root = root if root is not None else RgdTable()
        if chunky is None:
            chunky = ChunkyFile([DataChunk.make("AEGD", b"", 1)])
        self.chunky = chunky
        self.issues: list[str] = list(chunky.issues)

    def _aegd(self) -> DataChunk:
        c = self.chunky.find("AEGD")
        if not isinstance(c, DataChunk):
            raise FormatError("El RGD no tiene el chunk DATA AEGD")
        return c

    @classmethod
    def parse(cls, data: bytes, source: str | None = None) -> "RgdFile":
        ch = ChunkyFile.parse(data, source=source)
        aegd = [c for c in ch.chunks if isinstance(c, DataChunk) and c.id == "AEGD"]
        if not aegd:
            raise FormatError("El archivo es chunky pero no tiene el chunk DATA AEGD de un RGD", source=source)
        if len(aegd) > 1:
            raise FormatError(f"El RGD tiene {len(aegd)} chunks AEGD; solo se admite uno [verificar]",
                              source=source)
        d = aegd[0].data
        if len(d) < 8:
            raise FormatError("Chunk AEGD truncado", source=source)
        crc, length = struct.unpack_from("<2I", d, 0)
        body = memoryview(d)[8:]
        f = cls.__new__(cls)
        f.chunky = ch
        f.issues = list(ch.issues)
        if length != len(body):
            raise FormatError(f"El largo guardado del cuerpo ({length}) no coincide con el real ({len(body)})",
                              source=source)
        if zlib.crc32(body) != crc:
            f.issues.append("El CRC32 del cuerpo no coincide con el guardado; el archivo puede estar dañado. "
                            "Al guardar se recalcula.")
        f.root = RgdTable._parse(body, 0, len(body), source)
        f._orig_aegd = d
        return f

    @classmethod
    def read(cls, path: str | os.PathLike) -> "RgdFile":
        with open(path, "rb") as fh:
            return cls.parse(fh.read(), source=os.fspath(path))

    def to_bytes(self) -> bytes:
        aegd = self._aegd()
        orig = getattr(self, "_orig_aegd", None)
        if orig is not None and not self.root.is_modified():
            aegd.data = orig  # intacto: se conserva hasta un CRC dañado
        else:
            body = self.root.to_bytes()
            aegd.data = struct.pack("<2I", zlib.crc32(body), len(body)) + body
        return self.chunky.to_bytes()

    def write(self, path: str | os.PathLike) -> None:
        """Escribe de forma atómica. Para escribir en el mod, usar safety.transaction."""
        path = os.fspath(path)
        tmp = f"{path}.dawntmp"
        with open(tmp, "wb") as fh:
            fh.write(self.to_bytes())
        os.replace(tmp, path)
