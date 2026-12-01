"""Diálogo «Archivos dañados»: los que el juego no puede leer, con la opción de eliminarlos (con respaldo y
deshacer)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout,
)

from dawn_tool.check import damaged as dm

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_DATO = Qt.ItemDataRole.UserRole


class DamagedDialog(QDialog):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.items: list[dm.Damaged] = []
        self.game = win.index.resolved.game_dir if win.index is not None else None   # el índice se rehace al aplicar
        self.setWindowTitle("Archivos dañados")
        self.resize(1100, 600)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Archivos del mod (modelos, texturas, eventos, sonidos, RGD…) que no se pueden leer. El juego seguramente "
            "no los carga o falla en silencio. Los que están sueltos en una carpeta se pueden eliminar: se guarda un "
            "respaldo y se puede deshacer. Al eliminar uno, el juego usa la versión siguiente de esa ruta si existe."))
        h = QHBoxLayout()
        self.btn = QPushButton("Revisar el mod")
        self.btn.clicked.connect(self._revisar)
        h.addWidget(self.btn)
        self.chk_juego = QCheckBox("Incluir el juego base")
        h.addWidget(self.chk_juego)
        h.addStretch(1)
        lay.addLayout(h)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Archivo", "Módulo", "Problema", "Si se elimina"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.win.ir_a(it.data(0, _DATO).path)
                                            if it.data(0, _DATO) else None)
        lay.addWidget(self.tree, 1)
        h = QHBoxLayout()
        self.btn_marcar = QPushButton("Marcar todos los que se pueden eliminar")
        self.btn_marcar.clicked.connect(lambda: self._marcar(True))
        h.addWidget(self.btn_marcar)
        h.addStretch(1)
        self.btn_eliminar = QPushButton("Eliminar los marcados…")
        self.btn_eliminar.clicked.connect(self._eliminar)
        h.addWidget(self.btn_eliminar)
        self.btn_deshacer = QPushButton("Deshacer la última eliminación…")
        self.btn_deshacer.clicked.connect(self._deshacer)
        h.addWidget(self.btn_deshacer)
        lay.addLayout(h)
        self._botones()

    def _botones(self) -> None:
        self.btn_eliminar.setEnabled(any(d.removable for d in self.items))
        self.btn_marcar.setEnabled(any(d.removable for d in self.items))
        self.btn_deshacer.setEnabled(self._ultima() is not None)

    def _revisar(self) -> None:
        idx = self.win.index
        if idx is None:
            return
        from dawn_tool.index.cache import DerivedCache
        from dawn_tool.patch import base_of
        cache = DerivedCache.for_mod(base_of(idx.resolved.name) or idx.resolved.name)
        juego = self.chk_juego.isChecked()
        self.btn.setEnabled(False)
        self.win._correr(lambda p: dm.scan(idx, cache, p, include_game=juego), self._listo,
                         "Revisando archivos…")

    def _listo(self, items) -> None:
        self.btn.setEnabled(True)
        self.items = items
        self.tree.clear()
        vacios = sum(1 for d in items if d.error.startswith("archivo vacío"))
        self.lbl.setText(f"{len(items)} archivos dañados ({vacios} vacíos), "
                         f"{sum(1 for d in items if d.removable)} se pueden eliminar." if items
                         else "No hay archivos dañados.")
        for d in items:
            queda = (f"usa la de {d.fallback}" if d.fallback else "queda sin ese archivo") if d.removable \
                else "dentro de un .sga: no se puede"
            it = QTreeWidgetItem(self.tree, [d.path, d.module, d.error, queda])
            it.setData(0, _DATO, d)
            it.setToolTip(2, d.error)
            if d.removable:
                it.setCheckState(0, Qt.CheckState.Unchecked)
        self._botones()

    def _marcar(self, on: bool) -> None:
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.data(0, _DATO).removable:
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def marcados(self) -> list[dm.Damaged]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            d = it.data(0, _DATO)
            if d.removable and it.checkState(0) == Qt.CheckState.Checked:
                out.append(d)
        return out

    def _eliminar(self) -> None:
        sel = self.marcados()
        if not sel:
            QMessageBox.information(self, "Dawn Tool", "Marca los archivos que quieres eliminar.")
            return
        from dawn_tool.gui.patch_tab import confirmar, preview_lines
        try:
            plan = dm.plan_delete(self.win.index, sel)
            lineas = preview_lines(plan)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        texto = (f"Se eliminan {len(sel)} archivos de la carpeta del mod. Es lo único de Dawn Tool que escribe fuera "
                 "del mod de parches: se guarda un respaldo y se puede deshacer desde este diálogo.")
        if confirmar(self, "Eliminar archivos dañados", texto, lineas):
            self.win.aplicar(plan)
            self.items = [d for d in self.items if d not in sel]
            self.tree.clear()
            self.lbl.setText(f"Eliminados {len(sel)}. Vuelve a revisar para ver el estado actual.")
            self._botones()

    def _ultima(self):
        from dawn_tool.safety.transaction import ESTADO_APLICADA, list_transactions
        if self.game is None:
            return None
        import os

        def norm(p) -> str:
            return os.path.normcase(os.path.abspath(str(p)))

        game = norm(self.game)
        return next((t for t in sorted(list_transactions(), key=lambda t: t.created_ns, reverse=True)
                     if t.status == ESTADO_APLICADA and t.description.startswith(dm.DESCRIPCION)
                     and norm(t.root) == game), None)

    def _deshacer(self) -> None:
        t = self._ultima()
        if t is None:
            return
        r = QMessageBox.question(self, "Dawn Tool", f"¿Deshacer «{t.description}»? Los archivos vuelven a su lugar.")
        if r != QMessageBox.StandardButton.Yes:
            return
        try:
            t.undo()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        self.win.recargar()
        self._botones()
