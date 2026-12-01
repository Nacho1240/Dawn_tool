"""Pestaña «Traducción» (asistente de traducción, herramienta 12)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.patch import PatchMod
from dawn_tool.texts import translate as tr_

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_COLOR = {tr_.SIN_TRADUCIR: "#c62828", tr_.CAMBIO: "#ef6c00", tr_.TRADUCIDO: "#2e7d32"}
_PEND = QColor("#fff3cd")
_TODOS = "todos"


class TranslateTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.tr: tr_.Translation | None = None
        self.edits: dict[tuple[str, int], str] = {}
        self._llenando = False
        v = QVBoxLayout(self)

        h = QHBoxLayout()
        h.addWidget(QLabel("Traducir desde:"))
        self.cmb_lang = QComboBox()
        self.cmb_lang.currentIndexChanged.connect(lambda _i: self._cargar_idioma())
        h.addWidget(self.cmb_lang)
        h.addWidget(QLabel("Archivo:"))
        self.cmb_file = QComboBox()
        self.cmb_file.setMinimumWidth(320)
        self.cmb_file.currentIndexChanged.connect(lambda _i: self._mostrar())
        h.addWidget(self.cmb_file, 1)
        h.addWidget(QLabel("Mostrar:"))
        self.cmb_estado = QComboBox()
        self.cmb_estado.addItems([tr_.SIN_TRADUCIR, tr_.CAMBIO, tr_.TRADUCIDO, _TODOS])
        self.cmb_estado.currentIndexChanged.connect(lambda _i: self._mostrar())
        h.addWidget(self.cmb_estado)
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("Filtrar por ID o texto")
        self.txt_filtro.textChanged.connect(lambda _t: self._filtrar())
        h.addWidget(self.txt_filtro, 1)
        v.addLayout(h)

        self.lbl = QLabel("Abre el mod para traducir sus textos.")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["ID", "Original", "Traducción (doble clic para editar)", "Estado",
                                            "Sugerencia"])
        for c in (1, 2):
            self.tbl.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.itemChanged.connect(self._editado)
        self.tbl.currentCellChanged.connect(lambda r, _c, _pr, _pc: self._detalle(r))
        v.addWidget(self.tbl, 1)
        self.lbl_det = QLabel()
        self.lbl_det.setWordWrap(True)
        self.lbl_det.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.lbl_det)

        hb = QHBoxLayout()
        b = QPushButton("Usar las sugerencias de este archivo")
        b.setToolTip("Rellena los textos sin traducir con la traducción de otro ID que tiene el mismo texto original")
        b.clicked.connect(self._sugerencias)
        hb.addWidget(b)
        self.btn_guardar = QPushButton("Vista previa y guardar en el parche…")
        self.btn_guardar.clicked.connect(lambda: self._guardar())
        hb.addWidget(self.btn_guardar)
        b = QPushButton("Guardar todos los archivos en el parche…")
        b.setToolTip("Copia al parche la traducción de todos los archivos (también la que hoy está solo en la "
                     "carpeta del mod), para que sobreviva a una actualización del mod")
        b.clicked.connect(lambda: self._guardar(todos=True))
        hb.addWidget(b)
        b = QPushButton("Descartar cambios")
        b.clicked.connect(self._descartar)
        hb.addWidget(b)
        hb.addStretch(1)
        v.addLayout(hb)

    # ---------------------------------------------------------------- carga

    def cargar(self) -> None:
        self.edits.clear()
        self.tr = None
        idx = self.win.index
        self.cmb_lang.blockSignals(True)
        self.cmb_lang.clear()
        if idx is not None:
            for lang in tr_.source_languages(idx.resolved):
                self.cmb_lang.addItem(lang, lang)
            i = self.cmb_lang.findData("english")
            self.cmb_lang.setCurrentIndex(max(i, 0))
        self.cmb_lang.blockSignals(False)
        if idx is not None and self.cmb_lang.count() == 0:
            self.lbl.setText(f"El mod no trae textos en otro idioma que «{idx.resolved.language}»: no hay nada "
                             "que traducir.")
            self.tbl.setRowCount(0)
            return
        self._cargar_idioma()

    def _cargar_idioma(self) -> None:
        idx = self.win.index
        lang = self.cmb_lang.currentData()
        if idx is None or not lang:
            return
        try:
            self.tr = tr_.load(idx.resolved, PatchMod.for_index(idx), lang)
        except Exception as e:
            self.lbl.setText(f"No se pudieron leer los textos: {e}")
            return
        self.cmb_file.blockSignals(True)
        self.cmb_file.clear()
        for p in self.tr.pairs:
            self.cmb_file.addItem(f"{p.name} — {p.count(tr_.SIN_TRADUCIR)} sin traducir, "
                                  f"{p.count(tr_.CAMBIO)} con el original cambiado", p.name)
        self.cmb_file.blockSignals(False)
        self._mostrar()

    def _pair(self) -> tr_.FilePair | None:
        return self.tr.pair(self.cmb_file.currentData() or "") if self.tr else None

    # ---------------------------------------------------------------- tabla

    def _mostrar(self) -> None:
        p = self._pair()
        if p is None:
            self.tbl.setRowCount(0)
            return
        estado = self.cmb_estado.currentText()
        filas = [r for r in p.rows if estado == _TODOS or r.state == estado
                 or (p.name, r.id) in self.edits]
        self._llenando = True
        self.tbl.setRowCount(len(filas))
        for row, r in enumerate(filas):
            pend = self.edits.get((p.name, r.id))
            vals = [str(r.id), r.source, pend if pend is not None else (r.target if r.target is not None else ""),
                    r.state, r.suggestion or ""]
            for col, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if col != 2:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if pend is not None:
                    it.setBackground(_PEND)
                if col == 3:
                    it.setForeground(QColor(_COLOR[r.state]))
                it.setData(Qt.ItemDataRole.UserRole, r)
                self.tbl.setItem(row, col, it)
        self.tbl.resizeColumnToContents(0)
        self.tbl.resizeColumnToContents(3)
        self._llenando = False
        self._filtrar()
        dest = p.target_path
        donde = ("todavía no hay traducción de este archivo" if dest is None else
                 "la traducción que se usa está en el parche" if "DawnTool_" in str(dest) else
                 f"la traducción que se usa está en la carpeta del mod ({dest.parent}); guárdala en el parche para "
                 "que sobreviva a una actualización")
        n = len(self.edits)
        self.lbl.setText(f"{p.name} ({p.module}, {self.tr.source_lang} → {self.tr.target_lang}): "
                         f"{p.count(tr_.SIN_TRADUCIR)} sin traducir, {p.count(tr_.CAMBIO)} con el original "
                         f"cambiado y {p.count(tr_.TRADUCIDO)} traducidos; {donde}."
                         + (f" {n} cambios sin guardar." if n else ""))

    def _filtrar(self) -> None:
        f = self.txt_filtro.text().strip().lower()
        for row in range(self.tbl.rowCount()):
            ok = not f or any(f in (self.tbl.item(row, c).text().lower()) for c in (0, 1, 2))
            self.tbl.setRowHidden(row, not ok)

    def _detalle(self, row: int) -> None:
        it = self.tbl.item(row, 0) if row >= 0 else None
        r = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not isinstance(r, tr_.Row):
            self.lbl_det.clear()
            return
        txt = f"<b>Original:</b> {r.source!r}"
        if r.remembered is not None:
            txt += f"<br><b>Cuando se tradujo decía:</b> {r.remembered!r}"
        if r.suggestion:
            txt += f"<br><b>Sugerencia:</b> {r.suggestion!r} (de otro texto con el mismo original)"
        self.lbl_det.setText(txt)

    def _editado(self, it: QTableWidgetItem) -> None:
        if self._llenando or it.column() != 2:
            return
        p, r = self._pair(), it.data(Qt.ItemDataRole.UserRole)
        texto = it.text().replace("\r", " ").replace("\n", " ")
        actual = r.target if r.target is not None else r.source
        if texto == actual:
            self.edits.pop((p.name, r.id), None)
        else:
            self.edits[(p.name, r.id)] = texto
        it.setBackground(_PEND)

    def _sugerencias(self) -> None:
        p = self._pair()
        if p is None:
            return
        n = 0
        for r in p.rows:
            if r.state != tr_.TRADUCIDO and r.suggestion and (p.name, r.id) not in self.edits:
                self.edits[(p.name, r.id)] = r.suggestion
                n += 1
        self._mostrar()
        self.win.statusBar().showMessage(f"{n} sugerencias puestas; revísalas y guarda.")

    def _descartar(self) -> None:
        self.edits.clear()
        self._mostrar()

    def _guardar(self, todos: bool = False) -> None:
        if self.tr is None or not self.win.asegurar_parche():
            return
        p = self._pair()
        files = [x.name for x in self.tr.pairs] if todos else ([p.name] if p else [])
        edits = self.edits if todos else {k: v for k, v in self.edits.items() if p and k[0] == p.name}
        try:
            s = tr_.plan_save(self.tr, PatchMod.for_index(self.win.index), edits, files=files)
            from dawn_tool.gui.patch_tab import confirmar, preview_lines
            lineas = preview_lines(s.plan)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        if confirmar(self, "Guardar la traducción en el parche",
                     f"Se escriben {len(s.files)} archivos en <b>Locale\\{self.tr.target_folder}</b> del mod de "
                     f"parches ({s.changed} textos cambiados) y la memoria de traducción, que permite saber qué "
                     "revisar cuando el mod se actualice. El mod original no se toca.", lineas):
            for k in list(edits):
                self.edits.pop(k, None)
            self.win.aplicar(s.plan)
