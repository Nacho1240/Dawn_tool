"""Pestaña «Daño» (herramienta 1) y diálogo «De dónde sale cada valor» (herramienta 4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSortFilterProxyModel, QStringListModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListView,
    QMessageBox, QPushButton, QRadioButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.attrib.compare import MISSING, compare_versions
from dawn_tool.attrib.damage import DamagePlan, original_damage, plan_damage, unit_weapons, weapon_damage
from dawn_tool.attrib.squads import Squad, load_texts
from dawn_tool.attrib.unit import UnitModel
from dawn_tool.index.cache import DerivedCache
from dawn_tool.patch import PatchMissing, PatchMod, base_of
from dawn_tool.safety.transaction import TransactionError, list_transactions
from dawn_tool.vfs import paths as vpaths

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow


def _ro(v: object) -> QTableWidgetItem:
    it = QTableWidgetItem("" if v is None else (f"{v:.4g}" if isinstance(v, float) else str(v)))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


class DamageTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.users: dict[str, list[str]] | None = None
        self.squads: dict[str, Squad] = {}
        self.unit: str | None = None
        self.slots = []
        self.dp: DamagePlan | None = None

        split = QSplitter()
        izq = QWidget()
        iv = QVBoxLayout(izq)
        self.cmb_modo = QComboBox()
        self.cmb_modo.addItems(["Squads (sbps)", "Entidades (ebps)"])
        self.cmb_modo.currentIndexChanged.connect(lambda _i: self._llenar_lista())
        iv.addWidget(self.cmb_modo)
        self.txt = QLineEdit()
        self.txt.setPlaceholderText("Filtrar por nombre o ruta: havoc, chaos_marine")
        iv.addWidget(self.txt)
        self.model = QStringListModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.txt.textChanged.connect(self.proxy.setFilterFixedString)
        self.lst = QListView()
        self.lst.setModel(self.proxy)
        self.lst.setUniformItemSizes(True)
        self.lst.selectionModel().currentChanged.connect(lambda c, _p: self._elegir(c.data()))
        iv.addWidget(self.lst)
        split.addWidget(izq)

        der = QWidget()
        dv = QVBoxLayout(der)
        fila = QHBoxLayout()
        self.lbl_squad = QLabel()
        fila.addWidget(self.lbl_squad, 1)
        fila.addWidget(QLabel("Miembro:"))
        self.cmb_miembro = QComboBox()
        self.cmb_miembro.setMinimumWidth(420)
        self.cmb_miembro.currentIndexChanged.connect(
            lambda _i: self._unidad(self.cmb_miembro.currentData()) if self.cmb_miembro.currentData() else None)
        fila.addWidget(self.cmb_miembro)
        dv.addLayout(fila)
        self.lbl = QLabel("Elige una unidad. Se muestran todas sus armas: todos los hardpoints y las mejoras.")
        self.lbl.setWordWrap(True)
        dv.addWidget(self.lbl)
        self.tbl = QTableWidget(0, 9)
        self.tbl.setHorizontalHeaderLabels(["Cambiar", "Hardpoint", "Ranura", "Arma", "Mín.", "Máx.", "Moral",
                                            "Respecto al original", "La usan"])
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        dv.addWidget(self.tbl, 2)

        h = QHBoxLayout()
        h.addWidget(QLabel("Cambio:"))
        self.pct = QDoubleSpinBox()
        self.pct.setRange(-95, 1000)
        self.pct.setSuffix(" %")
        self.pct.setValue(10)
        h.addWidget(self.pct)
        self.rb_original = QRadioButton("respecto al original")
        self.rb_original.setToolTip("El porcentaje se calcula sobre el valor del mod original y reemplaza los cambios "
                                    "anteriores de esos campos: +50 % deja el arma en original × 1,5; 0 % la devuelve "
                                    "al original")
        self.rb_actual = QRadioButton("sobre el valor actual")
        self.rb_actual.setToolTip("El porcentaje se suma a los cambios que ya tiene el arma")
        self.rb_original.setChecked(True)
        grupo = QButtonGroup(self)
        for rb in (self.rb_original, self.rb_actual):
            grupo.addButton(rb)
            h.addWidget(rb)
        self.chk_min = QCheckBox("Mínimo")
        self.chk_max = QCheckBox("Máximo")
        self.chk_moral = QCheckBox("Daño a la moral")
        self.chk_min.setChecked(True)
        self.chk_max.setChecked(True)
        for c in (self.chk_min, self.chk_max, self.chk_moral):
            h.addWidget(c)
        self.chk_dup = QCheckBox("Duplicar las armas compartidas para cambiar solo esta unidad")
        h.addWidget(self.chk_dup)
        h.addStretch(1)
        dv.addLayout(h)
        h2 = QHBoxLayout()
        self.btn_prev = QPushButton("Vista previa")
        self.btn_prev.clicked.connect(self._preview)
        self.btn_apl = QPushButton("Aplicar")
        self.btn_apl.setEnabled(False)
        self.btn_apl.clicked.connect(self._aplicar)
        self.btn_undo = QPushButton("Deshacer el último cambio")
        self.btn_undo.clicked.connect(self._deshacer)
        for b in (self.btn_prev, self.btn_apl, self.btn_undo):
            h2.addWidget(b)
        h2.addStretch(1)
        dv.addLayout(h2)
        self.lbl_prev = QLabel()
        self.lbl_prev.setWordWrap(True)
        dv.addWidget(self.lbl_prev)
        self.tbl_prev = QTableWidget(0, 4)
        self.tbl_prev.setHorizontalHeaderLabels(["Archivo que se escribe", "Campo", "Antes", "Después"])
        self.tbl_prev.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_prev.verticalHeader().hide()
        dv.addWidget(self.tbl_prev, 1)
        split.addWidget(der)
        split.setSizes([380, 900])
        QVBoxLayout(self).addWidget(split)

    # ------------------------------------------------------------------ datos

    def cargar(self) -> None:
        """Se llama al abrir un mod."""
        idx = self.win.index
        self.users = None
        self.squads: dict[str, Squad] = {}
        self.tbl.setRowCount(0)
        self._llenar_lista()

        def trabajo(p):
            texts = load_texts(idx.resolved)
            # Caché por mod original: el parche y el original comparten los mismos archivos de debajo.
            cache = DerivedCache.for_mod(base_of(idx.resolved.name) or idx.resolved.name)
            m = UnitModel(idx, texts, cache)
            users = m.weapon_users()
            units = m.units(progress=p)
            m.prune_and_save()
            return users, {u.label: u for u in units}

        self.win._correr(trabajo, self._usuarios, "Leyendo squads y qué unidades usan cada arma…")

    def _usuarios(self, res) -> None:
        self.users, self.squads = res
        self.win.statusBar().showMessage(f"{len(self.squads)} squads; {len(self.users)} armas usadas por alguna unidad.")
        self._llenar_lista()
        if self.unit:
            self._unidad(self.unit)

    def _llenar_lista(self) -> None:
        if not self.win.index:
            return
        if self.cmb_modo.currentIndex() == 0:
            self.model.setStringList(sorted(getattr(self, "squads", {}) or {}, key=str.lower))
        else:
            self.model.setStringList(self.win.index.under("attrib/ebps", ".rgd"))

    def _elegir(self, texto: str | None) -> None:
        if not texto:
            return
        sq = self.squads.get(texto) if self.cmb_modo.currentIndex() == 0 else None
        self.cmb_miembro.blockSignals(True)
        self.cmb_miembro.clear()
        if sq is None:
            self.lbl_squad.setText("")
            self.cmb_miembro.addItem(texto, texto)
            self.cmb_miembro.blockSignals(False)
            self._unidad(texto)
            return
        self.lbl_squad.setText(f"<b>{sq.name or vpaths.name(sq.path)}</b> ({sq.path}){_resumen(sq)}")
        for m in sq.members:
            self.cmb_miembro.addItem(f"{m.role}: {m.path}" + ("" if m.exists else "  (no existe)"), m.path)
        self.cmb_miembro.blockSignals(False)
        if sq.members:
            self._unidad(sq.members[0].path)
        else:
            self.lbl.setText(f"{sq.path} no tiene miembros (trooper_base ni leader).")
            self.tbl.setRowCount(0)

    def _unidad(self, path: str | None) -> None:
        if not path or not self.win.index:
            return
        self.unit = path
        self.dp = None
        self.btn_apl.setEnabled(False)
        idx = self.win.index
        try:
            self.slots = unit_weapons(idx, path)
        except Exception as e:
            self.lbl.setText(f"No se pudo leer {path}: {e}")
            return
        self.lbl.setText(f"<b>{path}</b> — {len(self.slots)} armas (la ranura weapon_01 es la de serie; "
                         "las demás son mejoras)")
        t = self.tbl
        t.setRowCount(len(self.slots))
        for row, s in enumerate(self.slots):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked if s.exists else Qt.CheckState.Unchecked)
            t.setItem(row, 0, chk)
            dano = {}
            if s.exists:
                try:
                    dano = weapon_damage(idx, s.path)
                except Exception:
                    dano = {}
            n = len(self.users.get(s.path, [])) if self.users is not None else None
            vs = ""
            if s.exists:
                try:
                    vs = _vs_original(dano, original_damage(idx, s.path))
                except Exception:
                    vs = "?"
            vals = [s.hardpoint, s.slot, s.path if s.exists else f"{s.ref}  (no existe)",
                    dano.get("min_damage"), dano.get("max_damage"), dano.get("morale_damage"), vs,
                    "…" if n is None else (f"{n} unidades" if n != 1 else "solo esta")]
            for col, v in enumerate(vals, 1):
                it = _ro(v)
                if not s.exists:
                    it.setForeground(QColor("#c62828"))
                elif col == 7 and vs not in ("", "igual", "?"):
                    it.setForeground(QColor("#1565c0"))
                elif col == 8 and n and n > 1:
                    it.setForeground(QColor("#ef6c00"))
                t.setItem(row, col, it)
        t.resizeColumnsToContents()

    def _elegidas(self) -> list[str]:
        return [s.path for row, s in enumerate(self.slots)
                if s.exists and self.tbl.item(row, 0).checkState() == Qt.CheckState.Checked]

    # ---------------------------------------------------------------- acciones

    def _campos(self) -> tuple[str, ...]:
        return tuple(f for f, c in (("min_damage", self.chk_min), ("max_damage", self.chk_max),
                                    ("morale_damage", self.chk_moral)) if c.isChecked())

    def _preview(self) -> None:
        if not self.win.asegurar_parche():
            return  # se ofreció crear el mod de parches; el cambio se repite después
        armas = self._elegidas()
        if not self.unit or not armas or not self._campos():
            QMessageBox.information(self, "Dawn Tool", "Elige al menos un arma y un campo.")
            return
        if self.users is None:
            QMessageBox.information(self, "Dawn Tool", "Espera a que termine de calcular qué unidades usan cada arma.")
            return
        try:
            self.dp = plan_damage(self.win.index, armas, self.pct.value(), fields=self._campos(),
                                  unit=self.unit, duplicate_shared=self.chk_dup.isChecked(), users=self.users,
                                  from_original=self.rb_original.isChecked())
            prev = self.dp.plan.preview()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        t = self.tbl_prev
        t.setRowCount(len(self.dp.rows))
        for row, r in enumerate(self.dp.rows):
            for col, v in enumerate([r.weapon, r.field, r.before, r.after]):
                t.setItem(row, col, _ro(v))
        archivos = "; ".join(f"{p.kind.value} {p.rel}" for p in prev)
        avisos = "".join(f"<br><span style='color:#ef6c00'>⚠ {w}</span>" for w in self.dp.warnings)
        self.lbl_prev.setText(f"Se escribe en el mod de parches, <b>{self.dp.target}</b> (el mod original y el "
                              f"juego base no se tocan), y el cambio queda como receta: {archivos}.{avisos}")
        self.btn_apl.setEnabled(bool(self.dp.rows))

    def _aplicar(self) -> None:
        if not self.dp:
            return
        n = len(self.dp.plan.preview())
        if QMessageBox.question(self, "Dawn Tool", f"Se van a escribir {n} archivos en {self.dp.target}. "
                                "Se guarda un respaldo y se puede deshacer. ¿Seguir?") != QMessageBox.StandardButton.Yes:
            return
        try:
            t = self.dp.plan.apply()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        QMessageBox.information(self, "Dawn Tool", f"Listo. Respaldo en {t.backup_dir}.")
        self.dp = None
        self.btn_apl.setEnabled(False)
        self.win.recargar(seleccionar=self.unit)

    def _deshacer(self) -> None:
        if not self.win.index:
            return
        try:
            destino = PatchMod.require(self.win.index).folder
        except PatchMissing:
            QMessageBox.information(self, "Dawn Tool", "Este mod no tiene mod de parches, así que Dawn Tool no hizo "
                                    "cambios que deshacer aquí. Los cambios anteriores hechos directo en el mod se "
                                    "pueden traer al parche desde la pestaña «Parche».")
            return
        cands = [t for t in list_transactions() if t.status == "aplicada" and t.root == destino]
        if not cands:
            QMessageBox.information(self, "Dawn Tool", "No hay cambios para deshacer en este mod.")
            return
        t = cands[0]
        if QMessageBox.question(self, "Dawn Tool", f"¿Deshacer «{t.description}» ({t.created})?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            t.undo()
        except TransactionError as e:
            if QMessageBox.question(self, "Dawn Tool", f"{e}\n\n¿Deshacer igual y sobrescribir esos archivos?") \
                    != QMessageBox.StandardButton.Yes:
                return
            t.undo(force=True)
        self.win.recargar(seleccionar=self.unit)


def _vs_original(actual: dict[str, float], original: dict[str, float] | None) -> str:
    """'+254 %', 'mín. +10 %, máx. +20 %', 'igual' o '' si no hay original."""
    if not original:
        return "copia nueva" if original is None else ""
    partes = {}
    for f, etiqueta in (("min_damage", "mín."), ("max_damage", "máx."), ("morale_damage", "moral")):
        o, a = original.get(f), actual.get(f)
        if isinstance(o, float) and isinstance(a, float):
            partes[etiqueta] = 0.0 if o == a else ((a / o - 1) * 100 if o else float("inf"))
    if not partes or all(abs(v) < 0.05 for v in partes.values()):
        return "igual"
    valores = {round(v, 1) for k, v in partes.items() if k != "moral"} or {round(v, 1) for v in partes.values()}
    if len(valores) == 1 and ("moral" not in partes or abs(partes["moral"]) < 0.05):
        return f"{next(iter(valores)):+.4g} %"
    return ", ".join(f"{k} {v:+.4g} %" for k, v in partes.items() if abs(v) >= 0.05)


def _num(v: float | None) -> str:
    return "?" if v is None else f"{v:g}"


def _costo(c: dict[str, float]) -> str:
    return ", ".join(f"{v:g} {k}" for k, v in c.items() if v) or "gratis"


def _resumen(sq: Squad) -> str:
    """Línea con los datos del modelo de unidad (B3)."""
    d, t = sq.data, sq.trooper
    if d is None:
        return ""
    partes = [f"tamaño {_num(d.unit_min)}–{_num(d.unit_max)}", f"moral {_num(d.morale)}"]
    if t is not None and t.data is not None:
        partes.append(f"soldado: {_num(t.data.hitpoints)} de vida, {t.data.armour_type or '?'}, "
                      f"{_costo(t.data.cost)}")
    req = [r.ref for r in d.requirements if r.to_build]
    if req:
        partes.append("requiere " + ", ".join(vpaths.name(r.replace("\\", "/")) for r in req))
    return "<br>" + " · ".join(partes)


def show_origins(parent: QWidget, win: "MainWindow", path: str) -> None:
    """Diálogo: de qué versión (módulo) sale cada valor de un RGD."""
    versiones, campos = compare_versions(win.index, path)
    dic = win.dic
    d = QDialog(parent)
    d.setWindowTitle(f"De dónde sale cada valor — {path}")
    d.resize(1100, 640)
    v = QVBoxLayout(d)
    v.addWidget(QLabel(f"{len(campos)} campos con valores distintos entre las {len(versiones)} versiones. "
                       "«Sale de» es el nivel más bajo que ya tiene el valor que usa el juego."))
    t = QTableWidget(len(campos), len(versiones) + 3)
    t.setHorizontalHeaderLabels(["Campo"] + [e.source.label for e in versiones] + ["Sale de", "Plantilla ($REF)"])
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    t.verticalHeader().hide()
    for row, c in enumerate(campos):
        t.setItem(row, 0, _ro(dic.path_label(c.field) if dic else "/".join(f"0x{h:08x}" for h in c.field)))
        for col, val in enumerate(c.values, 1):
            it = _ro("—" if val is MISSING else val)
            if col - 1 == c.winner_from:
                it.setBackground(QColor("#e8f5e9"))
            t.setItem(row, col, it)
        t.setItem(row, len(versiones) + 1, _ro(versiones[c.winner_from].source.module))
        t.setItem(row, len(versiones) + 2, _ro(c.template))
    v.addWidget(t)
    d.exec()


def show_lua_origins(parent: QWidget, win: "MainWindow", path: str) -> None:
    """Diálogo: la cadena de Inherit(...) de un .lua del attrib y de qué nivel sale cada valor; si está el RGD
    compilado con el mismo nombre, también su valor (un .lua que no coincide con su RGD quedó viejo)."""
    from dawn_tool.attrib import lua_inherit as L
    from dawn_tool.formats.rgd import RgdFile, RgdTable
    from dawn_tool.patch.recipes import get_field
    niveles = L.chain(win.index, path)
    campos = L.origins(niveles)
    rgd_path = path[:-4] + ".rgd"
    rgd = None
    if rgd_path in win.index:
        try:
            rgd = RgdFile.parse(win.index.read(rgd_path)).root
        except Exception:
            rgd = None
    d = QDialog(parent)
    d.setWindowTitle(f"De dónde sale cada valor — {path}")
    d.resize(1000, 600)
    v = QVBoxLayout(d)
    cadena = " → ".join(vpaths.name(lv.path.replace(chr(92), "/")) + (" (no está en el mod)" if lv.missing else "")
                        for lv in niveles)
    v.addWidget(QLabel(f"Herencia: {cadena}. «Sale de» es el nivel más cercano que define el campo; lo que no "
                       f"aparece se hereda de un nivel que no está." + ("" if rgd is None else
                       " La última columna es el valor del RGD compilado.")))
    cols = ["Campo", "Valor", "Sale de", "Valores de niveles de arriba"] + ([] if rgd is None else ["En el RGD"])
    t = QTableWidget(len(campos), len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    t.verticalHeader().hide()
    for row, c in enumerate(campos):
        t.setItem(row, 0, _ro(c.field))
        t.setItem(row, 1, _ro(c.value))
        t.setItem(row, 2, _ro(vpaths.name(niveles[c.level].path.replace(chr(92), "/"))))
        t.setItem(row, 3, _ro(", ".join(f"{vpaths.name(niveles[i].path.replace(chr(92), '/'))}: {x}"
                                        for i, x in c.overridden)))
        if rgd is not None:
            r = get_field(rgd, c.field)
            r = None if isinstance(r, RgdTable) else r
            it = _ro("—" if r is None else r)
            if r is not None and repr(r) != repr(c.value) and not (
                    isinstance(r, float) and isinstance(c.value, float) and abs(r - c.value) < 1e-4):
                it.setBackground(QColor("#ffebee"))
                it.setToolTip("El RGD compilado tiene otro valor: el .lua cambió y no se volvió a compilar, o al revés.")
            t.setItem(row, 4, it)
    v.addWidget(t)
    d.exec()

