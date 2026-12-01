"""Visor 3D estático (herramienta 2b): malla y UV con su textura, rotar y hacer zoom.

OpenGL de función fija con PyOpenGL: simple y suficiente para un visor sin
animaciones. Las piezas sin textura se ven con cuadros magenta. La pestaña
«UV» dibuja la textura de la pieza elegida con sus triángulos encima.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QSplitter, QTabWidget, QVBoxLayout,
    QWidget,
)

from dawn_tool.art.model import Model, Part


def qimage(img: np.ndarray) -> QImage:
    h, w = img.shape[:2]
    return QImage(img.tobytes(), w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


class GLView(QOpenGLWidget):
    def __init__(self, model: Model) -> None:
        super().__init__()
        self.model = model
        self.visible = [True] * len(model.parts)
        lo, hi = model.bounds()
        self.center = (lo + hi) / 2
        self.radius = float(max(np.linalg.norm(hi - lo) / 2, 1e-3))
        self.yaw, self.pitch, self.dist = 30.0, 15.0, 2.6
        self._tex: list[int] = []
        self._last = None
        self.setMinimumSize(480, 400)

    # ------------------------------------------------------------ OpenGL
    def initializeGL(self) -> None:
        from OpenGL import GL as gl
        gl.glClearColor(0.16, 0.17, 0.19, 1)
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_TEXTURE_2D)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glAlphaFunc(gl.GL_GREATER, 0.1)
        gl.glEnable(gl.GL_ALPHA_TEST)
        ids = gl.glGenTextures(len(self.model.parts)) if self.model.parts else []
        ids = [int(ids)] if np.ndim(ids) == 0 and self.model.parts else [int(i) for i in np.atleast_1d(ids)]
        for tid, p in zip(ids, self.model.parts):
            gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
            nearest = not p.textured
            filt = gl.GL_NEAREST if nearest else gl.GL_LINEAR
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, filt)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, filt)
            h, w = p.image.shape[:2]
            gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA, w, h, 0, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE,
                            np.ascontiguousarray(p.image))
        self._tex = ids

    def reload_textures(self) -> None:
        """Vuelve a subir las imágenes de las piezas (después de cambiar el color de equipo)."""
        if not self._tex:
            return
        from OpenGL import GL as gl
        self.makeCurrent()
        for tid, p in zip(self._tex, self.model.parts):
            gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
            h, w = p.image.shape[:2]
            gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA, w, h, 0, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE,
                            np.ascontiguousarray(p.image))
        self.doneCurrent()
        self.update()

    def resizeGL(self, w: int, h: int) -> None:
        from OpenGL import GL as gl
        gl.glViewport(0, 0, w, max(h, 1))

    def paintGL(self) -> None:
        from OpenGL import GL as gl
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        gl.glMatrixMode(gl.GL_PROJECTION)
        gl.glLoadIdentity()
        aspect = self.width() / max(self.height(), 1)
        near = self.radius * 0.05
        top = near * math.tan(math.radians(25))
        gl.glFrustum(-top * aspect, top * aspect, -top, top, near, self.radius * 20)
        gl.glMatrixMode(gl.GL_MODELVIEW)
        gl.glLoadIdentity()
        gl.glTranslatef(0, 0, -self.radius * self.dist)
        gl.glRotatef(self.pitch, 1, 0, 0)
        gl.glRotatef(self.yaw, 0, 1, 0)
        gl.glScalef(1, 1, -1)  # DirectX (mano izquierda) → OpenGL
        gl.glTranslatef(*(-self.center))
        gl.glEnableClientState(gl.GL_VERTEX_ARRAY)
        gl.glEnableClientState(gl.GL_TEXTURE_COORD_ARRAY)
        for tid, p, vis in zip(self._tex, self.model.parts, self.visible):
            if not vis:
                continue
            gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
            gl.glVertexPointer(3, gl.GL_FLOAT, 0, np.ascontiguousarray(p.positions))
            uv = p.uvs if p.textured else p.uvs * 4
            gl.glTexCoordPointer(2, gl.GL_FLOAT, 0, np.ascontiguousarray(uv, np.float32))
            gl.glDrawElements(gl.GL_TRIANGLES, p.triangles.size, gl.GL_UNSIGNED_INT, np.ascontiguousarray(p.triangles))
        gl.glDisableClientState(gl.GL_VERTEX_ARRAY)
        gl.glDisableClientState(gl.GL_TEXTURE_COORD_ARRAY)

    # ------------------------------------------------------------ ratón
    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._last = e.position()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._last is None:
            return
        d = e.position() - self._last
        self._last = e.position()
        self.yaw += d.x() * 0.5
        self.pitch = max(-89.0, min(89.0, self.pitch + d.y() * 0.5))
        self.update()

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.dist = max(0.3, min(20.0, self.dist * (0.9 if e.angleDelta().y() > 0 else 1.1)))
        self.update()


class UVView(QWidget):
    """Textura de una pieza con sus triángulos UV encima."""

    def __init__(self) -> None:
        super().__init__()
        self.part: Part | None = None
        self.img: QImage | None = None
        self.setMinimumSize(400, 400)

    def set_part(self, p: Part | None) -> None:
        self.part = p
        self.img = qimage(p.image) if p is not None else None
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.fillRect(self.rect(), QColor("#2b2d31"))
        if self.part is None or self.img is None:
            qp.setPen(QColor("white"))
            qp.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Elige una pieza")
            return
        s = min(self.width(), self.height()) - 20
        ox, oy = (self.width() - s) / 2, (self.height() - s) / 2
        qp.drawImage(QPointF(ox, oy), self.img.scaled(s, s))
        qp.setPen(QPen(QColor(0, 255, 120, 180), 1))
        uv = self.part.uvs
        for tri in self.part.triangles[:20000]:
            pts = [QPointF(ox + float(uv[i, 0]) * s, oy + float(uv[i, 1]) * s) for i in tri]
            qp.drawPolygon(QPolygonF(pts))
        qp.end()


class ViewerDialog(QDialog):
    def __init__(self, model: Model, parent=None, index=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Visor 3D — {model.path}")
        self.resize(1200, 760)
        self.model = model
        self.index = index
        split = QSplitter()
        izq = QWidget()
        iv = QVBoxLayout(izq)
        n_sin = sum(1 for p in model.parts if not p.textured)
        iv.addWidget(QLabel(f"{len(model.parts)} piezas, {sum(len(p.triangles) for p in model.parts)} triángulos"
                            + (f"; {n_sin} sin textura (cuadros)" if n_sin else "")))
        self.lst = QListWidget()
        for p in model.parts:
            it = QListWidgetItem(f"{p.mesh} — {p.texture_source}")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            if not p.textured:
                it.setForeground(QColor("#c62828"))
            self.lst.addItem(it)
        self.lst.itemChanged.connect(self._visibles)
        self.lst.currentRowChanged.connect(lambda r: self.uv.set_part(model.parts[r] if r >= 0 else None))
        iv.addWidget(self.lst, 1)
        self.cmb_tc = QComboBox()
        self.cmb_tc.addItem("Sin color de equipo (textura original)", None)
        n_wtp = sum(1 for p in model.parts if p.wtp)
        if index is not None and n_wtp:
            from dawn_tool.art.teamcolour import schemes
            from dawn_tool.attrib.unit import race_of
            raza = race_of(model.path)
            todos = schemes(index)
            # primero los de la raza del modelo (la carpeta del esquema suele ser '<raza>_race' o parecida)
            propios = [s for s in todos if raza and raza.rstrip("s") in s.split("/")[2]]
            for s in propios + [s for s in todos if s not in propios]:
                self.cmb_tc.addItem(s.removeprefix("art/team_colours/").removesuffix(".teamcolour"), s)
        self.cmb_tc.setEnabled(self.cmb_tc.count() > 1)
        self.cmb_tc.currentIndexChanged.connect(lambda _i: self._color_equipo())
        iv.addWidget(QLabel(f"Color de equipo ({n_wtp} piezas con .wtp; aproximado):"))
        iv.addWidget(self.cmb_tc)
        for w in model.warnings[:8]:
            lbl = QLabel(w)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color:#ef6c00")
            iv.addWidget(lbl)
        iv.addWidget(QLabel("Arrastra para rotar, rueda para acercar."))
        split.addWidget(izq)
        tabs = QTabWidget()
        self.gl = GLView(model)
        self.uv = UVView()
        tabs.addTab(self.gl, "3D")
        tabs.addTab(self.uv, "UV")
        split.addWidget(tabs)
        split.setSizes([340, 860])
        QHBoxLayout(self).addWidget(split)

    def _color_equipo(self) -> None:
        from dawn_tool.art.model import apply_team_colour
        from dawn_tool.art.teamcolour import parse_teamcolour
        path = self.cmb_tc.currentData()
        tc = None
        if path:
            tc = parse_teamcolour(self.index.read(path).decode("latin-1"), path)
        apply_team_colour(self.model, self.index, tc)
        self.gl.reload_textures()
        r = self.lst.currentRow()
        self.uv.set_part(self.model.parts[r] if r >= 0 else None)

    def _visibles(self, _it) -> None:
        self.gl.visible = [self.lst.item(i).checkState() == Qt.CheckState.Checked for i in range(self.lst.count())]
        self.gl.update()
