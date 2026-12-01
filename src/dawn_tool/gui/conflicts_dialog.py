"""Diálogo «Conflictos con otro mod» (herramienta 10)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from dawn_tool.diff import conflicts as c
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import list_modules, resolve

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

MAX_FILAS = 3000
_COLOR = {"conflicto": "#c62828", "solo A": "#1565c0", "solo B": "#6a1b9a", "los dos": "#2e7d32"}


def _fmt(x: object) -> str:
    if x is None:
        return "—"
    return f"{x:.6g}" if isinstance(x, float) else str(x)


class ConflictsDialog(QDialog):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.rep: c.ConflictReport | None = None
        idx = win.index
        self.setWindowTitle("Conflictos con otro mod")
        self.resize(1100, 700)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Compara el mod abierto (A) con otro mod instalado (B): qué archivos traen los dos y, en los RGD, qué "
            "campos cambió cada uno respecto a su ancestro común (un módulo que comparten o el juego base). Lo que "
            "cambió uno solo se puede juntar; lo que cambiaron los dos con valores distintos es un conflicto."))
        h = QHBoxLayout()
        h.addWidget(QLabel(f"A: <b>{idx.resolved.name}</b>   B:"))
        self.cmb = QComboBox()
        self.cmb.setMinimumWidth(320)
        propios = {m.name.lower() for m in idx.resolved.modules}
        for m in list_modules(idx.resolved.game_dir):
            if m.name.lower() in c.GAME_MODULES or m.name.lower() == idx.resolved.name.lower():
                continue
            nota = " (lo requiere A)" if m.name.lower() in propios else ""
            self.cmb.addItem(f"{m.name}{nota}", m.name)
        h.addWidget(self.cmb, 1)
        self.btn = QPushButton("Comparar")
        self.btn.clicked.connect(self._comparar)
        h.addWidget(self.btn)
        lay.addLayout(h)
        self.lbl = QLabel("" if self.cmb.count() else "No hay otros mods instalados para comparar.")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Archivo o campo", "Tipo", "Juego o ancestro", "A", "B"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.tree, 1)

    def _comparar(self) -> None:
        otro = self.cmb.currentData()
        if not otro:
            return
        a, dic = self.win.index, self.win.dic
        label = dic.label if dic is not None else None
        self.btn.setEnabled(False)

        def trabajo(p):
            b = Index.build(resolve(a.resolved.game_dir, otro))
            try:
                return c.detect(a, b, label=label, progress=p)
            finally:
                b.close()

        def fin(rep) -> None:
            self.btn.setEnabled(True)
            self.rep = rep
            self._mostrar()

        self.win._correr(trabajo, fin, f"Comparando con {otro}…")

    def _mostrar(self) -> None:
        rep = self.rep
        self.tree.clear()
        if rep is None:
            return
        self.lbl.setText(rep.summary())
        rgd = rep.by_kind(c.RGD)
        grupos = [
            ("RGD con campos en conflicto", [f for f in rgd if f.conflicts]),
            ("RGD que se pueden juntar (cada campo lo cambió uno solo, o los dos igual)",
             [f for f in rgd if not f.conflicts]),
            ("Otros archivos distintos (uno pisa al otro)", rep.by_kind(c.OTRO)),
        ]
        for titulo, fs in grupos:
            raiz = QTreeWidgetItem(self.tree, [f"{titulo} ({len(fs)})", "", "", "", ""])
            for f in fs[:MAX_FILAS]:
                it = QTreeWidgetItem(raiz, [f.path, f"{len(f.conflicts)} en conflicto" if f.fields else "",
                                            "", f.module_a, f.module_b])
                if f.error:
                    it.setToolTip(0, f.error)
                for x in f.fields[:300]:
                    hijo = QTreeWidgetItem(it, [x.field, x.kind, _fmt(x.base), _fmt(x.a), _fmt(x.b)])
                    hijo.setForeground(1, QColor(_COLOR.get(x.kind, "#000000")))
            if len(fs) > MAX_FILAS:
                QTreeWidgetItem(raiz, [f"… y {len(fs) - MAX_FILAS} más", "", "", "", ""])
            raiz.setExpanded(bool(fs) and len(fs) <= 50)
