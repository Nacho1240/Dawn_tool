"""Generadores de archivos sintéticos para los tests.

Escriben los formatos tal como están documentados en docs/REFERENCIA.md
(comprobados con archivos reales). Son solo para tests: el código de la
aplicación no los importa. Si un test necesita un caso raro (archivo corrupto,
mayúsculas cambiadas), se genera aquí o se modifica la salida de estos.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass, field
from typing import Union

# ======================================================================= UCS


def make_ucs(
    entries: list[tuple[int, str]] | None = None,
    *,
    lines: list[str] | None = None,
    bom: bool = True,
    newline: str = "\r\n",
    final_newline: bool = True,
) -> bytes:
    """Genera un .ucs en UTF-16 LE.

    `entries` da pares (id, texto) que se escriben como `id<TAB>texto`.
    `lines` permite escribir líneas crudas (para casos inválidos).
    """
    if lines is None:
        lines = [f"{i}\t{t}" for i, t in (entries or [])]
    text = newline.join(lines)
    if final_newline and lines:
        text += newline
    data = text.encode("utf-16-le")
    return (b"\xff\xfe" + data) if bom else data


# ==================================================================== chunky

CHUNKY_MAGIC = b"Relic Chunky\r\n\x1a\x00"


@dataclass
class Data:
    id: str
    payload: bytes = b""
    version: int = 1
    name: str = ""


@dataclass
class Fold:
    id: str
    children: list["Chunk"] = field(default_factory=list)
    version: int = 1
    name: str = ""


Chunk = Union[Data, Fold]


def _chunk_bytes(c: Chunk) -> bytes:
    name = (c.name.encode("ascii") + b"\0") if c.name else b""
    if isinstance(c, Data):
        body = c.payload
        typ = b"DATA"
    else:
        body = b"".join(_chunk_bytes(x) for x in c.children)
        typ = b"FOLD"
    ident = c.id.encode("ascii")
    assert len(ident) == 4, c.id
    return typ + ident + struct.pack("<3I", c.version, len(body), len(name)) + name + body


def make_chunky(chunks: list[Chunk], *, version: tuple[int, int] = (1, 1)) -> bytes:
    """Genera un archivo Relic Chunky (por defecto v1.1, la de Dark Crusade)."""
    return CHUNKY_MAGIC + struct.pack("<2I", *version) + b"".join(_chunk_bytes(c) for c in chunks)


# ======================================================================= SGA

SGA_HEADER_EIGEN = b"DFC9AF62-FC1B-4180-BC27-11CCE87D3EFF"
SGA_FILE_EIGEN = b"E01519D6-2DB7-4640-AF54-0A23319C56C3"
SGA_HEADER_POS = 180
SGA_STORE, SGA_ZLIB_BUFFER, SGA_ZLIB_STREAM = 0, 16, 32


def make_sga(
    files: dict[str, bytes | tuple[bytes, int]],
    *,
    name: str = "TestData",
    alias: str = "data",
    storage: int = SGA_ZLIB_BUFFER,
    mtime: int = 1_155_606_128,
) -> bytes:
    """Genera un SGA v2 con una unidad.

    `files` mapea rutas con '/' o '\\' (con las mayúsculas que se quieran
    conservar) a contenido, o a (contenido, almacenamiento). Las carpetas se
    ordenan en anchura, como en los SGA reales, para que las subcarpetas de
    cada carpeta queden contiguas.
    """
    # árbol de carpetas
    tree: dict[str, list[tuple[str, bytes, int]]] = {"": []}
    subdirs: dict[str, list[str]] = {"": []}
    for raw_path, value in files.items():
        data, st = value if isinstance(value, tuple) else (value, storage)
        parts = raw_path.replace("/", "\\").split("\\")
        folder = ""
        for part in parts[:-1]:
            child = f"{folder}\\{part}" if folder else part
            if child not in tree:
                tree[child] = []
                subdirs[child] = []
                subdirs[folder].append(child)
            folder = child
        tree[folder].append((parts[-1], data, st))

    order: list[str] = [""]
    i = 0
    while i < len(order):
        order.extend(sorted(subdirs[order[i]], key=str.lower))
        i += 1
    index_of = {f: n for n, f in enumerate(order)}

    names = bytearray()

    def add_name(s: str) -> int:
        off = len(names)
        names.extend(s.encode("ascii") + b"\0")
        return off

    folder_recs: list[bytes] = []
    file_recs: list[bytes] = []
    blob = bytearray()
    file_count = 0
    for f in order:
        subs = sorted(subdirs[f], key=str.lower)
        # Sin subcarpetas: rango vacío (n, n), como en W40kDataLoc.sga.
        first_sub = index_of[subs[0]] if subs else len(order)
        last_sub = index_of[subs[-1]] + 1 if subs else len(order)
        first_file = file_count
        for fname, data, st in tree[f]:
            stored = data if st == SGA_STORE else zlib.compress(data)
            pre = fname.encode("ascii").ljust(256, b"\0") + struct.pack("<2I", mtime, zlib.crc32(data))
            blob.extend(pre)
            data_off = len(blob)
            blob.extend(stored)
            file_recs.append((fname, st, data_off, len(stored), len(data)))  # type: ignore[arg-type]
            file_count += 1
        folder_recs.append((f, first_sub, last_sub, first_file, file_count))  # type: ignore[arg-type]

    # nombres: primero carpetas, luego archivos
    folder_bytes = b"".join(struct.pack("<I4H", add_name(f), a, b, c, d) for f, a, b, c, d in folder_recs)  # type: ignore[misc]
    file_bytes = b"".join(struct.pack("<5I", add_name(n), st, off, packed, size)
                          for n, st, off, packed, size in file_recs)  # type: ignore[misc]

    drive = struct.pack(
        "<64s64s5H", alias.encode("ascii"), name.lower().encode("ascii"),
        0, len(order), 0, file_count, 0,
    )
    drive_off = 24
    folder_off = drive_off + len(drive)
    file_off = folder_off + len(folder_bytes)
    names_off = file_off + len(file_bytes)
    toc = struct.pack("<IHIHIHIH", drive_off, 1, folder_off, len(order), file_off, file_count,
                      names_off, len(order) + file_count)
    header = toc + drive + folder_bytes + file_bytes + bytes(names)

    header_md5 = hashlib.md5(SGA_HEADER_EIGEN + header).digest()
    body = header + bytes(blob)
    file_md5 = hashlib.md5(SGA_FILE_EIGEN + body).digest()
    data_pos = SGA_HEADER_POS + len(header)
    pre = (b"_ARCHIVE" + struct.pack("<2H", 2, 0) + file_md5
           + name.encode("utf-16-le").ljust(128, b"\0")[:128] + header_md5
           + struct.pack("<2I", len(header), data_pos))
    assert len(pre) == SGA_HEADER_POS
    return pre + body


# ============================================================ instalación falsa


def make_game(base, *, lang: str = "spanish", detail: int = 2, extra_modules: dict | None = None):
    """Crea una instalación mínima de Dark Crusade en `base` (un Path).

    W40k y DXP2 con sus .module reales simplificados, un SGA por juego y la
    carpeta Locale\\Spanish. Devuelve `base`. `extra_modules` mapea nombre →
    (líneas del .module, {ruta relativa: bytes}) para agregar mods.
    """
    base.mkdir(parents=True, exist_ok=True)
    (base / "darkcrusade.exe").write_bytes(b"MZ")
    (base / "Regions.ini").write_text(f"[global]\nlang = {lang}\n[mods]\n", encoding="utf-8")
    (base / "Local.ini").write_text(
        f"[global]\nmodeldetail={detail}\nsound_quality={detail}\ntexturedetail={detail}\n", encoding="utf-8")
    juegos = {
        "W40k": ([("UIName", "$1"), ("Playable", "0"), ("ModFolder", "W40k"),
                  ("DataFolder.1", "%LOCALE%\\Data"), ("DataFolder.2", "Data"),
                  ("ArchiveFile.1", "%LOCALE%\\W40kDataLoc"), ("ArchiveFile.2", "W40kData"),
                  ("ArchiveFile.3", "W40kDataGOTY"),
                  ("ArchiveFile.4", "W40kData-Whm-%MODEL-LEVEL%")],
                 {"W40kData.sga": make_sga({"attrib/weapon/bolter.rgd": b"w40k-bolter",
                                            "attrib/weapon/solo_w40k.rgd": b"w40k",
                                            "art/ebps/races/chaos/troops/Chaos_Marine.whm": b"whm"}),
                  "W40kData-Whm-High.sga": make_sga({"art/ebps/x_high.whm": b"high"}),
                  "Locale/Spanish/W40k.ucs": make_ucs([(1, "Marine")])}),
        "DXP2": ([("UIName", "$550000"), ("Playable", "1"), ("ModFolder", "DXP2"),
                  ("DataFolder.1", "%LOCALE%\\Data"), ("DataFolder.2", "Data"),
                  ("ArchiveFile.1", "DXP2Data"), ("RequiredMod.1", "W40k")],
                 {"DXP2Data.sga": make_sga({"attrib/weapon/bolter.rgd": b"dxp2-bolter",
                                            "attrib/weapon/solo_dxp2.rgd": b"dxp2"}),
                  "Data/attrib/weapon/suelto_dxp2.rgd": b"suelto",
                  "Locale/Spanish/DXP2.ucs": make_ucs([(2, "Necrón")])}),
    }
    juegos.update(extra_modules or {})
    for name, (keys, files) in juegos.items():
        (base / f"{name}.module").write_bytes(make_module(keys))
        folder = dict(keys).get("ModFolder", name)
        for rel, data in files.items():
            p = base / folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    return base


# ==================================================================== module


def make_module(keys: list[tuple[str, str]], *, header: str = "[global]", newline: str = "\r\n") -> bytes:
    """Genera un .module simple. Para casos raros, escribir el texto a mano."""
    lines = [header] + [f"{k} = {v}" for k, v in keys]
    return (newline.join(lines) + newline).encode("cp1252")
