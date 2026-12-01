"""Escritor de archivos SGA v2 (Dark Crusade).

Copia la distribución de los SGA del juego (comprobada con `DXP2Data.sga`,
2026-12-01; ver docs/REFERENCIA.md, sección 5):

- cabecera desde el byte 180: índice (24 B), una unidad `data` (138 B), las
  carpetas (12 B), los archivos (20 B) y la tabla de nombres, en ese orden;
- carpetas en recorrido en profundidad (al visitar una se reservan sus subcarpetas, contiguas) y
  alfabético; la raíz se llama `''` y las demás llevan la ruta completa con `\\`;
- los archivos de cada carpeta contiguos y en orden alfabético; los nombres de
  carpeta primero y después los de archivo;
- antes de los datos de cada archivo, 264 bytes: nombre del archivo (sin
  carpeta, relleno a 256), fecha Unix y CRC32 del contenido descomprimido;
- almacenamiento: 32 (zlib) para menos de 4 KB, 16 (zlib) para el resto y 0
  (sin comprimir) si comprimir no ahorra nada;
- MD5 de la cabecera y del archivo con las claves de Relic.
"""

from __future__ import annotations

import hashlib
import os
import struct
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from dawn_tool.formats.sga import (_DRIVE, _FILE, _FILE_EIGEN, _FOLDER, _HEADER_EIGEN, _HEADER_POS, _PREAMBLE,
                                   _SIGNATURE, _TOC, STORE, ZLIB_BUFFER, ZLIB_STREAM)

SMALL = 4096


@dataclass(frozen=True)
class SgaInput:
    path: str                    # ruta dentro del archivo, con '/' ('attrib/weapon/x.rgd')
    read: Callable[[], bytes]    # el contenido se lee al escribir, de a uno
    mtime: int = 0


def _storage_for(data: bytes) -> tuple[int, bytes]:
    if not data:
        return STORE, data
    packed = zlib.compress(data, 9)
    if len(packed) >= len(data):
        return STORE, data
    return (ZLIB_STREAM if len(data) < SMALL else ZLIB_BUFFER), packed


def _check_name(s: str, what: str) -> bytes:
    try:
        b = s.encode("ascii")
    except UnicodeEncodeError as e:
        raise ValueError(f"El {what} «{s}» tiene caracteres que no son ASCII: el SGA no los guarda.") from e
    return b


