"""Decodificación de texturas DXT1/DXT3/DXT5 a RGBA con numpy (extra gui).

Implementación propia del formato S3TC/DXT, que está documentado públicamente.
"""

from __future__ import annotations

import numpy as np

from dawn_tool.formats.rsh import DXT1, DXT3, DXT5, RGB, RGBA, Texture


def _rgb565(c: np.ndarray) -> np.ndarray:
    r = ((c >> 11) & 31).astype(np.uint32) * 255 // 31
    g = ((c >> 5) & 63).astype(np.uint32) * 255 // 63
    b = (c & 31).astype(np.uint32) * 255 // 31
    return np.stack([r, g, b], axis=-1)


def _color_block(blk: np.ndarray, dxt1: bool) -> tuple[np.ndarray, np.ndarray]:
    """blk: (N, 8) uint8 → colores (N, 16, 3) y alfa de DXT1 (N, 16)."""
    c0 = blk[:, 0].astype(np.uint16) | (blk[:, 1].astype(np.uint16) << 8)
    c1 = blk[:, 2].astype(np.uint16) | (blk[:, 3].astype(np.uint16) << 8)
    p0, p1 = _rgb565(c0), _rgb565(c1)
    four = (c0 > c1) | (not dxt1)
    p2 = np.where(four[:, None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    p3 = np.where(four[:, None], (p0 + 2 * p1) // 3, 0)
    pal = np.stack([p0, p1, p2, p3], axis=1)                       # (N, 4, 3)
    bits = blk[:, 4:8].astype(np.uint32)
    word = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = (word[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3   # (N, 16)
    cols = np.take_along_axis(pal, idx[..., None].astype(np.int64).repeat(3, -1), axis=1)
    alpha = np.where(dxt1 & ~four[:, None] & (idx == 3), 0, 255)
    return cols, alpha


def _alpha_dxt5(blk: np.ndarray) -> np.ndarray:
    a0, a1 = blk[:, 0].astype(np.int32), blk[:, 1].astype(np.int32)
    k = np.arange(1, 7)
    eight = (a0 > a1)[:, None]
    pal8 = ((7 - k) * a0[:, None] + k * a1[:, None]) // 7
    k6 = np.arange(1, 5)
    pal6 = ((5 - k6) * a0[:, None] + k6 * a1[:, None]) // 5
    pal6 = np.concatenate([pal6, np.zeros_like(a0)[:, None], np.full_like(a0, 255)[:, None]], axis=1)
    pal = np.concatenate([a0[:, None], a1[:, None], np.where(eight, pal8, pal6)], axis=1)   # (N, 8)
    bits = np.zeros(len(blk), dtype=np.uint64)
    for i in range(6):
        bits |= blk[:, 2 + i].astype(np.uint64) << np.uint64(8 * i)
    idx = (bits[:, None] >> (np.uint64(3) * np.arange(16, dtype=np.uint64))) & np.uint64(7)
    return np.take_along_axis(pal, idx.astype(np.int64), axis=1)


def decode(tex: Texture) -> np.ndarray:
    """Devuelve (alto, ancho, 4) uint8 RGBA. Las DDS de DoW se guardan de arriba abajo [verificar]."""
    w, h = tex.width, tex.height
    raw = np.frombuffer(tex.data, dtype=np.uint8)
    if tex.format == RGBA:
        img = raw[: w * h * 4].reshape(h, w, 4)[..., [2, 1, 0, 3]]   # BGRA → RGBA
        return np.ascontiguousarray(img)
    if tex.format == RGB:
        img = raw[: w * h * 3].reshape(h, w, 3)[..., ::-1]
        return np.concatenate([img, np.full((h, w, 1), 255, np.uint8)], axis=2)
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    size = 8 if tex.format == DXT1 else 16
    blk = raw[: bw * bh * size].reshape(-1, size)
    if tex.format == DXT1:
        cols, alpha = _color_block(blk, True)
    else:
        cols, _a = _color_block(blk[:, 8:], False)
        if tex.format == DXT3:
            nib = blk[:, :8]
            alpha = np.stack([(nib & 15) * 17, (nib >> 4) * 17], axis=-1).reshape(-1, 16)
        elif tex.format == DXT5:
            alpha = _alpha_dxt5(blk[:, :8])
        else:
            raise ValueError(tex.format)
    rgba = np.concatenate([cols, alpha[..., None]], axis=-1).astype(np.uint8)   # (N, 16, 4)
    img = rgba.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(img[:h, :w])


__all__ = ["decode", "DXT1", "DXT3", "DXT5"]
