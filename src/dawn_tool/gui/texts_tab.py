"""Pestaña «Textos» (gestor de .ucs, herramienta 7): ver y editar los textos que carga el juego."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.patch import PatchMod
from dawn_tool.texts.catalog import Missing, TextCatalog, UcsDoc, plan_texts

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_DATO = Qt.ItemDataRole.UserRole
_PEND = QColor("#fff3cd")


class TextsTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.cat: TextCatalog | None = None
        self.pend: dict[int, dict[int, str]] = {}      # id(doc) → {ID: texto}
        self.refs: dict[int, list[str]] | None = None
        self._llenando = False
        v = QVBoxLayout(self)

        h = QHBoxLayout()
        h.addWidget(QLabel("Archivo:"))
        self.cmb = QComboBox()
        self.cmb.setMinimumWidth(380)
        self.cmb.currentIndexChanged.connect(lambda _i: self._mostrar_doc())
        h.addWidget(self.cmb, 1)
        h.addWidget(QLabel("Filtrar:"))
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("ID o parte del texto")
        self.txt_filtro.textChanged.connect(lambda _t: self._filtrar())
        h.addWidget(self.txt_filtro, 1)
        v.addLayout(h)

        self.lbl = QLabel("Abre el mod para ver sus textos.")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        split = QSplitter(Qt.Orientation.Horizontal)
        izq = QWidget()
        iv = QVBoxLayout(izq)
        iv.setContentsMargins(0, 0, 0, 0)
        self.tbl = QTableWidget(0, 2)
        self.tbl.setHorizontalHeaderLabels(["ID", "Texto (doble clic para editar)"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.itemChanged.connect(self._editado)
        iv.addWidget(self.tbl, 1)
        hb = QHBoxLayout()
        b = QPushButton("Nuevo texto con un ID libre")
        b.setToolTip("Agrega una fila con el primer ID libre del rango de este archivo")
        b.clicked.connect(lambda: self._nuevo())
        hb.addWidget(b)
        self.btn_guardar = QPushButton("Vista previa y guardar en el parche…")
        self.btn_guardar.setEnabled(False)
        self.btn_guardar.clicked.connect(self._guardar)
        hb.addWidget(self.btn_guardar)
        b = QPushButton("Descartar cambios")
        b.clicked.connect(self._descartar)
        hb.addWidget(b)
        hb.addStretch(1)
        iv.addLayout(hb)
        split.addWidget(izq)

        der = QWidget()
        dv = QVBoxLayout(der)
        dv.setContentsMargins(0, 0, 0, 0)
        self.btn_revisar = QPushButton("Buscar textos que faltan y sin usar")
        self.btn_revisar.setToolTip("Recorre los RGD, .ai, .scar y otros archivos del mod buscando $ID "
                                    "(unos segundos; la primera vez puede tardar más)")
        self.btn_revisar.clicked.connect(self._revisar)
        dv.addWidget(self.btn_revisar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Revisión", "Detalle"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemDoubleClicked.connect(self._ir)
        dv.addWidget(self.tree, 1)
        split.addWidget(der)
        split.setSizes([700, 420])
        v.addWidget(split, 1)

    # ---------------------------------------------------------------- carga

    def cargar(self) -> None:
        self.refs = None
        self.pend.clear()
        idx = self.win.index
        if idx is None:
            return
        try:
            self.cat = TextCatalog.load(idx.resolved)
        except Exception as e:
            self.lbl.setText(f"No se pudieron leer los textos: {e}")
            return
        self._llenar_combo()
        self._llenar_revision()

    def _llenar_combo(self, elegir: UcsDoc | None = None) -> None:
        self.cmb.blockSignals(True)
        self.cmb.clear()
        for d in self.cat.docs:
            estado = "se carga" if d.loaded else (f"NO se carga (choca con {d.blocked_by.name})" if d.blocked_by
                                                  else d.error or "vacío")
            self.cmb.addItem(f"{d.label} — {len(d.ucs)} textos, {estado}", d)
        self.cmb.blockSignals(False)
        i = self.cat.docs.index(elegir) if elegir in self.cat.docs else \
            next((n for n, d in enumerate(self.cat.docs) if d.loaded and not d.game), 0)
        self.cmb.setCurrentIndex(i)
        self._mostrar_doc()

    def _doc(self) -> UcsDoc | None:
        d = self.cmb.currentData()
        return d if isinstance(d, UcsDoc) else None

    # ---------------------------------------------------------------- tabla

    def _mostrar_doc(self) -> None:
        d = self._doc()
        if d is None or self.cat is None:
            return
        pend = self.pend.get(id(d), {})
        filas = dict(d.ucs.to_dict())
        filas.update(pend)
        self._llenando = True
        self.tbl.setRowCount(len(filas))
        for row, (i, t) in enumerate(sorted(filas.items())):
            it = QTableWidgetItem(str(i))
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it.setData(_DATO, i)
            self.tbl.setItem(row, 0, it)
            tt = QTableWidgetItem(t)
            if not d.loaded:
                tt.setFlags(tt.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if i in pend:
                tt.setBackground(_PEND)
                it.setBackground(_PEND)
            self.tbl.setItem(row, 1, tt)
        self.tbl.resizeColumnToContents(0)
        self._llenando = False
        self._filtrar()
        if d.loaded:
            info = (f"Rango {d.lo}–{d.hi}; el juego carga este archivo. Lo que edites se guarda en el mod de parches "
                    f"como copia completa del archivo; el original no se toca.")
        elif d.blocked_by is not None:
            perdidos = self.cat.lost(d)
            info = (f"Rango {d.lo}–{d.hi}. El juego NO lo carga: su rango se cruza con {d.blocked_by.label} "
                    f"({d.blocked_by.lo}–{d.blocked_by.hi}). "
                    + (f"{len(perdidos)} de sus textos no los trae ningún archivo cargado, así que no se ven."
                       if perdidos else "Todos sus textos están en archivos que sí se cargan: no se pierde nada."))
        else:
            info = d.error or "Archivo vacío."
        n = sum(len(p) for p in self.pend.values())
        self.lbl.setText(info + (f" Cambios sin guardar: {n}." if n else ""))
        self.btn_guardar.setEnabled(bool(pend))

    def _filtrar(self) -> None:
        f = self.txt_filtro.text().strip().lower()
        for row in range(self.tbl.rowCount()):
            ok = not f or f in self.tbl.item(row, 0).text() or f in self.tbl.item(row, 1).text().lower()
            self.tbl.setRowHidden(row, not ok)

    def _editado(self, it: QTableWidgetItem) -> None:
        if self._llenando or it.column() != 1:
            return
        d = self._doc()
        i = self.tbl.item(it.row(), 0).data(_DATO)
        texto = it.text()
        if "\r" in texto or "\n" in texto:
            texto = texto.replace("\r", " ").replace("\n", " ")
        pend = self.pend.setdefault(id(d), {})
        if d.ucs.get(i) == texto:
            pend.pop(i, None)
        else:
            pend[i] = texto
        self._mostrar_doc()

    def _nuevo(self, i: int | None = None) -> None:
        d = self._doc()
        if d is None or not d.loaded:
            QMessageBox.information(self, "Dawn Tool", "Elige un archivo que el juego cargue.")
            return
        pend = self.pend.setdefault(id(d), {})
        if i is None:
            libres = [x for x in self.cat.free_ids(d, len(pend) + 1) if x not in pend]
            if not libres:
                libres = [x for x in self.cat.free_ids(d, len(pend) + 1, start=d.hi + 1) if x not in pend]
            if not libres:
                QMessageBox.information(self, "Dawn Tool", f"{d.name} no tiene IDs libres sin cruzarse con otro "
                                        "archivo.")
                return
            i = libres[0]
        else:
            choque = self.cat.can_hold(d, {i})
            if choque is not None:
                QMessageBox.warning(self, "Dawn Tool", f"El ID {i} no cabe en {d.name}: su rango se cruzaría con "
                                    f"{choque.label}.")
                return
        pend.setdefault(i, "")
        self._mostrar_doc()
        for row in range(self.tbl.rowCount()):
            if self.tbl.item(row, 0).data(_DATO) == i:
                self.tbl.setRowHidden(row, False)
                self.tbl.setCurrentCell(row, 1)
                self.tbl.scrollToItem(self.tbl.item(row, 1))
                break

    def _descartar(self) -> None:
        self.pend.clear()
        self._mostrar_doc()

    def _guardar(self) -> None:
        d = self._doc()
        pend = self.pend.get(id(d), {})
        if not pend or not self.win.asegurar_parche():
            return
        patch = PatchMod.for_index(self.win.index)
        try:
            te = plan_texts(self.cat, patch, d, pend)
            from dawn_tool.gui.patch_tab import confirmar, preview_lines
            lineas = preview_lines(te.plan)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        cambios = "<br>".join(f"{o.campo}: «{o.antes or ''}» → «{o.valor}»" for o in te.operations[:20])
        avisos = "".join(f"<br><span style='color:#ef6c00'>⚠ {w}</span>" for w in te.warnings)
        if confirmar(self, "Guardar textos en el parche",
                     f"Se escribe <b>{te.target}</b> en {patch.name} y una receta con {len(te.operations)} "
                     f"textos.<br>{cambios}{avisos}", lineas):
            self.pend.pop(id(d), None)
            self.win.aplicar(te.plan)

    # -------------------------------------------------------------- revisión

    def _llenar_revision(self) -> None:
        self.tree.clear()
        cat = self.cat
        if cat is None:
            return
        bloq = [d for d in cat.docs if d.blocked_by is not None]
        r = QTreeWidgetItem(self.tree, [f"Archivos que el juego no carga ({len(bloq)})", ""])
        for d in bloq:
            perdidos = cat.lost(d)
            it = QTreeWidgetItem(r, [d.label, f"choca con {d.blocked_by.name}; "
                                 + (f"{len(perdidos)} textos no se ven" if perdidos else "no se pierde nada")])
            it.setData(0, _DATO, d)
            if perdidos:
                it.setForeground(1, QColor("#c62828"))
        r.setExpanded(True)
        dup = cat.duplicates()
        r = QTreeWidgetItem(self.tree, [f"IDs repetidos dentro de un archivo ({sum(len(v) for v in dup.values())})",
                                        ""])
        for d, ids in dup.items():
            for i, lineas in list(ids.items())[:200]:
                it = QTreeWidgetItem(r, [f"{i}", f"{d.label}, líneas {', '.join(map(str, lineas))}"])
                it.setData(0, _DATO, d)
        if self.refs is None:
            QTreeWidgetItem(self.tree, ["Textos que faltan: usa el botón de arriba", ""])
            return
        falt = cat.missing(self.refs)
        r = QTreeWidgetItem(self.tree, [f"Textos que usa el mod y no existen ({len(falt)})", ""])
        for m in falt[:2000]:
            donde = (f"agregar en {m.owner.name}" if m.owner else "ningún archivo cubre ese ID")
            it = QTreeWidgetItem(r, [str(m.id), f"{donde}; lo usa {m.files[0]}"
                                     + (f" y {len(m.files) - 1} más" if len(m.files) > 1 else "")])
            it.setToolTip(1, "\n".join(m.files[:30]))
            it.setData(0, _DATO, m)
        r.setExpanded(True)
        sin = cat.unused(self.refs)
        r = QTreeWidgetItem(self.tree, [f"Textos del mod que nada nombra ({sum(len(v) for v in sin.values())})",
                                        "pista: la interfaz y los scripts pueden usarlos"])
        for d, ids in sin.items():
            it = QTreeWidgetItem(r, [d.label, f"{len(ids)} IDs: {', '.join(map(str, ids[:8]))}"
                                     + (" …" if len(ids) > 8 else "")])
            it.setData(0, _DATO, d)

    def _revisar(self) -> None:
        idx = self.win.index
        if idx is None:
            return
        from dawn_tool.logs.refs import find_ucs_refs

        def fin(refs) -> None:
            self.refs = refs
            self._llenar_revision()
            self.win.statusBar().showMessage(f"{len(refs)} IDs de texto usados en el mod.")

        self.win._correr(lambda p: find_ucs_refs(idx, None, progress=p), fin, "Buscando los $ID que usa el mod…")

    def _ir(self, it: QTreeWidgetItem, _col: int) -> None:
        dato = it.data(0, _DATO)
        if isinstance(dato, UcsDoc):
            self.cmb.setCurrentIndex(self.cat.docs.index(dato))
        elif isinstance(dato, Missing) and dato.owner is not None:
            self.cmb.setCurrentIndex(self.cat.docs.index(dato.owner))
            self._nuevo(dato.id)
