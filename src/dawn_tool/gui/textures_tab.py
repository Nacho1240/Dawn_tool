"""Pestaña «Texturas» (herramienta 2a): qué texturas pide cada modelo y si existen."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.art.textures import TextureReport, check_models, explain

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_COLOR = {"ok": "#2e7d32", "incrustada": "#546e7a", "falta": "#c62828", "otra_extension": "#ef6c00"}
_TEXTO = {"ok": "bien", "incrustada": "incrustada", "falta": "falta", "otra_extension": "otra extensión"}


def _ro(v: object, color: str | None = None) -> QTableWidgetItem:
    it = QTableWidgetItem(str(v))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if color:
        it.setForeground(QColor(color))
    return it


class TexturesTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.rep: TextureReport | None = None
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        self.btn = QPushButton("Revisar todos los modelos")
        self.btn.clicked.connect(self._revisar)
        h.addWidget(self.btn)
        self.chk = QCheckBox("Solo problemas")
        self.chk.setChecked(True)
        self.chk.toggled.connect(lambda _b: self._mostrar())
        h.addWidget(self.chk)
        self.txt = QLineEdit()
        self.txt.setPlaceholderText("Filtrar por modelo o textura")
        self.txt.textChanged.connect(lambda _t: self._mostrar())
        h.addWidget(self.txt, 1)
        v.addLayout(h)
        self.lbl = QLabel("Revisa las texturas .rsh que pide cada modelo .whm del mod, sus requeridos y el juego base.")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Modelo", "Textura", "Estado", "Causa y qué hacer"])
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        self.tbl.setWordWrap(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.cellDoubleClicked.connect(lambda r, _c: self.win.ir_a(self.tbl.item(r, 0).text()))
        v.addWidget(self.tbl, 1)

    def cargar(self) -> None:
        self.rep = None
        self.tbl.setRowCount(0)

    def _revisar(self) -> None:
        if not self.win.index:
            return
        idx = self.win.index
        self.btn.setEnabled(False)

        def fin(rep: TextureReport) -> None:
            self.btn.setEnabled(True)
            self.rep = rep
            self._mostrar()

        self.win._correr(lambda p: check_models(idx, progress=p), fin, "Revisando texturas…")

    def _mostrar(self) -> None:
        rep = self.rep
        if rep is None:
            return
        f = self.txt.text().strip().lower().replace("\\", "/")
        filas = [r for r in rep.refs if (r.problem or not self.chk.isChecked())
                 and (not f or f in r.model or f in r.expected)]
        self.tbl.setRowCount(len(filas))
        for row, r in enumerate(filas):
            c = _COLOR[r.status]
            for col, val in enumerate([r.model, r.name, _TEXTO[r.status], explain(r)]):
                self.tbl.setItem(row, col, _ro(val, c if col == 2 else None))
        self.tbl.resizeColumnToContents(0)
        self.tbl.resizeColumnToContents(1)
        self.tbl.resizeRowsToContents()
        modelos = len({r.model for r in rep.problems})
        err = f" {len(rep.errors)} modelos no se pudieron leer (dañados)." if rep.errors else ""
        self.lbl.setText(f"{rep.models} modelos, {len(rep.refs)} texturas: {len(rep.problems)} con problemas en "
                         f"{modelos} modelos ({rep.seconds:.0f} s).{err} Doble clic para ver el modelo.")
