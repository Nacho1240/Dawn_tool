"""Diálogo «Diccionario de campos» (M2): cobertura, nombres aprendidos y probar un nombre a mano."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.coverage import MANUAL_FILE, Coverage, analyze, save_names, try_name
from dawn_tool.patch import base_of

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow


def _ro(v: object) -> QTableWidgetItem:
    it = QTableWidgetItem(str(v))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


class DictionaryDialog(QDialog):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.cov: Coverage | None = None
        self.setWindowTitle("Diccionario de campos de RGD")
        self.resize(980, 620)
        v = QVBoxLayout(self)
        self.lbl = QLabel("Recorriendo los RGD del mod… (la primera vez tarda; después sale de la caché)")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Hash", "Apariciones", "Dónde aparece", "Archivo de ejemplo"])
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        self.tbl.cellDoubleClicked.connect(lambda r, _c: self.win.ir_a(self.tbl.item(r, 3).text()))
        v.addWidget(self.tbl, 1)
        h = QHBoxLayout()
        h.addWidget(QLabel("Probar un nombre:"))
        self.txt = QLineEdit()
        self.txt.setPlaceholderText("por ejemplo area_effect_filter: si su hash es uno de los que faltan, se guarda")
        self.txt.returnPressed.connect(self._probar)
        h.addWidget(self.txt, 1)
        b = QPushButton("Probar")
        b.clicked.connect(self._probar)
        h.addWidget(b)
        v.addLayout(h)
        self.lbl_probar = QLabel()
        v.addWidget(self.lbl_probar)

        idx, dic = win.index, win.dic
        cache = DerivedCache.for_mod(base_of(idx.resolved.name) or idx.resolved.name)

        def trabajo(p):
            cov = analyze(idx, dic, cache, progress=p)
            cache.save()
            if cov.learned:
                save_names(cov.learned)
            return cov

        win._correr(trabajo, self._listo, "Analizando el diccionario…")

    def _listo(self, cov: Coverage) -> None:
        self.cov = cov
        dic = self.win.dic
        for h, n in cov.learned.items():  # que se vean ya, sin reabrir el mod
            dic.add_hash(h, n)
        aprend = ", ".join(sorted(cov.learned.values())[:12]) + ("…" if len(cov.learned) > 12 else "")
        self.lbl.setText(
            f"{cov.files} RGD, {cov.hashes} campos distintos: {cov.named} con nombre ({cov.percent:.1f} %). "
            f"Apariciones sin nombre: {cov.unnamed_occurrences:,} de {cov.occurrences:,} "
            f"({100 * cov.unnamed_occurrences / max(cov.occurrences, 1):.2f} %). "
            + (f"Aprendidos ahora: {len(cov.learned)} ({aprend}); se guardaron y se usan desde ya. " if cov.learned
               else "")
            + "Abajo, los que faltan: doble clic abre el archivo de ejemplo.")
        self._tabla()

    def _tabla(self) -> None:
        cov = self.cov
        self.tbl.setRowCount(len(cov.unknown))
        for row, u in enumerate(cov.unknown):
            for col, val in enumerate([f"0x{u.hash:08x}", f"{u.count:,}", u.context, u.file]):
                self.tbl.setItem(row, col, _ro(val))
        self.tbl.resizeColumnToContents(0)
        self.tbl.resizeColumnToContents(1)

    def _probar(self) -> None:
        if self.cov is None:
            return
        try:
            h, sirve = try_name(self.txt.text(), self.cov.unknown_hashes)
        except ValueError as e:
            self.lbl_probar.setText(str(e))
            return
        nombre = self.txt.text().strip()
        if not sirve:
            conocido = self.win.dic.name_of(h)
            self.lbl_probar.setText(f"«{nombre}» da 0x{h:08x}, que no está entre los que faltan"
                                    + (f" (ya es el nombre de un campo conocido: {conocido})." if conocido else "."))
            return
        save_names({h: nombre}, MANUAL_FILE)
        self.win.dic.add_hash(h, nombre)
        self.cov.unknown = [u for u in self.cov.unknown if u.hash != h]
        self.cov.named += 1
        self._tabla()
        self.lbl_probar.setText(f"Correcto: 0x{h:08x} es «{nombre}». Guardado en {MANUAL_FILE}.")
        self.txt.clear()
