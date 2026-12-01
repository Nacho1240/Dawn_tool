"""Miniaturas (M3): una imagen chica de un modelo o una textura para el explorador «Archivos».

El modelo se dibuja por software con QPainter, sin OpenGL: los triángulos se
ordenan de atrás hacia adelante, cada uno con el color de su textura en el
centro de sus UV y un sombreado según hacia dónde mira. Es rápido (unas
decenas de milisegundos con 5000 triángulos) y funciona sin tarjeta gráfica.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

from dawn_tool.art.model import Model

MAX_TRIANGLES = 30000


def _rot(yaw: float, pitch: float) -> np.ndarray:
    y, p = math.radians(yaw), math.radians(pitch)
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]], np.float32)
    rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]], np.float32)
    return rx @ ry


def render_model(model: Model, size: int = 192, yaw: float = 210.0, pitch: float = -15.0) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor("#2b2d31"))
    if not model.parts:
        return img
    lo, hi = model.bounds()
    centro = (lo + hi) / 2
    radio = float(max(np.linalg.norm(hi - lo) / 2, 1e-6))
    r = _rot(yaw, pitch)
    tris, colores, prof = [], [], []
    luz = np.array([0.3, 0.5, -0.8], np.float32)
    luz /= np.linalg.norm(luz)
    for p in model.parts:
        if len(p.triangles) == 0:
            continue
        v = (p.positions - centro) @ r.T
        t = p.triangles[:MAX_TRIANGLES]
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        n = np.cross(b - a, c - a)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        sombra = 0.35 + 0.65 * np.abs(n @ luz)
        uv = (p.uvs[t[:, 0]] + p.uvs[t[:, 1]] + p.uvs[t[:, 2]]) / 3
        h, w = p.image.shape[:2]
        if p.textured:
            px = np.clip((uv[:, 0] % 1.0) * w, 0, w - 1).astype(int)
            py = np.clip((uv[:, 1] % 1.0) * h, 0, h - 1).astype(int)
            col = p.image[py, px, :3].astype(np.float32)
        else:
            col = np.tile(np.array([200, 0, 200], np.float32), (len(t), 1))
        tris.append(np.stack([a, b, c], axis=1))
        colores.append(np.clip(col * sombra[:, None], 0, 255))
        prof.append((a[:, 2] + b[:, 2] + c[:, 2]) / 3)
    if not tris:
        return img
    tris_a = np.concatenate(tris)
    col_a = np.concatenate(colores).astype(int)
    orden = np.argsort(-np.concatenate(prof))       # de atrás hacia adelante (z hacia la cámara es menor)
    # Encuadre según lo que ocupa en pantalla (no la esfera 3D: un asta alta dejaba la figura diminuta).
    xy = tris_a[..., :2].copy()
    xy[..., 1] *= -1                                 # y hacia arriba
    lo2 = xy.reshape(-1, 2).min(axis=0)
    hi2 = xy.reshape(-1, 2).max(axis=0)
    escala = size * 0.92 / float(max((hi2 - lo2).max(), radio * 1e-3))
    xy = (xy - (lo2 + hi2) / 2) * escala + size / 2
    qp = QPainter(img)
    qp.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    qp.setPen(Qt.PenStyle.NoPen)
    for i in orden:
        r_, g_, b_ = col_a[i]
        qp.setBrush(QColor(int(r_), int(g_), int(b_)))
        qp.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy[i]]))
    qp.end()
    return img


def render_image(rgba: np.ndarray, size: int = 192) -> QImage:
    h, w = rgba.shape[:2]
    q = QImage(np.ascontiguousarray(rgba).data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
    return q.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def thumbnail(index, path: str, size: int = 192) -> QImage | None:
    """Miniatura de un .whm, .rsh, .rtx o .wtp del índice; None si el tipo no tiene."""
    from dawn_tool.art.dxt import decode
    from dawn_tool.formats.rsh import read_texture
    p = path.lower()
    if p.endswith(".whm"):
        from dawn_tool.art.model import load_model
        return render_model(load_model(index, path), size)
    if p.endswith((".rsh", ".rtx")):
        return render_image(decode(read_texture(index.read(path), path)), size)
    if p.endswith(".wtp"):
        from dawn_tool.art.teamcolour import read_wtp
        w = read_wtp(index.read(path), path)
        if w.image is not None:
            return render_image(w.image, size)
        if w.masks:  # sin imagen: las máscaras de las capas 0 a 2 como RGB
            capas = [w.masks.get(i, np.zeros((w.height, w.width), np.uint8)) for i in range(3)]
            rgba = np.dstack(capas + [np.full((w.height, w.width), 255, np.uint8)])
            return render_image(rgba, size)
    return None
