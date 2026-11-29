"""Modelo listo para el visor 3D (herramienta 2b): mallas + texturas decodificadas.

Cada material de una malla es una pieza. Su textura se busca, en orden:
1. TXTR incrustado en el mismo .whm con ese nombre;
2. `<textura>.rsh` en el índice (mod, requeridos y juego base);
3. si no hay, un patrón de cuadros, y la pieza queda marcada sin textura.
Necesita numpy (extra gui).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from dawn_tool.art.dxt import decode
from dawn_tool.formats.chunky import ChunkyFile, FolderChunk
from dawn_tool.formats.rsh import read_texture, texture_from_txtr
from dawn_tool.formats.whm import read_meshes
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths


@dataclass
class Part:
    mesh: str
    texture: str
    positions: np.ndarray      # (N, 3) float32
    uvs: np.ndarray            # (N, 2) float32
    triangles: np.ndarray      # (M, 3) uint32
    image: np.ndarray          # (alto, ancho, 4) uint8
    texture_source: str        # 'incrustada', ruta de la .rsh o 'sin textura'

    @property
    def textured(self) -> bool:
        return self.texture_source != "sin textura"


@dataclass
class Model:
    path: str
    parts: list[Part] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        if not self.parts:
            return np.zeros(3, np.float32), np.ones(3, np.float32)
        allp = np.concatenate([p.positions for p in self.parts])
        return allp.min(axis=0), allp.max(axis=0)


def checker(n: int = 64, cell: int = 8) -> np.ndarray:
    y, x = np.indices((n, n))
    on = ((x // cell + y // cell) % 2).astype(bool)
    img = np.empty((n, n, 4), np.uint8)
    img[on] = (220, 0, 220, 255)
    img[~on] = (40, 40, 40, 255)
    return img


def load_model(index: Index, path: str, data: bytes | None = None) -> Model:
    data = index.read(path) if data is None else data
    model = Model(path)
    ch = ChunkyFile.parse(data, source=path)
    embedded = {c.name.lower(): c for p, c in ch.walk() if p == "RSGM/TXTR" and isinstance(c, FolderChunk)}
    cache: dict[str, tuple[np.ndarray, str]] = {}

    def textura(nombre: str) -> tuple[np.ndarray, str]:
        key = vpaths.normalize(nombre)
        if key in cache:
            return cache[key]
        res: tuple[np.ndarray, str] | None = None
        try:
            if nombre.lower() in embedded:
                res = decode(texture_from_txtr(embedded[nombre.lower()], path)), "incrustada"
            elif key + ".rsh" in index:
                res = decode(read_texture(index.read(key + ".rsh"), key + ".rsh")), key + ".rsh"
        except Exception as e:
            model.warnings.append(f"No se pudo leer la textura {nombre}: {e}")
        if res is None:
            model.warnings.append(f"Sin textura: {key}.rsh no existe (se muestra con cuadros).")
            res = checker(), "sin textura"
        cache[key] = res
        return res

    for m in read_meshes(data, path):
        pos = np.frombuffer(m.positions, np.float32).reshape(-1, 3)
        uv = np.frombuffer(m.uvs, np.float32).reshape(-1, 2)
        for mat in m.materials:
            tri = np.frombuffer(mat.indices, np.uint16).astype(np.uint32).reshape(-1, 3)
            img, src = textura(mat.texture)
            model.parts.append(Part(m.name, mat.texture, pos, uv, tri, img, src))
    model.warnings = list(dict.fromkeys(model.warnings))
    return model
