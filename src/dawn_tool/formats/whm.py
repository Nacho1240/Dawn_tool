"""Lectura de mallas de modelos .whm (solo lo necesario para el visor estático).

Distribución de `RSGM/MSGR/MSLC/DATA` v2, comprobada con las 6831 mallas de
3rd Generation (la suma de índices es 3 × polígonos en todas):

    int32 0 · byte 1 · int32 polígonos · int32 0 · int32 huesos
    por hueso: str nombre (int32 largo + bytes) · int32 índice
    int32 vértices · int32 tipo (37 = sin piel, 39 = con pesos de piel)
    posiciones 3f × v · [tipo 39: pesos 3f + 4 bytes de huesos, × v] · normales 3f × v · uv 2f × v
    int32 0 · int32 materiales
    por material: str textura · int32 índices · uint16 × índices · 8 bytes [verificar qué son]
    (casi siempre quedan 12 bytes al final; unos pocos modelos traen más datos)

El nombre de cada material es la ruta de la textura sin extensión, igual que en
`RSGM/SSHR`. Las animaciones y el esqueleto no se leen: el visor es estático.
**[verificar]** Las piezas atadas a un hueso podrían estar en coordenadas del hueso.
"""

from __future__ import annotations

import struct
from array import array
from dataclasses import dataclass, field

from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, FolderChunk


@dataclass
class Material:
    texture: str            # ruta sin extensión
    indices: array          # uint16, de a tres por triángulo


@dataclass
class Mesh:
    name: str
    positions: array        # float32 x,y,z
    normals: array
    uvs: array              # float32 u,v
    materials: list[Material] = field(default_factory=list)
    bones: list[str] = field(default_factory=list)
    skinned: bool = False

    @property
    def vertex_count(self) -> int:
        return len(self.positions) // 3

    @property
    def triangle_count(self) -> int:
        return sum(len(m.indices) for m in self.materials) // 3


def _floats(d: bytes, o: int, n: int) -> array:
    if o + 4 * n > len(d):
        raise struct.error(f"faltan {o + 4 * n - len(d)} bytes")
    a = array("f")
    a.frombytes(d[o:o + 4 * n])
    return a


def parse_mesh(name: str, d: bytes, source: str | None = None) -> Mesh:
    try:
        o = 0
        _a, _flag, npoly, _b, nbones = struct.unpack_from("<iBiii", d, o)
        o += 17
        bones = []
        for _ in range(nbones):
            n = struct.unpack_from("<i", d, o)[0]
            bones.append(d[o + 4:o + 4 + n].decode("latin-1"))
            o += 4 + n + 4
        nv, vtype = struct.unpack_from("<ii", d, o)
        o += 8
        pos = _floats(d, o, 3 * nv)
        o += 12 * nv
        if vtype == 39:
            o += 16 * nv
        elif vtype != 37:
            raise FormatError(f"Tipo de vértice {vtype} desconocido en la malla '{name}' (se conocen 37 y 39)",
                              source=source, offset=o - 4)
        nor = _floats(d, o, 3 * nv)
        o += 12 * nv
        uvs = _floats(d, o, 2 * nv)
        o += 8 * nv
        o += 4
        nmat = struct.unpack_from("<i", d, o)[0]
        o += 4
        mats = []
        for _ in range(nmat):
            n = struct.unpack_from("<i", d, o)[0]
            tex = d[o + 4:o + 4 + n].decode("latin-1")
            o += 4 + n
            ni = struct.unpack_from("<i", d, o)[0]
            o += 4
            if o + 2 * ni > len(d):
                raise struct.error("índices truncados")
            idx = array("H")
            idx.frombytes(d[o:o + 2 * ni])
            o += 2 * ni + 8
            mats.append(Material(tex, idx))
    except struct.error as e:
        raise FormatError(f"Malla '{name}' truncada: {e}", source=source) from None
    if len(pos) != 3 * nv or len(uvs) != 2 * nv:
        raise FormatError(f"Malla '{name}' truncada", source=source)
    m = Mesh(name, pos, nor, uvs, mats, bones, vtype == 39)
    if sum(len(x.indices) for x in mats) != 3 * npoly:
        raise FormatError(f"La malla '{name}' dice tener {npoly} polígonos y sus índices no cuadran", source=source)
    if any(i >= nv for x in mats for i in x.indices):
        raise FormatError(f"La malla '{name}' tiene índices fuera de sus {nv} vértices", source=source)
    return m


def read_meshes(data: bytes, source: str | None = None) -> list[Mesh]:
    """Todas las mallas de un .whm (RSGM/MSGR/MSLC)."""
    ch = ChunkyFile.parse(data, source=source)
    out = []
    for path, c in ch.walk():
        if path == "RSGM/MSGR/MSLC" and isinstance(c, FolderChunk):
            d = c.find("DATA")
            if d is not None:
                out.append(parse_mesh(c.name, d.data, source))
    return out
