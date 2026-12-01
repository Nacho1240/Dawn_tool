"""Pestaña «Árbol» (árbol tecnológico, herramienta 9): qué produce cada edificio, qué pide cada cosa y qué
no se puede conseguir."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSplitter, QTextBrowser, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.tech import tree as T

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_RUTA = Qt.ItemDataRole.UserRole
_OK, _MAL, _GRIS = QColor("#2e7d32"), QColor("#c62828"), QColor("#757575")
_TIPO = {T.EDIFICIO: "edificio", T.SQUAD: "squad", T.INVESTIGACION: "investigación", T.ADDON: "addon"}


class TechTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.tree: T.TechTree | None = None
        self.ok: set[str] = set()
        self.malos: dict[str, T.Unreachable] = {}
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        self.btn = QPushButton("Calcular el árbol tecnológico")
        self.btn.setToolTip("Lee edificios, squads, investigaciones, addons y requisitos de todo el mod (unos "
                            "segundos)")
        self.btn.clicked.connect(self._calcular)
        h.addWidget(self.btn)
        h.addWidget(QLabel("Raza:"))
        self.cmb = QComboBox()
        self.cmb.setMinimumWidth(200)
        self.cmb.currentIndexChanged.connect(lambda _i: self._mostrar())
        h.addWidget(self.cmb)
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("Filtrar por nombre")
        self.txt_filtro.textChanged.connect(lambda _t: self._filtrar())
        h.addWidget(self.txt_filtro, 1)
        v.addLayout(h)
        self.lbl = QLabel("Calcula el árbol para ver qué produce cada edificio y qué no se puede conseguir.")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.arbol = QTreeWidget()
        self.arbol.setHeaderLabels(["Edificios y lo que producen", "Tipo"])
        self.arbol.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.arbol.currentItemChanged.connect(lambda cur, _p: self._detalle(cur))
        self.arbol.itemDoubleClicked.connect(self._abrir)
        split.addWidget(self.arbol)
        der = QSplitter(Qt.Orientation.Vertical)
        self.problemas = QTreeWidget()
        self.problemas.setHeaderLabels(["Lo que no se puede conseguir", "Por qué"])
        self.problemas.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.problemas.currentItemChanged.connect(lambda cur, _p: self._detalle(cur))
        self.problemas.itemDoubleClicked.connect(self._abrir)
        der.addWidget(self.problemas)
        self.txt = QTextBrowser()
        der.addWidget(self.txt)
        split.addWidget(der)
        split.setSizes([600, 600])
        v.addWidget(split, 1)

    def cargar(self) -> None:
        self.tree = None
        self.cmb.clear()
        self.arbol.clear()
        self.problemas.clear()
        self.lbl.setText("Calcula el árbol para ver qué produce cada edificio y qué no se puede conseguir.")

    def _calcular(self) -> None:
        idx = self.win.index
        if idx is None:
            return
        from dawn_tool.attrib.squads import load_texts
        self.btn.setEnabled(False)

        def fin(tr) -> None:
            self.btn.setEnabled(True)
            self.tree = tr
            self.cmb.blockSignals(True)
            self.cmb.clear()
            for race in sorted(tr.races):
                self.cmb.addItem(race, race)
            self.cmb.blockSignals(False)
            self._mostrar()

        self.win._correr(lambda p: T.build(idx, load_texts(idx.resolved), progress=p), fin,
                         "Calculando el árbol tecnológico…")

    # ---------------------------------------------------------------- mostrar

    def _item(self, padre, path: str, extra: str = "") -> QTreeWidgetItem:
        n = self.tree.nodes.get(path)
        it = QTreeWidgetItem(padre, [self.tree.label(path) + extra, _TIPO.get(n.kind, "") if n else ""])
        it.setData(0, _RUTA, path)
        m = self.malos.get(path)
        if path in self.ok:
            it.setForeground(0, _OK)
        elif m is not None:
            it.setForeground(0, _GRIS if m.category != T.ERROR else _MAL)
            it.setToolTip(0, m.reason)
        return it

    def _mostrar(self) -> None:
        self.arbol.clear()
        self.problemas.clear()
        race = self.cmb.currentData()
        tr = self.tree
        if tr is None or not race:
            return
        self.ok, malos = tr.reachable(race)
        self.malos = {m.path: m for m in malos}
        inicio = set(tr.races.get(race, {}).get("starting", []))
        edificios = sorted((n for n in tr.of_race(race) if n.kind == T.EDIFICIO and (n.produces or
                            n.path.startswith(tr.races[race]["building_path"]))),
                           key=lambda n: (n.path not in inicio, tr.label(n.path).lower()))
        for e in edificios:
            it = self._item(self.arbol, e.path, "  (inicio)" if e.path in inicio else "")
            for p in e.produces:
                self._item(it, p)
            for ref in e.broken_refs:
                hijo = QTreeWidgetItem(it, [f"{ref}  (no existe)", ""])
                hijo.setForeground(0, _MAL)
        cats = {T.ERROR: [], T.INVOCADA: [], T.SIN_USO: [], T.CAMPANA: []}
        for m in malos:
            cats[m.category].append(m)
        for cat, titulo in ((T.ERROR, "No se pueden conseguir"), (T.INVOCADA, "Las crea una habilidad o un script"),
                            (T.SIN_USO, "Investigaciones y addons que ningún edificio tiene (sin usar)"),
                            (T.CAMPANA, "Versiones de campaña o escenario")):
            raiz = QTreeWidgetItem(self.problemas, [f"{titulo} ({len(cats[cat])})", ""])
            for m in sorted(cats[cat], key=lambda m: tr.label(m.path).lower()):
                it = QTreeWidgetItem(raiz, [tr.label(m.path), m.reason])
                it.setData(0, _RUTA, m.path)
                it.setToolTip(1, m.reason)
                if cat == T.ERROR:
                    it.setForeground(0, _MAL)
            raiz.setExpanded(cat == T.ERROR)
        rotos = sum(len(n.broken_refs) for n in tr.of_race(race))
        self.lbl.setText(f"{race}: {len(self.ok)} cosas se pueden conseguir; {len(cats[T.ERROR])} no, "
                         f"{len(cats[T.INVOCADA])} las crea una habilidad o un script, {len(cats[T.SIN_USO])} están "
                         f"sin usar y {len(cats[T.CAMPANA])} son de campaña. {rotos} referencias a archivos que no "
                         f"existen. Se supone que los constructores "
                         f"levantan todos los edificios de {tr.races[race]['building_path']} (sin comprobar en el "
                         f"juego). Doble clic abre el archivo. ({tr.seconds:.1f} s)")
        self._filtrar()

    def _filtrar(self) -> None:
        f = self.txt_filtro.text().strip().lower()
        for i in range(self.arbol.topLevelItemCount()):
            top = self.arbol.topLevelItem(i)
            hijos = [top.child(k) for k in range(top.childCount())]
            visibles = [c for c in hijos if not f or f in c.text(0).lower()]
            for c in hijos:
                c.setHidden(bool(f) and c not in visibles)
            top.setHidden(bool(f) and f not in top.text(0).lower() and not visibles)

    def _detalle(self, it: QTreeWidgetItem | None) -> None:
        path = it.data(0, _RUTA) if it else None
        tr = self.tree
        if not path or tr is None or path not in tr.nodes:
            self.txt.clear()
            return
        n = tr.nodes[path]
        import html
        e = html.escape
        partes = [f"<h3>{e(tr.label(path))}</h3><p>{e(_TIPO[n.kind])} · {e(path)}</p>"]
        m = self.malos.get(path)
        if m is not None:
            partes.append(f"<p style='color:#c62828'><b>{e(m.category)}:</b> {e(m.reason)}</p>")
        if n.produced_by:
            partes.append("<p><b>Lo producen:</b> " + e(", ".join(tr.label(b) for b in n.produced_by)) + "</p>")
        if n.member_of:
            partes.append("<p><b>Es parte de:</b> " + e(", ".join(tr.label(b) for b in n.member_of)) + "</p>")
        if n.requires:
            filas = "".join(f"<li>{e(r.describe(tr.label))}" + (" <i>(se muestra en el juego)</i>" if r.display
                                                                 else "") + "</li>" for r in n.requires)
            partes.append(f"<p><b>Requisitos:</b></p><ul>{filas}</ul>")
        if n.produces:
            partes.append("<p><b>Produce:</b> " + e(", ".join(tr.label(x) for x in n.produces)) + "</p>")
        if n.summoned_by:
            partes.append("<p><b>Lo nombran:</b> " + e(", ".join(n.summoned_by[:10])) + "</p>")
        self.txt.setHtml("".join(partes))

    def _abrir(self, it: QTreeWidgetItem, _col: int) -> None:
        path = it.data(0, _RUTA)
        if isinstance(path, str):
            self.win.ir_a(path)
