"""Pestaña «Edición masiva» (M1): filtrar armas, unidades o squads y cambiarlos juntos."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.attrib.bulk import CATEGORIES, STAT_BY_KEY, Filter, apply_filter, collect, plan_bulk, races, stats_for
from dawn_tool.attrib.squads import load_texts
from dawn_tool.attrib.unit import UnitModel
from dawn_tool.gui import changes
from dawn_tool.index.cache import DerivedCache
from dawn_tool.patch import base_of

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_KINDS = [("arma", "Armas"), ("entidad", "Unidades (entidades)"), ("squad", "Squads")]


def _ro(v: object) -> QTableWidgetItem:
    it = QTableWidgetItem("" if v is None else (f"{v:g}" if isinstance(v, float) else str(v)))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


def _spin(lo=-1e6, hi=1e6, dec=3) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    return s


class BulkTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.todos: dict[str, list] = {}
        self.sel: list = []
        self.bp = None
        v = QVBoxLayout(self)

        h = QHBoxLayout()
        h.addWidget(QLabel("Qué:"))
        self.cmb_kind = QComboBox()
        for k, lab in _KINDS:
            self.cmb_kind.addItem(lab, k)
        self.cmb_kind.currentIndexChanged.connect(lambda _i: self._cambio_tipo())
        h.addWidget(self.cmb_kind)
        h.addWidget(QLabel("Raza:"))
        self.cmb_race = QComboBox()
        h.addWidget(self.cmb_race)
        h.addWidget(QLabel("Tipo:"))
        self.cmb_cat = QComboBox()
        self.cmb_cat.addItem("todos", "")
        for c in CATEGORIES:
            self.cmb_cat.addItem(c, c)
        self.cmb_cat.setToolTip("Sale del tipo de armadura. En armas: el tipo de las unidades que la usan.")
        h.addWidget(self.cmb_cat)
        self.txt = QLineEdit()
        self.txt.setPlaceholderText("Texto en el nombre o la ruta (por ejemplo bolter)")
        h.addWidget(self.txt, 1)
        v.addLayout(h)

        h = QHBoxLayout()
        h.addWidget(QLabel("Estadística:"))
        self.cmb_stat = QComboBox()
        h.addWidget(self.cmb_stat)
        self.chk_rango = QCheckBox("solo con valor entre")
        h.addWidget(self.chk_rango)
        self.min = _spin()
        self.max = _spin()
        self.max.setValue(1e6)
        h.addWidget(self.min)
        h.addWidget(QLabel("y"))
        h.addWidget(self.max)
        self.btn_buscar = QPushButton("Buscar")
        self.btn_buscar.clicked.connect(self._buscar)
        h.addWidget(self.btn_buscar)
        h.addStretch(1)
        v.addLayout(h)

        self.lbl = QLabel("Elige qué cambiar y los filtros, y pulsa «Buscar».")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["", "Nombre", "Razas", "Tipos", "Valor"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.cellDoubleClicked.connect(lambda r, _c: self.win.ir_a(self.sel[r].path))
        v.addWidget(self.tbl, 3)

        h = QHBoxLayout()
        self.rb_pct = QRadioButton("Cambiar en %")
        self.rb_pct.setChecked(True)
        self.pct = _spin(-99, 1000, 1)
        self.pct.setValue(10)
        self.cmb_base = QComboBox()
        self.cmb_base.addItem("respecto al original", True)
        self.cmb_base.addItem("sobre el valor actual", False)
        self.cmb_base.setToolTip("Respecto al original: el % se calcula sobre el valor del mod original y reemplaza "
                                 "los cambios anteriores (0 % lo devuelve al original). Sobre el valor actual: se "
                                 "suma a lo que ya tiene.")
        self.rb_val = QRadioButton("Fijar en")
        self.val = _spin()
        for w in (self.rb_pct, self.pct, self.cmb_base, self.rb_val, self.val):
            h.addWidget(w)
        self.btn_prev = QPushButton("Vista previa")
        self.btn_prev.clicked.connect(self._preview)
        self.btn_prev.setToolTip("Calcula los valores nuevos y los muestra abajo, sin escribir nada")
        self.btn_apl = QPushButton("Guardar en el parche…")
        self.btn_apl.setToolTip("Muestra los archivos que se escriben y, si aceptas, los guarda en el mod de parches")
        self.btn_apl.setEnabled(False)
        self.btn_apl.clicked.connect(self._aplicar)
        h.addWidget(self.btn_prev)
        h.addWidget(self.btn_apl)
        h.addStretch(1)
        v.addLayout(h)
        self.lbl_prev = QLabel()
        self.lbl_prev.setWordWrap(True)
        v.addWidget(self.lbl_prev)
        self.tbl_prev = QTableWidget(0, 4)
        self.tbl_prev.setHorizontalHeaderLabels(["Archivo", "Estadística", "Antes", "Después"])
        self.tbl_prev.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_prev.verticalHeader().hide()
        v.addWidget(self.tbl_prev, 2)
        self._cambio_tipo()

    def _kind(self) -> str:
        return self.cmb_kind.currentData()

    def _cambio_tipo(self) -> None:
        self.cmb_stat.clear()
        for s in stats_for(self._kind()):
            self.cmb_stat.addItem(s.label, s.key)
        self.tbl.setRowCount(0)
        self.sel = []

    def cargar(self) -> None:
        self.todos = {}
        self.sel = []
        self.bp = None
        self.tbl.setRowCount(0)
        self.tbl_prev.setRowCount(0)
        self.cmb_race.clear()
        self.cmb_race.addItem("todas", "")
        if self.win.index:
            for r in races(self.win.index):
                self.cmb_race.addItem(r, r)

    def _filtro(self) -> Filter:
        f = Filter(self.cmb_race.currentData() or "", self.cmb_cat.currentData() or "", self.txt.text(),
                   self.cmb_stat.currentData() or "")
        if self.chk_rango.isChecked():
            f.minimum, f.maximum = self.min.value(), self.max.value()
        return f

    def _buscar(self) -> None:
        idx = self.win.index
        if not idx:
            return
        kind = self._kind()
        if kind in self.todos:
            self._mostrar()
            return

        def trabajo(p):
            m = UnitModel(idx, load_texts(idx.resolved),
                          DerivedCache.for_mod(base_of(idx.resolved.name) or idx.resolved.name))
            ts = collect(m, kind, progress=p)
            m.cache.save()
            return ts

        def fin(ts) -> None:
            self.todos[kind] = ts
            self._mostrar()

        self.win._correr(trabajo, fin, "Leyendo valores…")

    def _mostrar(self) -> None:
        f = self._filtro()
        self.sel = apply_filter(self.todos.get(self._kind(), []), f)
        stat = f.stat
        t = self.tbl
        t.setRowCount(len(self.sel))
        for row, x in enumerate(self.sel):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked)
            t.setItem(row, 0, chk)
            nombre = x.name if x.name == x.path else f"{x.name} — {x.path}"
            for col, val in enumerate([nombre, ", ".join(sorted(x.races)), ", ".join(sorted(x.categories)),
                                       x.values.get(stat)], 1):
                t.setItem(row, col, _ro(val))
        t.resizeColumnToContents(0)
        t.resizeColumnToContents(2)
        t.resizeColumnToContents(3)
        self.lbl.setText(f"{len(self.sel)} resultados ({f.describe()}). Desmarca los que no quieras cambiar; "
                         "doble clic abre el archivo.")

    def _elegidos(self) -> list:
        return [x for row, x in enumerate(self.sel) if self.tbl.item(row, 0).checkState() == Qt.CheckState.Checked]

    def _preview(self) -> None:
        if not self.win.asegurar_parche():
            return
        elegidos = self._elegidos()
        stat = self.cmb_stat.currentData()
        if not elegidos or not stat:
            QMessageBox.information(self, "Dawn Tool", "Busca y marca al menos un resultado.")
            return
        try:
            if self.rb_pct.isChecked():
                self.bp = plan_bulk(self.win.index, elegidos, [stat], percent=self.pct.value(), scope=self._filtro(),
                                    from_original=bool(self.cmb_base.currentData()))
            else:
                self.bp = plan_bulk(self.win.index, elegidos, [stat], value=self.val.value(), scope=self._filtro())
            prev = self.bp.plan.preview()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        t = self.tbl_prev
        t.setRowCount(len(self.bp.rows))
        for row, r in enumerate(self.bp.rows):
            for col, val in enumerate([r.path, STAT_BY_KEY[r.stat].label, r.before, r.after]):
                t.setItem(row, col, _ro(val))
        avisos = "".join(f"<br><span style='color:#ef6c00'>⚠ {w}</span>" for w in self.bp.warnings[:20])
        n = sum(1 for p in prev if p.kind.value != "sin cambios")
        self.lbl_prev.setText(f"{len(self.bp.rows)} valores en {n} archivos del mod de parches; se guarda como una "
                              f"receta.{avisos}")
        self.btn_apl.setEnabled(bool(self.bp.rows))

    def _aplicar(self) -> None:
        if not self.bp:
            return
        bp = self.bp
        cambios = "".join(f"<li>{r.path} · {STAT_BY_KEY[r.stat].label}: {r.before} → {r.after}</li>"
                          for r in bp.rows[:12])
        mas = f"<li>… y {len(bp.rows) - 12} valores más</li>" if len(bp.rows) > 12 else ""
        if not changes.confirmar_plan(self, "Guardar la edición masiva",
                                      f"Se cambian {len(bp.rows)} valores en el mod de parches, con una receta. "
                                      f"El mod original no se toca.<ul>{cambios}{mas}</ul>", bp.plan,
                                      avisos=bp.warnings):
            return
        plan, self.bp = self.bp.plan, None
        self.btn_apl.setEnabled(False)
        self.todos = {}
        self.win.aplicar(plan)


__all__ = ["BulkTab", "QColor"]
