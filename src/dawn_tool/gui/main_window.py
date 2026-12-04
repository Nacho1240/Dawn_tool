"""Ventana principal de Dawn Tool: barra del mod arriba y herramientas agrupadas en un panel lateral."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, QStringListModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from dawn_tool import __version__, config
from dawn_tool.formats.rgd import RgdFile, RgdTable, RgdType
from dawn_tool.formats.rgd_dict import RgdDictionary
from dawn_tool.gui.worker import Task, start
from dawn_tool.index.dictionary import build_dictionary
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import list_modules, resolve
from dawn_tool.patch import PatchMod, base_of, is_patch
from dawn_tool.search import Query, search

_SEV_COLOR = {"error": QColor("#c62828"), "aviso": QColor("#ef6c00"), "info": QColor("#546e7a")}
_TYPE_NAME = {RgdType.FLOAT: "número", RgdType.INT: "entero", RgdType.BOOL: "sí/no",
              RgdType.STRING: "texto", RgdType.WSTRING: "texto UTF-16", RgdType.TABLE: "tabla"}


def _ro(text: object) -> QTableWidgetItem:
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


def _fmt(v: object) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, bool):
        return "sí" if v else "no"
    return str(v)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Dawn Tool {__version__} — Dark Crusade")
        self.resize(1280, 800)
        self.cfg = config.load()
        self.index: Index | None = None
        self.dic: RgdDictionary | None = None
        self._tasks: list[Task] = []
        self._seleccionar: str | None = None

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addLayout(self._barra())
        self.nav = self._navegacion()
        from dawn_tool.gui.watcher import ModWatcher
        self.watcher = ModWatcher(self)
        self.watcher.changed.connect(self._cambio_externo)
        self._abierto_en = 0.0
        lay.addWidget(self.nav, 1)
        self.setCentralWidget(central)

        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)
        self._cargar_mods()
        self._habilitar(False)

    # -------------------------------------------------------------- navegación

    def _navegacion(self):
        """Arma el panel lateral: las herramientas agrupadas por tarea (etapa 10)."""
        from dawn_tool.gui.bulk_tab import BulkTab
        from dawn_tool.gui.conflicts_dialog import ConflictsDialog
        from dawn_tool.gui.damage_tab import DamageTab
        from dawn_tool.gui.damaged_dialog import DamagedDialog
        from dawn_tool.gui.dictionary_dialog import DictionaryDialog
        from dawn_tool.gui.errors_tab import ErrorsTab
        from dawn_tool.gui.nav import DialogPage, Navigator
        from dawn_tool.gui.pack_dialog import PackDialog
        from dawn_tool.gui.patch_tab import PatchTab
        from dawn_tool.gui.tech_tab import TechTab
        from dawn_tool.gui.texts_tab import TextsTab
        from dawn_tool.gui.textures_tab import TexturesTab
        from dawn_tool.gui.translate_tab import TranslateTab
        from dawn_tool.gui.transplant_tab import TransplantTab
        from dawn_tool.gui.versions_dialog import VersionsDialog

        nav = Navigator()
        self.nav = nav
        from dawn_tool.gui.home_page import HomePage
        self.pag_resumen = nav.add("Mod", "Inicio", HomePage(self, self._tab_resumen()),
                                   "El estado del mod de un vistazo y las tareas más comunes.", needs_mod=False)
        self.tab_patch = nav.add("Mod", "Parche", PatchTab(self),
                                 "El mod de parches donde se guardan todos los cambios: recetas, volver a aplicarlas y reparar.")
        from dawn_tool.gui.history_page import HistoryPage
        self.pag_hist = nav.add("Mod", "Historial de cambios", HistoryPage(self),
                                "Todo lo que escribió Dawn Tool, con su respaldo; deshace cualquier cambio.",
                                needs_mod=False)
        self.pag_archivos = nav.add("Explorar", "Archivos", self._tab_archivos(),
                                    "Todos los archivos del mod, sus versiones y los campos de cada RGD.")
        self.pag_buscar = nav.add("Explorar", "Buscar", self._tab_buscar(),
                                  "Busca un texto, campo, ruta o número en todo el mod.")
        self.tab_tex = nav.add("Explorar", "Texturas", TexturesTab(self),
                               "Revisa las texturas que piden los modelos y dice cuáles faltan y por qué.")
        self.pag_dic = nav.add("Explorar", "Diccionario de campos", DialogPage(lambda: DictionaryDialog(self)),
                               "Cuántos campos de los RGD tienen nombre; aprende nombres nuevos o prueba uno a mano.")
        self.tab_dano = nav.add("Balance", "Daño de una unidad", DamageTab(self),
                                "Las armas de una unidad y su daño; cambia el daño en % con vista previa.")
        self.tab_bulk = nav.add("Balance", "Edición masiva", BulkTab(self),
                                "Cambia una estadística en muchas armas, entidades o squads a la vez.")
        self.tab_arbol = nav.add("Unidades", "Árbol tecnológico", TechTab(self),
                                 "Qué produce cada edificio y qué requiere cada cosa; agrega, quita o cambia requisitos.")
        self.tab_tras = nav.add("Unidades", "Clonar y trasplantar", TransplantTab(self),
                                "Copia una unidad de otro mod a este, o clona una de este con otro nombre.")
        self.tab_txt = nav.add("Textos", "Textos (.ucs)", TextsTab(self),
                               "Los textos del juego: editar, agregar con un ID libre y revisar los que faltan.")
        self.tab_trad = nav.add("Textos", "Traducción", TranslateTab(self),
                                "Qué falta traducir, qué cambió en el original y sugerencias.")
        self.tab_err = nav.add("Probar", "Errores del juego", ErrorsTab(self),
                               "Lanza el juego con el mod y explica el log: causa y qué hacer.", needs_mod=False)
        self.pag_dan = nav.add("Probar", "Archivos dañados", DialogPage(lambda: DamagedDialog(self)),
                               "Modelos, texturas, eventos o sonidos que el juego no puede leer.")
        self.pag_ver = nav.add("Publicar", "Comparar versiones", DialogPage(lambda: VersionsDialog(self)),
                               "Qué cambió entre dos versiones del mod: archivos, campos, textos, unidades y recetas.",
                               needs_mod=False)
        self.pag_conf = nav.add("Publicar", "Conflictos con otro mod", DialogPage(lambda: ConflictsDialog(self)),
                                "Qué archivos y campos cambian este mod y otro instalado, y cuáles chocan.")
        self.pag_pack = nav.add("Publicar", "Empaquetar", DialogPage(lambda: PackDialog(self)),
                                "Valida el .module y arma, en otra carpeta, una copia del mod con un SGA.")
        nav.show_page(self.pag_resumen)
        return nav

    # ------------------------------------------------------------ barra superior

    def _barra(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.addWidget(QLabel("Juego:"))
        self.lbl_juego = QLabel()
        self.lbl_juego.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        h.addWidget(self.lbl_juego, 1)
        b = QPushButton("Cambiar…")
        b.clicked.connect(self._elegir_juego)
        h.addWidget(b)
        h.addSpacing(16)
        h.addWidget(QLabel("Mod:"))
        self.cmb_mod = QComboBox()
        self.cmb_mod.setMinimumWidth(280)
        h.addWidget(self.cmb_mod)
        self.btn_abrir = QPushButton("Abrir mod")
        self.btn_abrir.clicked.connect(self._abrir)
        h.addWidget(self.btn_abrir)
        h.addSpacing(16)
        self.btn_deshacer = QPushButton("Deshacer el último cambio")
        self.btn_deshacer.setToolTip("Deshace lo último que Dawn Tool escribió en este mod. Para elegir otro "
                                     "cambio, ve a «Historial de cambios».")
        self.btn_deshacer.clicked.connect(self.deshacer_ultimo)
        self.btn_deshacer.setEnabled(False)
        h.addWidget(self.btn_deshacer)
        return h

    def _cargar_mods(self) -> None:
        g = self.cfg.game_dir
        if g is None or not config.is_game_dir(g):
            sug = config.detect_game_dirs()
            self.lbl_juego.setText("(sin elegir)" + (f" — detectado: {sug[0]}" if sug else ""))
            self.cmb_mod.clear()
            self.btn_abrir.setEnabled(False)
            return
        self.lbl_juego.setText(str(g))
        self.cmb_mod.clear()
        for m in list_modules(g):
            if m.playable is False or is_patch(m.name):
                continue  # el mod de parches se abre a través de su mod original
            ui = m.ui_name or ""
            texto = m.name if not ui or ui.startswith("$") else f"{m.name} — {ui}"
            self.cmb_mod.addItem(texto, m.name)
        if self.cfg.mod:
            i = self.cmb_mod.findData(base_of(self.cfg.mod) or self.cfg.mod, flags=Qt.MatchFlag.MatchFixedString)
            if i >= 0:
                self.cmb_mod.setCurrentIndex(i)
        self.btn_abrir.setEnabled(self.cmb_mod.count() > 0)
        if hasattr(self, "pag_resumen") and self.index is None:
            self.pag_resumen.refresh()

    def _elegir_juego(self) -> None:
        inicio = str(self.cfg.game_dir or (config.detect_game_dirs() or [Path.home()])[0])
        d = QFileDialog.getExistingDirectory(self, "Carpeta de Dark Crusade", inicio)
        if not d:
            return
        p = Path(d)
        if not config.is_game_dir(p):
            QMessageBox.warning(self, "Dawn Tool", f"{p} no parece una instalación de Dark Crusade "
                                                   f"(falta {config.GAME_EXE} o DXP2.module).")
            return
        self.cfg.game_dir = p
        config.save(self.cfg)
        self._cargar_mods()

    # --------------------------------------------------------------- abrir mod

    def _abrir(self) -> None:
        mod = self.cmb_mod.currentData()
        g = self.cfg.game_dir
        if not mod or g is None:
            return
        self.cfg.mod = mod
        config.save(self.cfg)
        if self.index:
            self.index.close()
            self.index = None
        self._habilitar(False)
        self.btn_abrir.setEnabled(False)

        def trabajo(progress):
            # Si el mod tiene mod de parches, se abre ese: lo incluye y es donde se escribe (B1).
            parche = PatchMod(g, mod)
            r = resolve(g, parche.name if parche.exists() else mod)
            idx = Index.build(r, progress=progress)
            progress("diccionario de nombres", 0, 0)
            return idx, build_dictionary(idx)

        self._correr(trabajo, self._abierto, f"Abriendo {mod}…")

    def _abierto(self, res) -> None:
        self.index, self.dic = res
        self.btn_abrir.setEnabled(True)
        self._habilitar(True)
        self._llenar_resumen()
        self._llenar_archivos()
        self.tab_dano.cargar()
        self.tab_tex.cargar()
        self.tab_err.cargar()
        self.tab_patch.cargar()
        self.tab_bulk.cargar()
        self.tab_txt.cargar()
        self.tab_trad.cargar()
        self.tab_arbol.cargar()
        self.tab_tras.cargar()
        for pag in (self.pag_dic, self.pag_pack, self.pag_dan, self.pag_conf, self.pag_ver):
            pag.reset(self.index.resolved.name)
        self.pag_resumen.refresh()
        self.pag_hist.cargar()
        self._minis.clear()
        self.watcher.watch(self.index.resolved)
        self._abierto_en = time.monotonic()
        if self._seleccionar:
            self.tab_dano._unidad(self._seleccionar)
            self._seleccionar = None
        st = self.index.stats()
        self.statusBar().showMessage(f"{self.index.resolved.name}: {st['rutas']} archivos, "
                                     f"{st['pisadas']} pisados por otro ({st['segundos']} s).")

    def recargar(self, seleccionar: str | None = None) -> None:
        """Vuelve a abrir el mod (después de escribir) y, si se pide, vuelve a la unidad."""
        self._seleccionar = seleccionar
        self._abrir()

    def _cambio_externo(self, path: str) -> None:
        """Algo cambió en las carpetas del mod. Si no fue Dawn Tool (que ya recarga), se recarga."""
        if self._tasks or time.monotonic() - self._abierto_en < 3 or not self.index:
            return
        self.statusBar().showMessage(f"Cambió {path} por fuera de Dawn Tool; se vuelve a abrir el mod…")
        self.recargar(seleccionar=getattr(self.tab_dano, "unit", None))

    def asegurar_parche(self) -> bool:
        """True si el mod abierto ya es el de parches. Si no, ofrece crearlo (y recarga)."""
        if not self.index:
            return False
        if PatchMod.for_index(self.index) is not None:
            return True
        base = self.index.resolved.name
        parche = PatchMod(self.index.resolved.game_dir, base)
        from dawn_tool.gui import changes
        try:
            plan = parche.plan_create()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return False
        texto = (f"Dawn Tool no escribe en el mod original. Para guardar cambios se crea el mod de parches "
                 f"<b>{parche.name}</b>: requiere a {base} y guarda solo los archivos cambiados, así que el "
                 f"original queda intacto y los cambios sobreviven a una actualización del mod. Para jugar con los "
                 f"cambios, elige ese mod en el juego. Después de crearlo, repite la acción.")
        if changes.confirmar_plan(self, "Crear el mod de parches", texto, plan, boton="Crear el mod de parches"):
            self.aplicar(plan)
        return False

    def aplicar(self, plan) -> None:
        """Aplica un plan (con respaldo) y vuelve a abrir el mod."""
        try:
            t = plan.apply()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        self.statusBar().showMessage(f"Guardado: {t.description}. Se puede deshacer con «Deshacer el último "
                                     "cambio» o desde «Historial de cambios».")
        self.recargar(seleccionar=getattr(self.tab_dano, "unit", None))

    def deshacer_ultimo(self) -> None:
        """Deshace el cambio aplicado más nuevo del mod abierto (y los que dependan de él, que no hay)."""
        from dawn_tool.gui import changes
        from dawn_tool.safety.transaction import ESTADO_APLICADA, list_transactions
        todas = list_transactions()
        suyas = [t for t in changes.del_mod(self.index, todas) if t.status == ESTADO_APLICADA]
        if not suyas:
            QMessageBox.information(self, "Dawn Tool", "Dawn Tool no hizo cambios en este mod que se puedan deshacer.")
            return
        if changes.deshacer(self, changes.cadena(suyas[0], todas)):
            self.despues_de_deshacer()

    def despues_de_deshacer(self) -> None:
        self.statusBar().showMessage("Cambio deshecho; se vuelve a abrir el mod…")
        if self.index is not None:
            self.recargar(seleccionar=getattr(self.tab_dano, "unit", None))  # al abrirse, refresca el historial
        else:
            self.pag_hist.cargar()

    def _habilitar(self, on: bool) -> None:
        self.nav.set_mod_open(on)
        self.btn_deshacer.setEnabled(on)

    def _correr(self, fn, ok, mensaje: str) -> None:
        self.statusBar().showMessage(mensaje)
        self.progress.setRange(0, 0)
        self.progress.show()
        t = Task(fn)

        def prog(texto: str, a: int, b: int) -> None:
            self.progress.setRange(0, b)
            self.progress.setValue(a)
            self.statusBar().showMessage(f"{mensaje} {texto}")

        def fin(res) -> None:
            self.progress.hide()
            self._tasks.remove(t)
            ok(res)

        def error(msg: str, traza: str) -> None:
            self.progress.hide()
            self._tasks.remove(t)
            self.btn_abrir.setEnabled(True)
            self.statusBar().showMessage("Error")
            box = QMessageBox(QMessageBox.Icon.Critical, "Dawn Tool", msg, parent=self)
            box.setDetailedText(traza)
            box.exec()

        t.signals.progress.connect(prog)
        t.signals.done.connect(fin)
        t.signals.failed.connect(error)
        self._tasks.append(t)
        start(t)

    # ------------------------------------------------------------------ resumen

    def _tab_resumen(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.lbl_cadena = QLabel()
        self.lbl_cadena.setWordWrap(True)
        v.addWidget(self.lbl_cadena)
        v.addWidget(QLabel("<b>Problemas encontrados</b>"))
        self.lst_problemas = QListWidget()
        self.lst_problemas.setWordWrap(True)
        v.addWidget(self.lst_problemas, 1)
        v.addWidget(QLabel("<b>Orígenes de archivos</b> (el primero que tiene un archivo es el que gana)"))
        self.tbl_origenes = QTableWidget(0, 5)
        self.tbl_origenes.setHorizontalHeaderLabels(["#", "Módulo", "Clave", "Archivos", "Ruta"])
        self.tbl_origenes.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tbl_origenes.verticalHeader().hide()
        v.addWidget(self.tbl_origenes, 2)
        return w

    def _diccionario(self) -> None:
        self.nav.show_page(self.pag_dic)
        self._dlg_dic = self.pag_dic.ensure()

    def _empaquetar(self) -> None:
        self.nav.show_page(self.pag_pack)
        self._dlg_pack = self.pag_pack.ensure()

    def _danados(self) -> None:
        self.nav.show_page(self.pag_dan)
        self._dlg_dan = self.pag_dan.ensure()

    def _conflictos(self) -> None:
        self.nav.show_page(self.pag_conf)
        self._dlg_conf = self.pag_conf.ensure()

    def _versiones(self) -> None:
        self.nav.show_page(self.pag_ver)
        self._dlg_ver = self.pag_ver.ensure()

    def _llenar_resumen(self) -> None:
        idx = self.index
        r = idx.resolved
        variables = ", ".join(f"{k} = {v}" for k, v in r.variables.items())
        aviso = "" if r.priority_verified else (
            "<br><i>El orden entre carpetas sueltas y archivos .sga no está comprobado en el juego: "
            "en «Archivos» se muestran todas las versiones de cada archivo.</i>")
        self.lbl_cadena.setText(f"<b>{r.name}</b>: {' → '.join(m.name for m in r.modules)}<br>"
                                f"Idioma: {r.language} · {variables}{aviso}")
        self.lst_problemas.clear()
        if not r.issues:
            self.lst_problemas.addItem("No se encontraron problemas en los .module.")
        for i in sorted(r.issues, key=lambda x: {"error": 0, "aviso": 1}.get(x.severity, 2)):
            it = QListWidgetItem(f"[{i.severity}] {i.message}")
            it.setForeground(_SEV_COLOR.get(i.severity, QColor("black")))
            self.lst_problemas.addItem(it)
        for si in idx.sources:
            if si.error:
                it = QListWidgetItem(f"[error] No se pudo leer {si.spec.path}: {si.error}")
                it.setForeground(_SEV_COLOR["error"])
                self.lst_problemas.addItem(it)
        t = self.tbl_origenes
        t.setRowCount(len(idx.sources))
        for row, si in enumerate(idx.sources):
            estado = str(si.count) if si.spec.exists else "no existe"
            for col, val in enumerate([si.rank + 1, si.spec.module, si.spec.key, estado, si.spec.path]):
                item = _ro(val)
                if not si.spec.exists:
                    item.setForeground(QColor("#9e9e9e"))
                t.setItem(row, col, item)
        t.resizeColumnsToContents()

    # ----------------------------------------------------------------- archivos

    def _tab_archivos(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("Filtrar rutas (por ejemplo attrib/weapon/chaos o *.rgd)")
        v.addWidget(self.txt_filtro)
        split = QSplitter()
        self.model_rutas = QStringListModel()
        self.proxy_rutas = QSortFilterProxyModel()
        self.proxy_rutas.setSourceModel(self.model_rutas)
        self.proxy_rutas.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.txt_filtro.textChanged.connect(self._filtrar)
        self.lst_rutas = QListView()
        self.lst_rutas.setModel(self.proxy_rutas)
        self.lst_rutas.setUniformItemSizes(True)
        self.lst_rutas.selectionModel().currentChanged.connect(lambda cur, _prev: self._mostrar(cur.data()))
        split.addWidget(self.lst_rutas)

        der = QWidget()
        dv = QVBoxLayout(der)
        fila = QHBoxLayout()
        self.lbl_archivo = QLabel()
        self.lbl_archivo.setWordWrap(True)
        fila.addWidget(self.lbl_archivo, 1)
        self.btn_origen = QPushButton("De dónde sale cada valor")
        self.btn_origen.setEnabled(False)
        self.btn_origen.clicked.connect(self._origenes)
        fila.addWidget(self.btn_origen)
        self.btn_3d = QPushButton("Ver en 3D")
        self.btn_3d.setEnabled(False)
        self.btn_3d.clicked.connect(self._ver_3d)
        fila.addWidget(self.btn_3d)
        self.lbl_mini = QLabel()
        self.lbl_mini.setFixedSize(160, 160)
        self.lbl_mini.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_mini.hide()
        fila.addWidget(self.lbl_mini)
        self._minis: dict[str, object] = {}
        dv.addLayout(fila)
        self.tbl_versiones = QTableWidget(0, 4)
        self.tbl_versiones.setHorizontalHeaderLabels(["", "Origen", "Tamaño", "Ruta original"])
        self.tbl_versiones.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_versiones.verticalHeader().hide()
        self.tbl_versiones.setMaximumHeight(160)
        dv.addWidget(self.tbl_versiones)
        self.tree_rgd = QTreeWidget()
        self.tree_rgd.setHeaderLabels(["Campo", "Valor", "Tipo"])
        self.tree_rgd.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        dv.addWidget(self.tree_rgd, 1)
        split.addWidget(der)
        split.setSizes([450, 800])
        v.addWidget(split, 1)
        return w

    def _llenar_archivos(self) -> None:
        self.model_rutas.setStringList(list(self.index.paths()))
        self._filtrar(self.txt_filtro.text())

    def _filtrar(self, texto: str) -> None:
        t = texto.strip().replace("\\", "/")
        if any(c in t for c in "*?["):
            self.proxy_rutas.setFilterWildcard(t)
        else:
            self.proxy_rutas.setFilterFixedString(t)

    def _mostrar(self, path: str | None) -> None:
        self.tree_rgd.clear()
        self.tbl_versiones.setRowCount(0)
        if not path or not self.index:
            return
        versiones = self.index.versions(path)
        n = len(versiones)
        self._ruta_actual = path
        self.btn_origen.setEnabled((path.endswith(".rgd") and n > 1)
                                   or (path.startswith("attrib/") and path.endswith(".lua")))
        self.btn_3d.setEnabled(path.endswith(".whm"))
        self._miniatura(path)
        self.lbl_archivo.setText(f"<b>{path}</b>" + (f" — {n} versiones; gana la primera" if n > 1 else ""))
        self.tbl_versiones.setRowCount(n)
        for row, e in enumerate(versiones):
            for col, val in enumerate(["gana" if row == 0 else "", e.source.label, f"{e.size:,} B", e.original]):
                self.tbl_versiones.setItem(row, col, _ro(val))
        self.tbl_versiones.resizeColumnsToContents()
        if path.endswith(".rgd"):
            try:
                rgd = RgdFile.parse(versiones[0].read(), source=path)
            except Exception as ex:
                QTreeWidgetItem(self.tree_rgd, ["No se pudo leer el RGD", str(ex), ""])
                return
            self._arbol(self.tree_rgd.invisibleRootItem(), rgd.root)
            self.tree_rgd.expandToDepth(0)
            for i in rgd.issues:
                QTreeWidgetItem(self.tree_rgd, ["Aviso", i, ""])
        elif path.endswith(".whm"):
            from dawn_tool.art.textures import explain, model_textures
            try:
                refs = model_textures(self.index, path, versiones[0].read())
            except Exception as ex:
                QTreeWidgetItem(self.tree_rgd, ["No se pudo leer el modelo", str(ex), ""])
                return
            raiz = QTreeWidgetItem(self.tree_rgd, [f"Texturas ({len(refs)})", "", ""])
            for r in refs:
                it = QTreeWidgetItem(raiz, [r.name, explain(r), r.status])
                if r.problem:
                    it.setForeground(1, QColor("#c62828"))
            raiz.setExpanded(True)

    def _miniatura(self, path: str) -> None:
        """Miniatura de modelos y texturas (M3), calculada en segundo plano y guardada en memoria."""
        self.lbl_mini.hide()
        if not path.endswith((".whm", ".rsh", ".rtx", ".wtp")):
            return
        if path in self._minis:
            self._poner_mini(path, self._minis[path])
            return
        try:
            from dawn_tool.gui.thumbnail import thumbnail
        except ImportError:  # falta numpy (extra gui)
            return
        idx = self.index
        t = Task(lambda _p: thumbnail(idx, path, 160))

        def listo(img) -> None:
            self._tasks.remove(t)
            self._minis[path] = img
            self._poner_mini(path, img)

        def fallo(msg: str, _traza: str) -> None:
            self._tasks.remove(t)
            self._minis[path] = msg

        t.signals.done.connect(listo)
        t.signals.failed.connect(fallo)
        self._tasks.append(t)
        start(t)

    def _poner_mini(self, path: str, img) -> None:
        if getattr(self, "_ruta_actual", None) != path:
            return  # el usuario ya eligió otro archivo
        from PySide6.QtGui import QImage, QPixmap
        if isinstance(img, QImage):
            self.lbl_mini.setPixmap(QPixmap.fromImage(img))
            self.lbl_mini.setToolTip("")
        else:
            self.lbl_mini.setText("sin\nminiatura")
            self.lbl_mini.setToolTip(str(img) if img else "")
        self.lbl_mini.show()

    def _arbol(self, parent, tabla: RgdTable) -> None:
        dic = self.dic
        filas = sorted(tabla.items(), key=lambda x: (x[1] == RgdType.TABLE, dic.label(x[0]) if dic else x[0]))
        for h, t, v in filas:
            nombre = dic.label(h) if dic else f"0x{h:08x}"
            if isinstance(v, RgdTable):
                ref = v.ref
                it = QTreeWidgetItem(parent, [nombre, f"← {ref}" if ref else "", _TYPE_NAME.get(t, str(t))])
                self._arbol(it, v)
            else:
                QTreeWidgetItem(parent, [nombre, _fmt(v), _TYPE_NAME.get(t, f"tipo {t}")])

    def _origenes(self) -> None:
        from dawn_tool.gui.damage_tab import show_lua_origins, show_origins
        try:
            if self._ruta_actual.endswith(".lua"):
                show_lua_origins(self, self, self._ruta_actual)
            else:
                show_origins(self, self, self._ruta_actual)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", f"No se pudieron comparar las versiones: {e}")

    def _ver_3d(self) -> None:
        try:
            from dawn_tool.art.model import load_model
            from dawn_tool.gui.viewer import ViewerDialog
        except ImportError as e:
            QMessageBox.warning(self, "Dawn Tool", f"Falta una biblioteca para el visor ({e}). "
                                                   "Instala el extra: pip install -e \".[gui]\"")
            return
        path, idx = self._ruta_actual, self.index

        def abrir(model) -> None:
            self._visor = ViewerDialog(model, self, index=self.index)
            self._visor.show()

        self._correr(lambda _p: load_model(idx, path), abrir, f"Cargando {path}…")

    def ir_a(self, path: str) -> None:
        self.nav.show_page(self.pag_archivos)
        self.txt_filtro.setText(path)
        idx = self.proxy_rutas.index(0, 0)
        if idx.isValid():
            self.lst_rutas.setCurrentIndex(idx)

    # ------------------------------------------------------------------- buscar

    def _tab_buscar(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        h = QHBoxLayout()
        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText("Texto, nombre de campo, ruta o número. "
                                           "Ejemplo: weapon\\chaos_bolter para ver qué unidades usan esa arma")
        self.txt_buscar.returnPressed.connect(self._buscar)
        h.addWidget(self.txt_buscar, 1)
        self.txt_carpeta = QLineEdit()
        self.txt_carpeta.setPlaceholderText("Carpeta (opcional): attrib/ebps")
        self.txt_carpeta.setMaximumWidth(260)
        h.addWidget(self.txt_carpeta)
        self.btn_buscar = QPushButton("Buscar")
        self.btn_buscar.clicked.connect(self._buscar)
        h.addWidget(self.btn_buscar)
        v.addLayout(h)
        h2 = QHBoxLayout()
        self.chk_numero = QCheckBox("Es un número")
        self.chk_rutas = QCheckBox("Rutas")
        self.chk_campos = QCheckBox("Nombres de campo")
        self.chk_valores = QCheckBox("Valores de RGD")
        self.chk_textos = QCheckBox("Textos (.lua, .ai, .scar)")
        for c in (self.chk_numero, self.chk_rutas, self.chk_campos, self.chk_valores, self.chk_textos):
            c.setChecked(c is not self.chk_numero)
            h2.addWidget(c)
        h2.addStretch(1)
        v.addLayout(h2)
        self.tbl_res = QTableWidget(0, 4)
        self.tbl_res.setHorizontalHeaderLabels(["Archivo", "Dónde", "Campo o línea", "Valor"])
        self.tbl_res.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_res.verticalHeader().hide()
        self.tbl_res.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_res.cellDoubleClicked.connect(lambda r, _c: self.ir_a(self.tbl_res.item(r, 0).text()))
        v.addWidget(self.tbl_res, 1)
        self.lbl_res = QLabel("Doble clic en un resultado para ver el archivo.")
        v.addWidget(self.lbl_res)
        return w

    def _buscar(self) -> None:
        if not self.index or not self.txt_buscar.text().strip():
            return
        q = Query(self.txt_buscar.text(), number=self.chk_numero.isChecked(), paths=self.chk_rutas.isChecked(),
                  fields=self.chk_campos.isChecked(), values=self.chk_valores.isChecked(),
                  texts=self.chk_textos.isChecked(), folder=self.txt_carpeta.text())
        if q.number:
            try:
                float(q.text.replace(",", "."))
            except ValueError:
                QMessageBox.warning(self, "Dawn Tool", f"«{q.text}» no es un número.")
                return
        idx, dic = self.index, self.dic
        self.btn_buscar.setEnabled(False)
        self._correr(lambda p: search(idx, q, dic, progress=lambda a, b: p("", a, b)),
                     self._resultados, "Buscando…")

    def _resultados(self, res) -> None:
        self.btn_buscar.setEnabled(True)
        t = self.tbl_res
        t.setRowCount(len(res.hits))
        for row, h in enumerate(res.hits):
            for col, val in enumerate([h.path, h.kind, h.field, "" if h.value is None else _fmt(h.value)]):
                t.setItem(row, col, _ro(val))
        t.resizeColumnToContents(0)
        t.resizeColumnToContents(2)
        extra = "; se cortó en el límite" if res.truncated else ""
        err = f"; {len(res.errors)} archivos no se pudieron leer" if res.errors else ""
        self.lbl_res.setText(f"{len(res.hits)} resultados en {res.files_scanned} archivos "
                             f"({res.seconds:.1f} s){extra}{err}. Doble clic para ver el archivo.")
        self.statusBar().showMessage("Búsqueda terminada.")

    def closeEvent(self, ev) -> None:  # noqa: N802
        if self.index:
            self.index.close()
        super().closeEvent(ev)
