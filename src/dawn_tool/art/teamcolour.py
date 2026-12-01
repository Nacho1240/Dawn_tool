"""Color de equipo (M3): capas `.wtp` y esquemas `.teamcolour`.

Comprobado con 3rd Generation (2026-12-01), 400 `.wtp`:

    TPAT (v3, nombre del patrón: 'default')
      INFO  8 B     uint32 ancho, alto
      PTLD  ×N      uint32 capa, uint32 tamaño (= ancho × alto) y una máscara de 1 byte por píxel
      IMAG/ATTR+DATA  imagen sin comprimir (código 0), BGRA, filas de arriba abajo
      PTBD  16 B    rectángulo de la insignia (4 float)        (opcional)
      PTBN  16 B    rectángulo del estandarte (4 float)        (opcional)

Capas: 0 Primary, 1 Secondary, 2 Trim, 3 Weapons, 4 Eyes (los nombres de los
colores del `.teamcolour`) y 5 Dirt. Lo más común es tener las seis. La IMAG
es la textura sin color de equipo: fuera de las máscaras coincide con la
`.rsh` (diferencia media 0,013); dentro es un gris claro (0,6 a 0,74), el
sombreado sobre el que se pinta el color.

`.teamcolour` es Lua: `UnitCustomization = { Primary = { r = .., g = .., b = .. }, ... }`
y `LocalInfo = { badge_name, banner_name, associated_race }`.

**Fórmula (aproximación, sin comprobar contra el juego):** para cada capa 0 a 4,
`color = color · (1 − m) + clip(gris · color_equipo · 2) · m`, con `gris` el
promedio RGB de la IMAG. Con el esquema más cercano, reproduce la `.rsh` de
`chaos_marine_unit` con un error medio de 0,087 (de 0 a 1) dentro de las
máscaras: sirve para ver cómo queda un esquema, no como copia exacta.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

import numpy as np

from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, DataChunk, FolderChunk

LAYERS = ("Primary", "Secondary", "Trim", "Weapons", "Eyes")   # capas 0 a 4
DIRT = 5


@dataclass
class TeamColour:
    name: str
    colours: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    race: str = ""
    badge: str = ""
    banner: str = ""


def parse_teamcolour(text: str, name: str = "") -> TeamColour:
    tc = TeamColour(name)
    for n in LAYERS:
        m = re.search(r"\b" + n + r"\s*=\s*\{([^}]*)\}", text)
        if m:
            vals = dict(re.findall(r"\b([rgb])\s*=\s*(\d+)", m.group(1)))
            tc.colours[n] = tuple(min(255, int(vals.get(c, 0))) for c in "rgb")  # type: ignore[assignment]
    for clave, attr in (("associated_race", "race"), ("badge_name", "badge"), ("banner_name", "banner")):
        m = re.search(clave + r'\s*=\s*"([^"]*)"', text)
        if m:
            setattr(tc, attr, m.group(1))
    return tc


@dataclass
class Wtp:
    width: int
    height: int
    masks: dict[int, np.ndarray]          # capa → (alto, ancho) uint8
    image: np.ndarray | None              # (alto, ancho, 4) RGBA uint8, o None si no trae
    badge: tuple[float, ...] | None = None
    banner: tuple[float, ...] | None = None
    notes: list[str] = field(default_factory=list)   # problemas tolerados al leer


def read_wtp(data: bytes, source: str | None = None) -> Wtp:
    ch = ChunkyFile.parse(data, source=source)
    tp = ch.find("TPAT")
    if not isinstance(tp, FolderChunk):
        raise FormatError("No es un .wtp: falta el chunk TPAT", source=source)
    info = tp.find("INFO")
    if not isinstance(info, DataChunk) or len(info.data) < 8:
        raise FormatError("El .wtp no tiene TPAT/INFO", source=source)
    w, h = struct.unpack_from("<2I", info.data)
    masks = {}
    notes: list[str] = []
    for c in tp.find_all("PTLD"):
        if not isinstance(c, DataChunk) or len(c.data) < 8:
            continue
        n, size = struct.unpack_from("<2I", c.data)
        if len(c.data) < 8 + size:
            raise FormatError(f"Capa {n} del .wtp cortada: dice {size} bytes y trae {len(c.data) - 8}",
                              source=source)
        if size == w * h:
            masks[n] = np.frombuffer(c.data, np.uint8, size, 8).reshape(h, w)
            continue
        # Un .wtp real de 3rd Generation (hh_chaos_nightlords_parts_default) trae la capa 5 de 512×512 con
        # INFO de 256×256: si la capa es cuadrada, se escala al tamaño de INFO y se anota.
        lado = int(round(size ** 0.5))
        if lado * lado != size:
            notes.append(f"Capa {n}: {size} bytes no es una imagen de {w}×{h}; se ignora.")
            continue
        m = np.frombuffer(c.data, np.uint8, size, 8).reshape(lado, lado)
        masks[n] = m[(np.arange(h) * lado // h)[:, None], (np.arange(w) * lado // w)[None, :]]
        notes.append(f"Capa {n} de {lado}×{lado} y el .wtp dice {w}×{h}: se escaló.")
    img = None
    imag = tp.find("IMAG")
    if isinstance(imag, FolderChunk):
        attr, dat = imag.find("ATTR"), imag.find("DATA")
        if isinstance(attr, DataChunk) and isinstance(dat, DataChunk) and len(attr.data) >= 16:
            code, iw, ih, _m = struct.unpack_from("<4I", attr.data)
            if code == 0 and len(dat.data) >= iw * ih * 4:
                img = np.frombuffer(dat.data, np.uint8, iw * ih * 4).reshape(ih, iw, 4)[..., [2, 1, 0, 3]].copy()
    rects = {}
    for cid in ("PTBD", "PTBN"):
        c = tp.find(cid)
        if isinstance(c, DataChunk) and len(c.data) >= 16:
            rects[cid] = struct.unpack_from("<4f", c.data)
    return Wtp(w, h, masks, img, rects.get("PTBD"), rects.get("PTBN"), notes)


def apply(wtp: Wtp, tc: TeamColour, base: np.ndarray | None = None) -> np.ndarray:
    """Textura RGBA (uint8) con el color de equipo. Sin IMAG en el .wtp, usa `base` (la .rsh)."""
    src = wtp.image if wtp.image is not None else base
    if src is None:
        raise ValueError("El .wtp no trae imagen y no se pasó la textura base.")
    if src.shape[:2] != (wtp.height, wtp.width):
        raise ValueError(f"La imagen mide {src.shape[1]}×{src.shape[0]} y las capas {wtp.width}×{wtp.height}.")
    rgb = src[..., :3].astype(np.float32) / 255
    gris = rgb.mean(-1, keepdims=True)
    out = rgb.copy()
    for i, nombre in enumerate(LAYERS):
        if i not in wtp.masks or nombre not in tc.colours:
            continue
        m = wtp.masks[i].astype(np.float32)[..., None] / 255
        color = np.array(tc.colours[nombre], np.float32) / 255
        out = out * (1 - m) + np.clip(gris * color * 2, 0, 1) * m
    res = np.empty_like(src)
    res[..., :3] = np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)
    res[..., 3] = src[..., 3]
    return res


def schemes(index, race: str | None = None) -> list[str]:
    """Esquemas `.teamcolour` del índice (`art/team_colours/<raza>/x.teamcolour`), de una raza o todos."""
    pre = "art/team_colours/" + (race.lower() + "/" if race else "")
    return [p for p in index.under("art/team_colours", ".teamcolour") if p.startswith(pre)]