def write_sga(dest: Path | str, files: Iterable[SgaInput], *, name: str, drive_alias: str = "data",
              progress: Callable[[str, int, int], None] | None = None) -> dict[str, int]:
    """Escribe el SGA en `dest` (atómico: temporal y os.replace). Devuelve un resumen."""
    dest = Path(dest)
    lista = sorted(files, key=lambda f: f.path.lower())
    vistos: set[str] = set()
    for f in lista:
        k = f.path.replace("\\", "/").strip("/").lower()
        if k in vistos:
            raise ValueError(f"Hay dos archivos con la ruta {f.path} (sin distinguir mayúsculas).")
        vistos.add(k)

    # Árbol de carpetas: ruta en minúsculas → nombre con las mayúsculas originales.
    hijos: dict[str, set[str]] = {"": set()}
    archivos_de: dict[str, list[SgaInput]] = {"": []}
    nombre_de: dict[str, str] = {"": ""}
    for f in lista:
        partes = f.path.replace("\\", "/").strip("/").split("/")
        padre = ""
        for i in range(len(partes) - 1):
            clave = "/".join(p.lower() for p in partes[:i + 1])
            nombre_de.setdefault(clave, "\\".join(partes[:i + 1]))
            hijos.setdefault(padre, set()).add(clave)
            hijos.setdefault(clave, set())
            archivos_de.setdefault(clave, [])
            padre = clave
        archivos_de.setdefault(padre, []).append(f)

    # Orden del juego (comprobado al rehacer W40kData.sga): recorrido en profundidad; al visitar una carpeta
    # se reserva el bloque contiguo de sus subcarpetas y se le asignan sus archivos, y después se visita cada
    # subcarpeta en orden alfabético.
    orden = [""]
    rango_sub: dict[str, tuple[int, int]] = {}
    rango_archivos: dict[str, tuple[int, int]] = {}
    archivos: list[SgaInput] = []
    pila = [""]
    while pila:
        c = pila.pop()
        kids = sorted(hijos[c])
        rango_sub[c] = (len(orden), len(orden) + len(kids))
        orden.extend(kids)
        fs = sorted(archivos_de[c], key=lambda f: f.path.lower())
        rango_archivos[c] = (len(archivos), len(archivos) + len(fs))
        archivos.extend(fs)
        pila.extend(reversed(kids))
    pos = {c: n for n, c in enumerate(orden)}

    nombres = bytearray()

    def nombre(s: bytes) -> int:
        off = len(nombres)
        nombres.extend(s + b"\0")
        return off

    folder_name_off = [nombre(_check_name(nombre_de[c], "nombre de carpeta")) for c in orden]
    file_name_off = [nombre(_check_name(f.path.replace("\\", "/").rsplit("/", 1)[-1], "nombre de archivo"))
                     for f in archivos]

    n_f, n_a = len(orden), len(archivos)
    d_off = _TOC.size
    f_off = d_off + _DRIVE.size
    a_off = f_off + n_f * _FOLDER.size
    n_off = a_off + n_a * _FILE.size
    header_size = n_off + len(nombres)
    data_pos = _HEADER_POS + header_size

    tmp = dest.with_name(dest.name + ".dawntmp")
    tamanos = {"archivos": n_a, "carpetas": n_f, "sin_comprimir": 0, "bytes": 0}
    registros: list[tuple[int, int, int, int, int]] = []
    try:
        with open(tmp, "w+b") as out:
            out.write(b"\0" * data_pos)            # la cabecera se escribe al final, con los tamaños
            rel = 0
            for k, f in enumerate(archivos):
                data = f.read()
                storage, packed = _storage_for(data)
                if storage == STORE:
                    tamanos["sin_comprimir"] += 1
                fname = f.path.replace("\\", "/").rsplit("/", 1)[-1].encode("ascii")
                pre = fname[:255].ljust(256, b"\0") + struct.pack("<2I", f.mtime or int(time.time()),
                                                                 zlib.crc32(data))
                out.write(pre)
                rel += _PREAMBLE
                registros.append((file_name_off[k], storage, rel, len(packed), len(data)))
                out.write(packed)
                rel += len(packed)
                tamanos["bytes"] += len(data)
                if progress and (k % 200 == 0 or k + 1 == n_a):
                    progress("empaquetando", k + 1, n_a)

            hdr = bytearray()
            hdr += _TOC.pack(d_off, 1, f_off, n_f, a_off, n_a, n_off, n_f + n_a)
            alias = _check_name(drive_alias, "alias de unidad")
            hdr += _DRIVE.pack(alias.ljust(64, b"\0"), _check_name(name.lower(), "nombre").ljust(64, b"\0")[:64],
                               0, n_f, 0, n_a, 0)
            for c in orden:
                s1, s2 = rango_sub[c]
                x1, x2 = rango_archivos[c]
                hdr += _FOLDER.pack(folder_name_off[pos[c]], s1, s2, x1, x2)
            for r in registros:
                hdr += _FILE.pack(*r)
            hdr += nombres
            assert len(hdr) == header_size

            header_md5 = hashlib.md5(_HEADER_EIGEN + bytes(hdr)).digest()
            pre = bytearray()
            pre += _SIGNATURE + struct.pack("<2H", 2, 0) + b"\0" * 16
            pre += name.encode("utf-16-le")[:128].ljust(128, b"\0")
            pre += header_md5 + struct.pack("<2I", header_size, data_pos)
            assert len(pre) == _HEADER_POS
            out.seek(0)
            out.write(pre)
            out.write(hdr)
            # MD5 del archivo: desde el byte 180 hasta el final
            out.flush()
            h = hashlib.md5(_FILE_EIGEN)
            out.seek(_HEADER_POS)
            while True:
                b = out.read(1 << 20)
                if not b:
                    break
                h.update(b)
            out.seek(12)
            out.write(h.digest())
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    tamanos["tamano_sga"] = dest.stat().st_size
    return tamanos
