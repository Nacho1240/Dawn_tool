"""Pestaña «Árbol» (árbol tecnológico, herramienta 9): qué produce cada edificio, qué pide cada cosa y qué
no se puede conseguir."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter,
    QTextBrowser, QTreeWidget,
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
        abajo = QWidget()
        av = QVBoxLayout(abajo)
        av.setContentsMargins(0, 0, 0, 0)
        self.txt = QTextBrowser()
        av.addWidget(self.txt, 1)
        fila = QHBoxLayout()
        self.btn_add = QPushButton("Agregar a este edificio…")
        self.btn_add.clicked.connect(self._agregar_produccion)
        self.btn_quitar = QPushButton("Quitar de su edificio")
        self.btn_quitar.clicked.connect(self._quitar_produccion)
        self.btn_req_add = QPushButton("Agregar requisito…")
        self.btn_req_add.clicked.connect(self._agregar_requisito)
        self.btn_req_cambiar = QPushButton("Cambiar requisito…")
        self.btn_req_cambiar.clicked.connect(self._cambiar_requisito)
        self.btn_req_quitar = QPushButton("Quitar requisito…")
        self.btn_req_quitar.clicked.connect(self._quitar_requisito)
        self.btn_excluir = QPushButton("Agregar exclusión…")
        self.btn_excluir.setToolTip("Que esto quede descartado si se elige otra cosa: una investigación (para "
                                    "cualquier cosa) u otro addon del mismo edificio")
        self.btn_excluir.clicked.connect(self._agregar_exclusion)
        for b in (self.btn_add, self.btn_quitar, self.btn_req_add, self.btn_req_cambiar, self.btn_req_quitar,
                  self.btn_excluir):
            b.setEnabled(False)
            fila.addWidget(b)
        av.addLayout(fila)
        fila = QHBoxLayout()
        self.lbl_cambios = QLabel("Sin cambios pendientes.")
        self.lbl_cambios.setWordWrap(True)
        fila.addWidget(self.lbl_cambios, 1)
        self.btn_guardar = QPushButton("Vista previa y guardar en el parche…")
        self.btn_guardar.setEnabled(False)
        self.btn_guardar.clicked.connect(self._guardar)
        fila.addWidget(self.btn_guardar)
        self.btn_descartar = QPushButton("Descartar cambios")
        self.btn_descartar.setEnabled(False)
        self.btn_descartar.clicked.connect(self._descartar)
        fila.addWidget(self.btn_descartar)
        av.addLayout(fila)
        der.addWidget(abajo)
        split.addWidget(der)
        split.setSizes([600, 600])
        v.addWidget(split, 1)

    def cargar(self) -> None:
        self.tree = None
        self.sesion = None
        raza = self.cmb.currentData()
        self.cmb.clear()
        self.arbol.clear()
        self.problemas.clear()
        self.lbl.setText("Calcula el árbol para ver qué produce cada edificio y qué no se puede conseguir.")
        self._cambios()
        if getattr(self, "_recalcular", False) and self.win.index is not None:
            self._recalcular = False
            self._raza_tras_calcular = raza
            self._calcular()

    def _calcular(self) -> None:
        idx = self.win.index
        if idx is None:
            return
        from dawn_tool.attrib.squads import load_texts
        self.btn.setEnabled(False)

        def fin(tr) -> None:
            from dawn_tool.tech.edit import TreeEditSession
            self.btn.setEnabled(True)
            self.tree = tr
            self.sesion = TreeEditSession(idx, tr)
            self.cmb.blockSignals(True)
            self.cmb.clear()
            for race in sorted(tr.races):
                self.cmb.addItem(race, race)
            antes = getattr(self, "_raza_tras_calcular", None)
            if antes and self.cmb.findData(antes) >= 0:
                self.cmb.setCurrentIndex(self.cmb.findData(antes))
            self._raza_tras_calcular = None
            self.cmb.blockSignals(False)
            self._mostrar()
            self._cambios()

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
        fatales = tr.fatal()
        if fatales:
            # de todo el mod, no solo de esta raza: uno solo basta para que el juego no arranque
            raiz = QTreeWidgetItem(self.problemas, [f"Hacen que el juego no arranque ({len(fatales)})", ""])
            raiz.setForeground(0, _MAL)
            for path, r in fatales:
                motivo = (f"Requiere {', '.join(r.absent)}, que no existe («Fatal Data Error» al arrancar). "
                          "Quita o cambia ese requisito.")
                if r.leftover:
                    motivo += " Está en una ranura vacía que conservó el campo: quitarlo otra vez la limpia."
                it = QTreeWidgetItem(raiz, [tr.label(path), motivo])
                it.setData(0, _RUTA, path)
                it.setToolTip(1, motivo)
                it.setForeground(0, _MAL)
            raiz.setExpanded(True)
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
        padre = it.parent().data(0, _RUTA) if it is not None and it.parent() is not None and \
            it.treeWidget() is self.arbol else None
        self._sel, self._sel_padre = (path if tr and path in tr.nodes else None), padre
        n = tr.nodes.get(path) if tr and path else None
        self.btn_add.setEnabled(bool(n) and n.kind == T.EDIFICIO)
        self.btn_quitar.setEnabled(bool(n) and bool(padre))
        for b in (self.btn_req_add, self.btn_req_cambiar, self.btn_req_quitar, self.btn_excluir):
            b.setEnabled(bool(n))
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

    # ---------------------------------------------------------------- edición

    def _elegir_nodo(self, titulo: str, kinds: tuple[str, ...], excluir: set[str] = frozenset()) -> str | None:
        """Lista para elegir un nodo: los de la raza elegida primero, después los demás."""
        tr, race = self.tree, self.cmb.currentData()
        nodos = [n for n in tr.nodes.values() if n.kind in kinds and n.path not in excluir]
        nodos.sort(key=lambda n: (n.race != race, n.race, tr.label(n.path).lower()))
        etiquetas = [f"{tr.label(n.path)}  [{n.race or '?'} · {_TIPO[n.kind]}]" for n in nodos]
        if not etiquetas:
            QMessageBox.information(self, "Dawn Tool", "No hay nada que elegir.")
            return None
        elegido, ok = QInputDialog.getItem(self, "Dawn Tool", titulo, etiquetas, 0, True)
        if not ok or elegido not in etiquetas:
            return None
        return nodos[etiquetas.index(elegido)].path

    def _hacer(self, fn, *args) -> None:
        try:
            fn(*args)
        except Exception as e:
            QMessageBox.warning(self, "Dawn Tool", str(e))
            return
        self._cambios()
        self._mostrar()

    def _agregar_produccion(self) -> None:
        b = self._sel
        if not b:
            return
        tipo, ok = QInputDialog.getItem(self, "Dawn Tool", "¿Qué agregar al edificio?",
                                        ["squad", "investigación", "addon"], 0, False)
        if not ok:
            return
        kind = {"squad": T.SQUAD, "investigación": T.INVESTIGACION, "addon": T.ADDON}[tipo]
        item = self._elegir_nodo(f"{tipo.capitalize()} que producirá {self.tree.label(b)}:", (kind,),
                                 set(self.tree.nodes[b].produces))
        if not item:
            return
        motivos = self.sesion.playability_warnings(item)
        if motivos and QMessageBox.warning(
                self, "Dawn Tool",
                f"{self.tree.label(item)} no parece una unidad jugable:\n\n- " + "\n- ".join(motivos) +
                "\n\nSuele ser una pieza de una escena o de un script que el mod dejó en los datos. Crearla "
                "desde un edificio puede cerrar el juego. ¿Agregarla igual?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._hacer(self.sesion.add_production, b, item)

    def _quitar_produccion(self) -> None:
        if self._sel and self._sel_padre:
            self._hacer(self.sesion.remove_production, self._sel_padre, self._sel)

    def _elegir_requisito(self, titulo: str, solo_editables: bool) -> int | None:
        from dawn_tool.patch.recipes import get_field
        from dawn_tool.tech.edit import REQ_LABEL, REQ_TYPES, TARGET_FIELDS
        sobrantes = set() if solo_editables else set(self.sesion.leftover_slots(self._sel))
        slots = [(k, t, r) for k, t, r in self.sesion.requirement_slots(self._sel)
                 if (t not in ("required_none", "?") and (not solo_editables or t in REQ_TYPES)) or k in sobrantes]
        if not slots:
            QMessageBox.information(self, "Dawn Tool", "No tiene requisitos que se puedan cambiar así.")
            return None
        etiquetas = []
        for k, t, tabla in slots:   # tal como está en la sesión, con los cambios sin guardar
            destinos = [v for c in sorted(TARGET_FIELDS) if isinstance(v := get_field(tabla, c), str) and v.strip()]
            nombre = "vacío, pero con campos que el juego lee" if k in sobrantes else REQ_LABEL.get(t, t)
            etiquetas.append(f"{k}: {nombre}" + (f" — {', '.join(destinos)}" if destinos else ""))
        elegido, ok = QInputDialog.getItem(self, "Dawn Tool", titulo, etiquetas, 0, False)
        return slots[etiquetas.index(elegido)][0] if ok else None

    def _cambiar_requisito(self) -> None:
        from dawn_tool.tech.edit import REQ_TYPES
        if not self._sel:
            return
        k = self._elegir_requisito("Requisito a cambiar:", True)
        if k is None:
            return
        tipo = dict((x, t) for x, t, _r in self.sesion.requirement_slots(self._sel))[k]
        destino = self._elegir_nodo("Nuevo destino del requisito:", (REQ_TYPES[tipo][1],))
        if destino:
            self._hacer(self.sesion.set_requirement_target, self._sel, k, destino)

    def _quitar_requisito(self) -> None:
        if not self._sel:
            return
        k = self._elegir_requisito("Requisito a quitar:", False)
        if k is not None:
            self._hacer(self.sesion.remove_requirement, self._sel, k)

    def _agregar_requisito(self) -> None:
        from dawn_tool.tech.edit import REQ_LABEL, REQ_TYPES
        if not self._sel:
            return
        tipos = list(REQ_TYPES)
        elegido, ok = QInputDialog.getItem(self, "Dawn Tool", "Tipo de requisito:",
                                           [REQ_LABEL[t] for t in tipos], 0, False)
        if not ok:
            return
        tipo = tipos[[REQ_LABEL[t] for t in tipos].index(elegido)]
        destino = self._elegir_nodo("¿Qué tiene que tener el jugador?", (REQ_TYPES[tipo][1],))
        if destino:
            self._hacer(self.sesion.add_requirement, self._sel, tipo, destino)

    def _agregar_exclusion(self) -> None:
        if not self._sel:
            return
        n = self.tree.nodes[self._sel]
        kinds = (T.INVESTIGACION, T.ADDON) if n.kind == T.ADDON else (T.INVESTIGACION,)
        destino = self._elegir_nodo(f"¿Qué descarta a {self.tree.label(self._sel)} si se elige?", kinds,
                                    {self._sel})
        if not destino:
            return
        d = self.tree.nodes[destino]
        mutuo = False
        # al revés solo se puede si esto es una investigación o si los dos son addons
        if n.kind == T.INVESTIGACION or (n.kind == T.ADDON and d.kind == T.ADDON):
            r = QMessageBox.question(
                self, "Dawn Tool", f"¿En los dos sentidos? (si se elige {self.tree.label(self._sel)}, también se "
                f"descarta {self.tree.label(destino)})")
            mutuo = r == QMessageBox.StandardButton.Yes
        self._hacer(lambda: self.sesion.add_exclusion(self._sel, destino, mutual=mutuo))

    def _cambios(self) -> None:
        s = getattr(self, "sesion", None)
        n = len(s.changes) if s else 0
        self.btn_guardar.setEnabled(n > 0)
        self.btn_descartar.setEnabled(n > 0)
        if not n:
            self.lbl_cambios.setText("Sin cambios pendientes.")
            return
        lista = "; ".join(c.description for c in s.changes[-5:])
        self.lbl_cambios.setText(f"{n} cambios sin guardar: {lista}" + (" …" if n > 5 else "") +
                                 ". Los requisitos cambiados se reflejan en el análisis al guardar.")

    def _descartar(self) -> None:
        self._recalcular = False
        idx = self.win.index
        if idx is None:
            return
        self._raza_tras_calcular = self.cmb.currentData()
        self.sesion = None
        self._cambios()
        self._calcular()   # la sesión cambió el árbol en memoria: se vuelve a leer

    def _guardar(self) -> None:
        if not self.sesion or not self.sesion.changes or not self.win.asegurar_parche():
            return
        from dawn_tool.gui import changes
        from dawn_tool.patch import PatchMod
        try:
            plan = self.sesion.plan(PatchMod.for_index(self.win.index))
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        lista = "".join(f"<li>{c.description}</li>" for c in self.sesion.changes)
        if changes.confirmar_plan(self, "Guardar los cambios del árbol",
                                  f"Se guardan {len(self.sesion.changes)} cambios en el mod de parches, con una "
                                  f"receta. El mod original no se toca.<ul>{lista}</ul>", plan):
            self._recalcular = True
            self.win.aplicar(plan)
