"""Pestaña «Clonar y trasplantar» (herramientas 6 y 11): traer una unidad de otro mod o copiarla con otro
nombre en el mismo, con el análisis de dependencias, vista previa y deshacer."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QSplitter, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from dawn_tool.transplant import analysis as A

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_RUTA = Qt.ItemDataRole.UserRole
_COLOR = {A.FALTA: QColor("#1565c0"), A.CHOCA: QColor("#c62828"), A.IGUAL: QColor("#757575"),
          A.DEL_JUEGO: QColor("#757575")}
_NINGUNO = "(no agregarlo a ningún edificio)"


class TransplantTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.src = None          # índice del mod de origen (en el clonado, el abierto)
        self.src_name = ""
        self.analysis: A.Analysis | None = None
        self.cats = None         # (catálogo del origen, catálogo del destino)
        v = QVBoxLayout(self)

        h = QHBoxLayout()
        self.rb_tras = QRadioButton("Traer de otro mod")
        self.rb_clon = QRadioButton("Clonar en este mod")
        self.rb_tras.setChecked(True)
        self.rb_tras.toggled.connect(lambda _on: self._modo())
        h.addWidget(self.rb_tras)
        h.addWidget(self.rb_clon)
        h.addWidget(QLabel("Mod de origen:"))
        self.cmb_origen = QComboBox()
        self.cmb_origen.setMinimumWidth(240)
        h.addWidget(self.cmb_origen)
        self.btn_cargar = QPushButton("Cargar sus unidades")
        self.btn_cargar.clicked.connect(self._cargar_origen)
        h.addWidget(self.btn_cargar)
        h.addStretch(1)
        v.addLayout(h)

        split = QSplitter(Qt.Orientation.Horizontal)
        izq = QWidget()
        iv = QVBoxLayout(izq)
        iv.setContentsMargins(0, 0, 0, 0)
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("Filtrar squads por nombre de archivo")
        self.txt_filtro.textChanged.connect(lambda _t: self._filtrar())
        iv.addWidget(self.txt_filtro)
        self.lista = QListWidget()
        self.lista.currentItemChanged.connect(lambda _c, _p: self._unidad_elegida())
        iv.addWidget(self.lista, 1)
        self.btn_analizar = QPushButton("Analizar qué necesita")
        self.btn_analizar.setEnabled(False)
        self.btn_analizar.clicked.connect(self._analizar)
        iv.addWidget(self.btn_analizar)
        split.addWidget(izq)

        der = QWidget()
        dv = QVBoxLayout(der)
        dv.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel("Elige el mod de origen y carga sus unidades.")
        self.lbl.setWordWrap(True)
        dv.addWidget(self.lbl)
        self.arbol = QTreeWidget()
        self.arbol.setHeaderLabels(["Archivo", "Estado", "Lo pide"])
        self.arbol.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        dv.addWidget(self.arbol, 1)

        self.grp_tras = QGroupBox("Opciones del trasplante")
        f = QFormLayout(self.grp_tras)
        self.txt_prefijo = QLineEdit()
        self.txt_prefijo.setToolTip("Los archivos que chocan con otro del destino se copian como <prefijo>_<nombre>")
        f.addRow("Prefijo para lo que choca:", self.txt_prefijo)
        self.chk_textos = QCheckBox("Si el ID de un texto ya existe en el destino, usar el texto del destino")
        self.chk_textos.setToolTip("Útil cuando el destino ya trae la traducción del mismo texto. Si no, el texto "
                                   "del origen se agrega con un ID nuevo.")
        f.addRow(self.chk_textos)
        self.chk_requisitos = QCheckBox("Quitar los requisitos que apuntan a algo que el destino no tiene")
        self.chk_requisitos.setChecked(True)
        self.chk_requisitos.setToolTip("Con un requisito a un edificio, investigación o addon que no existe, el juego "
                                       "no arranca («Fatal Data Error»). Después puedes poner otros en «Árbol».")
        f.addRow(self.chk_requisitos)
        dv.addWidget(self.grp_tras)

        self.grp_clon = QGroupBox("Opciones del clonado")
        f = QFormLayout(self.grp_clon)
        self.txt_nuevo = QLineEdit()
        self.txt_nuevo.setPlaceholderText("chaos_marine_squad_elite")
        f.addRow("Nombre de archivo de la copia:", self.txt_nuevo)
        self.txt_visible = QLineEdit()
        self.txt_visible.setPlaceholderText("(el mismo que el original)")
        f.addRow("Nombre en el juego:", self.txt_visible)
        self.chk_entidades = QCheckBox("Copiar también sus entidades (para cambiarlas sin tocar el original)")
        self.chk_entidades.setChecked(True)
        f.addRow(self.chk_entidades)
        dv.addWidget(self.grp_clon)

        fila = QHBoxLayout()
        fila.addWidget(QLabel("Edificio que la produce:"))
        self.cmb_edificio = QComboBox()
        self.cmb_edificio.setMinimumWidth(300)
        fila.addWidget(self.cmb_edificio, 1)
        self.btn_preparar = QPushButton("Ver la vista previa y guardar en el parche…")
        self.btn_preparar.setEnabled(False)
        self.btn_preparar.clicked.connect(self._preparar)
        fila.addWidget(self.btn_preparar)
        dv.addLayout(fila)
        split.addWidget(der)
        split.setSizes([350, 850])
        v.addWidget(split, 1)
        self._modo()

    # ---------------------------------------------------------------- estado

    def cargar(self) -> None:
        """Al abrir un mod: lista de mods de origen y edificios del destino."""
        from dawn_tool.index.resolver import list_modules
        from dawn_tool.patch import base_of, is_patch
        self.src = None
        self.analysis = None
        self.lista.clear()
        self.arbol.clear()
        self.cmb_origen.clear()
        idx = self.win.index
        if idx is None:
            return
        actual = (base_of(idx.resolved.name) or idx.resolved.name).lower()
        for m in list_modules(idx.resolved.game_dir):
            if is_patch(m.name) or m.name.lower() == actual or m.name.lower() in (
                    "w40k", "wxp", "dxp2", "dxp3", "engine"):
                continue
            self.cmb_origen.addItem(m.name, m.name)
        self.cmb_edificio.clear()
        self.cmb_edificio.addItem(_NINGUNO, "")
        for p in idx.under("attrib/ebps", ".rgd"):
            if "/structures/" in p:
                self.cmb_edificio.addItem(p.removeprefix("attrib/ebps/races/"), p)
        self._modo()

    def _modo(self) -> None:
        clon = self.rb_clon.isChecked()
        self.cmb_origen.setEnabled(not clon)
        self.btn_cargar.setText("Cargar sus unidades" if not clon else "Cargar las unidades de este mod")
        self.grp_tras.setVisible(not clon)
        self.grp_clon.setVisible(clon)
        self.btn_analizar.setVisible(not clon)
        self.src = None
        self.analysis = None
        self.lista.clear()
        self.arbol.clear()
        self.lbl.setText("Carga las unidades del mod de origen." if not clon
                         else "Carga las unidades de este mod y elige la que quieres copiar.")
        self._botones()

    def _botones(self) -> None:
        hay = self.lista.currentItem() is not None and self.src is not None
        self.btn_analizar.setEnabled(hay)
        self.btn_preparar.setEnabled(hay and (self.rb_clon.isChecked() or self.analysis is not None))

    def _unidad(self) -> str | None:
        it = self.lista.currentItem()
        return it.data(_RUTA) if it else None

    # ---------------------------------------------------------------- origen

    def _cargar_origen(self) -> None:
        idx = self.win.index
        if idx is None:
            return
        if self.rb_clon.isChecked():
            self._origen_listo((idx, idx.resolved.name))
            return
        mod = self.cmb_origen.currentData()
        if not mod:
            QMessageBox.information(self, "Dawn Tool", "No hay otro mod instalado del que traer unidades.")
            return
        from dawn_tool.index.indexer import Index
        from dawn_tool.index.resolver import resolve
        game = idx.resolved.game_dir
        self.btn_cargar.setEnabled(False)
        self.win._correr(lambda p: (Index.build(resolve(game, mod), progress=p), mod), self._origen_listo,
                         f"Abriendo {mod}…")

    def _origen_listo(self, res) -> None:
        from dawn_tool.transplant.copier import default_prefix
        self.btn_cargar.setEnabled(True)
        if self.src is not None and self.src is not self.win.index:
            self.src.close()
        self.src, self.src_name = res
        self.analysis = None
        self.lista.clear()
        self.arbol.clear()
        for p in self.src.under("attrib/sbps", ".rgd"):
            it = QListWidgetItem(p.removeprefix("attrib/sbps/races/"))
            it.setData(_RUTA, p)
            self.lista.addItem(it)
        if not self.rb_clon.isChecked():
            self.txt_prefijo.setText(default_prefix(self.src_name))
        self.lbl.setText(f"{self.lista.count()} squads en {self.src_name}. Elige uno.")
        self._filtrar()
        self._botones()

    def _filtrar(self) -> None:
        t = self.txt_filtro.text().strip().lower()
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _unidad_elegida(self) -> None:
        self.analysis = None
        self.arbol.clear()
        u = self._unidad()
        if u and self.rb_clon.isChecked():
            from dawn_tool.transplant.copier import _stem
            self.txt_nuevo.setText(f"{_stem(u)}_copia")
        if u:
            # proponer un edificio de la misma raza
            from dawn_tool.attrib.unit import race_of
            race = race_of(u)
            i = next((k for k in range(self.cmb_edificio.count())
                      if f"/{race}/" in f"/{self.cmb_edificio.itemText(k)}"), 0)
            self.cmb_edificio.setCurrentIndex(0 if self.rb_tras.isChecked() else i)
        self._botones()

    # ---------------------------------------------------------------- análisis

    def _analizar(self) -> None:
        u, src, dst = self._unidad(), self.src, self.win.index
        if not u or src is None or dst is None:
            return
        from dawn_tool.texts.catalog import TextCatalog
        from dawn_tool.transplant import deps as D
        dic = self.win.dic
        self.btn_analizar.setEnabled(False)

        def trabajo(p):
            tree = D.build(src, [u], label=dic.label if dic else None, progress=p)
            cs, cd = TextCatalog.load(src.resolved), TextCatalog.load(dst.resolved)
            return A.analyze(tree, src, dst, cs, cd), (cs, cd)

        self.win._correr(trabajo, self._analizado, "Siguiendo las dependencias…")

    def _analizado(self, res) -> None:
        self.analysis, self.cats = res
        an = self.analysis
        self.lbl.setText(an.summary())
        self.arbol.clear()
        orden = (A.CHOCA, A.FALTA, A.IGUAL, A.DEL_JUEGO)
        nombres = {A.CHOCA: "Chocan con otro archivo del destino", A.FALTA: "Faltan en el destino (se copian)",
                   A.IGUAL: "Ya están iguales en el destino", A.DEL_JUEGO: "Son del juego (no se copian)"}
        for st in orden:
            fs = an.by_status(st)
            if not fs:
                continue
            raiz = QTreeWidgetItem(self.arbol, [f"{nombres[st]} ({len(fs)})", "", ""])
            raiz.setForeground(0, _COLOR[st])
            por_tipo = Counter(f.dep.kind for f in fs)
            grupos = {k: QTreeWidgetItem(raiz, [f"{k} ({n})", "", ""]) for k, n in sorted(por_tipo.items())}
            for f in fs:
                it = QTreeWidgetItem(grupos[f.dep.kind], [f.dep.path, st, f.dep.parent])
                it.setForeground(0, _COLOR[st])
            raiz.setExpanded(st in (A.CHOCA, A.FALTA))
        if an.texts:
            raiz = QTreeWidgetItem(self.arbol, [f"Textos ({len(an.texts)})", "", ""])
            for t in an.texts:
                extra = f" / en el destino: «{t.dst_text[:60]}»" if t.status == A.TEXTO_CHOCA else ""
                QTreeWidgetItem(raiz, [f"${t.id}: «{t.text[:60]}»{extra}", t.status, ", ".join(t.used_by[:2])])
            raiz.setExpanded(any(t.status == A.TEXTO_CHOCA for t in an.texts))
        rotos = {r.ref.target or r.ref.value: r for r in an.broken_requirements}
        if rotos:
            raiz = QTreeWidgetItem(self.arbol, [f"Requisitos que no existen en el destino ({len(rotos)})", "", ""])
            raiz.setForeground(0, _COLOR[A.CHOCA])
            for k, r in rotos.items():
                QTreeWidgetItem(raiz, [k, "requisito", r.ref.source])
            raiz.setExpanded(True)
        if an.tree.missing:
            raiz = QTreeWidgetItem(self.arbol, [f"Referencias que no existen ni en el origen "
                                                f"({len(an.tree.missing)})", "", ""])
            for m in an.tree.missing:
                QTreeWidgetItem(raiz, [m.value, m.field.split("/")[-1], m.source])
        self._botones()

    # ---------------------------------------------------------------- guardar

    def _preparar(self) -> None:
        u = self._unidad()
        if not u or not self.win.asegurar_parche():
            return
        from dawn_tool.gui.patch_tab import confirmar, preview_lines
        from dawn_tool.patch import PatchMod
        from dawn_tool.texts.catalog import TextCatalog
        from dawn_tool.transplant import copier as C
        dst = self.win.index
        patch = PatchMod.for_index(dst)
        edificio = self.cmb_edificio.currentData() or None
        dic = self.win.dic
        clon = self.rb_clon.isChecked()
        try:
            if clon:
                cat = TextCatalog.load(dst.resolved)
                cp = C.plan_clone(dst, u, self.txt_nuevo.text(), entities=self.chk_entidades.isChecked(),
                                  display=self.txt_visible.text().strip() or None, cat=cat)
            else:
                cat = self.cats[1]
                cp = C.plan_transplant(self.analysis, self.src, dst, cat, prefix=self.txt_prefijo.text(),
                                       texts="destino" if self.chk_textos.isChecked() else "renumerar",
                                       drop_broken=self.chk_requisitos.isChecked())
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        produccion = [(edificio, cp.renames.get(u, u))] if edificio else []
        self.btn_preparar.setEnabled(False)

        def trabajo(_p):
            return C.build_plan(cp, patch, cat, label=dic.label if dic else None, production=produccion)

        def listo(plan) -> None:
            self._botones()
            lineas = [cp.summary()] + [f"Aviso: {w}" for w in cp.warnings]
            lineas += [f"Requisito quitado: {x}" for x in cp.dropped] + [""] + preview_lines(plan)
            texto = ("Se copia la unidad en el mod de parches, con una receta. El mod original no se toca y se "
                     "puede deshacer desde la pestaña «Parche».")
            if confirmar(self, "Clonar la unidad" if clon else f"Traer la unidad de {self.src_name}", texto, lineas):
                self.win.aplicar(plan)

        self.win._correr(trabajo, listo, "Preparando la copia…")
