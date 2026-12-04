"""Página «Historial de cambios» (etapa 10, parte 3): todo lo que escribió Dawn Tool, con deshacer a mano."""

from __future__ import annotations

import html
import os
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from dawn_tool.gui import changes
from dawn_tool.safety.transaction import ESTADO_APLICADA, Transaction, list_transactions

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow


def _ro(v: object) -> QTableWidgetItem:
    it = QTableWidgetItem(str(v))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


class HistoryPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.txs: list[Transaction] = []
        self._todas: list[Transaction] = []
        v = QVBoxLayout(self)
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        h = QHBoxLayout()
        self.chk_deshechos = QCheckBox("Mostrar también los deshechos")
        self.chk_deshechos.toggled.connect(lambda _x: self.cargar())
        self.chk_todos = QCheckBox("De todos los mods")
        self.chk_todos.setToolTip("Sin marcar, solo los cambios que tocaron el mod abierto (su parche o su carpeta)")
        self.chk_todos.toggled.connect(lambda _x: self.cargar())
        self.btn_deshacer = QPushButton("Deshacer este cambio…")
        self.btn_deshacer.setToolTip("Devuelve los archivos a como estaban antes del cambio, desde su respaldo. "
                                     "Si después hubo cambios que tocaron los mismos archivos, se deshacen también")
        self.btn_deshacer.setEnabled(False)
        self.btn_deshacer.clicked.connect(self._deshacer)
        self.btn_carpeta = QPushButton("Abrir la carpeta del respaldo")
        self.btn_carpeta.setEnabled(False)
        self.btn_carpeta.clicked.connect(self._carpeta)
        for w in (self.chk_deshechos, self.chk_todos):
            h.addWidget(w)
        h.addStretch(1)
        h.addWidget(self.btn_deshacer)
        h.addWidget(self.btn_carpeta)
        v.addLayout(h)
        split = QSplitter(Qt.Orientation.Vertical)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Fecha", "Cambio", "Estado", "Archivos"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl.currentCellChanged.connect(lambda r, _c, _r2, _c2: self._detalle(r))
        split.addWidget(self.tbl)
        self.txt = QTextBrowser()
        split.addWidget(self.txt)
        split.setSizes([380, 220])
        v.addWidget(split, 1)

    def showEvent(self, ev) -> None:  # noqa: N802
        self.cargar()
        super().showEvent(ev)

    def cargar(self) -> None:
        self._todas = list_transactions()
        idx = None if self.chk_todos.isChecked() else self.win.index
        txs = changes.del_mod(idx, self._todas)
        if not self.chk_deshechos.isChecked():
            txs = [t for t in txs if t.status == ESTADO_APLICADA]
        self.txs = txs
        if self.win.index is None or self.chk_todos.isChecked():
            donde = "de todos los mods"
        else:
            donde = f"de <b>{html.escape(self.win.index.resolved.name)}</b>"
        self.lbl.setText(f"{len(txs)} cambios {donde}, el más nuevo arriba. Cada uno guarda un respaldo de los "
                         "archivos que tocó. Las recetas del parche son parte del cambio: al deshacerlo, su receta "
                         "también se quita.")
        self.tbl.setRowCount(len(txs))
        for row, t in enumerate(txs):
            for col, val in enumerate([t.created[:19].replace("T", " "), t.description, t.status, len(t.files)]):
                it = _ro(val)
                if t.status != ESTADO_APLICADA:
                    it.setForeground(QColor("#78909c"))
                self.tbl.setItem(row, col, it)
        self.tbl.resizeColumnToContents(0)
        self.tbl.resizeColumnToContents(2)
        self._detalle(self.tbl.currentRow())

    def _actual(self) -> Transaction | None:
        r = self.tbl.currentRow()
        return self.txs[r] if 0 <= r < len(self.txs) else None

    def _detalle(self, _row: int) -> None:
        t = self._actual()
        self.btn_deshacer.setEnabled(t is not None and t.status == ESTADO_APLICADA)
        self.btn_carpeta.setEnabled(t is not None)
        if t is None:
            self.txt.clear()
            return
        e = html.escape
        partes = [f"<h3>{e(t.description)}</h3>",
                  f"<p>{e(t.created[:19].replace('T', ' '))} · estado «{e(t.status)}» · en {e(str(t.root))}</p>"]
        if t.status == ESTADO_APLICADA:
            otros = changes.cadena(t, self._todas)[:-1]
            if otros:
                partes.append("<p style='color:#ef6c00'>Después hubo cambios que tocaron los mismos archivos; "
                              "deshacer este también deshace: "
                              + "; ".join(e(o.description) for o in otros) + ".</p>")
        partes.append("<p><b>Archivos:</b></p><ul>"
                      + "".join(f"<li>{e(f.rel)}{'' if f.existed else ' (nuevo)'}</li>" for f in t.files[:200])
                      + ("<li>…</li>" if len(t.files) > 200 else "") + "</ul>")
        self.txt.setHtml("".join(partes))

    def _deshacer(self) -> None:
        t = self._actual()
        if t is None:
            return
        if changes.deshacer(self, changes.cadena(t, self._todas)):
            self.win.despues_de_deshacer()   # vuelve a abrir el mod y, al terminar, refresca esta página
        else:
            self.cargar()

    def _carpeta(self) -> None:
        t = self._actual()
        if t is not None and t.backup_dir.is_dir():
            os.startfile(t.backup_dir)  # type: ignore[attr-defined]  # solo Windows


__all__ = ["HistoryPage"]
