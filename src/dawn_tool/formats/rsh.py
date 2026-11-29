"""Lectura de texturas .rsh (y del TXTR incrustado en un .whm).

`SHRF/TXTR/IMAG/ATTR` (16 bytes) = uint32 formato, ancho, alto, cantidad de mips.
`SHRF/TXTR/IMAG/DATA` = la imagen con toda su cadena de mips, el nivel 0 primero.
Comprobado con `dehamr.rsh`: formato 11, 256×256, 9 mips y 87.408 bytes, que
cuadra exactamente con DXT5. Los demás códigos se deducen del tamaño del nivel
0 y del código (8 = DXT1, 10 = DXT3, 11 = DXT5) **[verificar 8 y 10]**.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, DataChunk, FolderChunk

DXT1, DXT3, DXT5, RGBA, RGB = "DXT1", "DXT3", "DXT5", "RGBA", "RGB"
_BY_CODE = {8: DXT1, 10: DXT3, 11: DXT5}


@dataclass
class Texture:
    name: str
    format: str
    code: int
    width: int
    height: int
    mips: int
    data: bytes        # solo el nivel 0


def level0_size(fmt: str, w: int, h: int) -> int:
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    return {DXT1: bw * bh * 8, DXT3: bw * bh * 16, DXT5: bw * bh * 16, RGBA: w * h * 4, RGB: w * h * 3}[fmt]


def _mip_chain(fmt: str, w: int, h: int, mips: int) -> int:
    total = 0
    for _ in range(max(1, mips)):
        total += level0_size(fmt, w, h)
        w, h = max(1, w // 2), max(1, h // 2)
    return total


def _guess(code: int, w: int, h: int, mips: int, n: int) -> str | None:
    if code in _BY_CODE and _mip_chain(_BY_CODE[code], w, h, mips) <= n:
        return _BY_CODE[code]
    # Código 0 (6 archivos de 3rd Generation): sin comprimir, deducido por el tamaño.
    for fmt in (RGBA, RGB, DXT5, DXT1):
        if _mip_chain(fmt, w, h, mips) == n or level0_size(fmt, w, h) == n:
            return fmt
    return None


def texture_from_txtr(txtr: FolderChunk, source: str | None = None) -> Texture:
    imag = txtr.find("IMAG")
    attr = imag.find("ATTR") if isinstance(imag, FolderChunk) else None
    data = imag.find("DATA") if isinstance(imag, FolderChunk) else None
    if not isinstance(attr, DataChunk) or not isinstance(data, DataChunk) or len(attr.data) < 16:
        raise FormatError(f"La textura '{txtr.name}' no tiene IMAG/ATTR e IMAG/DATA", source=source)
    code, w, h, mips = struct.unpack_from("<4I", attr.data, 0)
    fmt = _guess(code, w, h, mips, len(data.data))
    if fmt is None:
        raise FormatError(f"Formato de imagen {code} desconocido ({w}×{h}, {len(data.data)} bytes)", source=source)
    return Texture(txtr.name, fmt, code, w, h, mips, data.data[:level0_size(fmt, w, h)])


def read_texture(data: bytes, source: str | None = None) -> Texture:
    """Primera textura de un .rsh (o .rtx)."""
    ch = ChunkyFile.parse(data, source=source)
    for _path, c in ch.walk():
        if isinstance(c, FolderChunk) and c.id == "TXTR":
            return texture_from_txtr(c, source)
    raise FormatError("El archivo no tiene ningún chunk TXTR", source=source)
