"""Pestaña «Errores» (herramienta 3 y lanzador): interpreta warnings.log con causa y acción."""

from __future__ import annotations

import html
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSplitter,
    QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.logs import Diagnosis, Finding, WarningsLog, diagnose, history, launcher, store
from dawn_tool.safety.transaction import ESTADO_APLICADA, Transaction, TransactionError

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_COLOR = {"error": "#c62828", "aviso": "#ef6c00", "info": "#546e7a", "ruido": "#9e9e9e"}
_RUTA = Qt.ItemDataRole.UserRole


class ErrorsTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.diag: Diagnosis | None = None
        self.hist: history.History | None = None
        v = QVBoxLayout(self)

        h = QHBoxLayout()
        h.addWidget(QLabel("Log:"))
        self.cmb = QComboBox()
        self.cmb.setMinimumWidth(320)
        h.addWidget(self.cmb, 1)
        b = QPushButton("Analizar")
        b.clicked.connect(self._analizar)
        h.addWidget(b)
        b = QPushButton("Traer el último del juego")
        b.setToolTip("Copia con fecha el warnings.log actual (el juego lo sobrescribe al abrirse) y lo analiza")
        b.clicked.connect(self._traer)
        h.addWidget(b)
        b = QPushButton("Abrir otro…")
        b.clicked.connect(self._abrir_otro)
        h.addWidget(b)
        v.addLayout(h)

        h = QHBoxLayout()
        self.btn_lanzar = QPushButton("Lanzar Dark Crusade con el mod")
        self.btn_lanzar.clicked.connect(self._lanzar)
        h.addWidget(self.btn_lanzar)
        self.chk_dev = QCheckBox("-dev")
        self.chk_dev.setChecked(True)
        h.addWidget(self.chk_dev)
        self.chk_movies = QCheckBox("-nomovies (sin videos)")
        self.chk_movies.setChecked(True)
        h.addWidget(self.chk_movies)
        h.addSpacing(24)
        self.chk_ruido = QCheckBox("Mostrar ruido normal")
        self.chk_ruido.toggled.connect(lambda _b: self._mostrar())
        h.addWidget(self.chk_ruido)
        h.addStretch(1)
        v.addLayout(h)

        self.lbl = QLabel("Analiza el warnings.log: agrupa los mensajes, dice la causa y qué hacer, revisando el mod.")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tabs = QTabWidget()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Problema", "Tipo", "Líneas"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.tree.currentItemChanged.connect(lambda cur, _prev: self._detalle(cur))
        self.tree.itemDoubleClicked.connect(self._doble_clic)
        self.tabs.addTab(self.tree, "Problemas")

        hw = QWidget()
        hv = QVBoxLayout(hw)
        hv.setContentsMargins(0, 0, 0, 0)
        self.lbl_hist = QLabel("Analiza un log para compararlo con la ejecución anterior del mod.")
        self.lbl_hist.setWordWrap(True)
        hv.addWidget(self.lbl_hist)
        self.tree_hist = QTreeWidget()
        self.tree_hist.setHeaderLabels(["Qué cambió", "Tipo", "Detalle"])
        self.tree_hist.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree_hist.header().setStretchLastSection(False)
        self.tree_hist.currentItemChanged.connect(lambda cur, _prev: self._detalle_hist(cur))
        hv.addWidget(self.tree_hist, 1)
        hb = QHBoxLayout()
        self.btn_deshacer = QPushButton("Deshacer este cambio")
        self.btn_deshacer.setToolTip("Restaura los archivos que tocó el cambio elegido (y quita su receta)")
        self.btn_deshacer.setEnabled(False)
        self.btn_deshacer.clicked.connect(self._deshacer)
        hb.addWidget(self.btn_deshacer)
        hb.addStretch(1)
        hv.addLayout(hb)
        self.tabs.addTab(hw, "Historial")
        split.addWidget(self.tabs)
        self.txt = QTextBrowser()
        self.txt.setOpenLinks(False)
        self.txt.anchorClicked.connect(lambda url: self.win.ir_a(url.toString().removeprefix("archivo:")))
        split.addWidget(self.txt)
        split.setSizes([420, 260])
        v.addWidget(split, 1)
        self._llenar_logs()

    # ---------------------------------------------------------------- logs

    def cargar(self) -> None:
        self._llenar_logs()

    def _llenar_logs(self, elegir: Path | None = None) -> None:
        self.cmb.clear()
        for p in store.archived():
            self.cmb.addItem(p.name, str(p))
        if elegir is not None:
            i = self.cmb.findData(str(elegir))
            if i < 0:
                self.cmb.insertItem(0, str(elegir), str(elegir))
                i = 0
            self.cmb.setCurrentIndex(i)

    def _game_dir(self) -> Path | None:
        return self.win.cfg.game_dir

    def _traer(self) -> None:
        g = self._game_dir()
        actual = store.find_log(g) if g else None
        if actual is None:
            QMessageBox.information(self, "Dawn Tool", "No hay warnings.log en la carpeta del juego. Abre el juego "
                                                       "una vez, o usa «Lanzar Dark Crusade con el mod».")
            return
        copia = store.archive(actual)
        self._llenar_logs(copia)
        self._analizar()

    def _abrir_otro(self) -> None:
        inicio = str(self._game_dir() or Path.home())
        f, _ = QFileDialog.getOpenFileName(self, "Elegir un log", inicio, "Logs (*.log *.txt);;Todos (*)")
        if f:
            self._llenar_logs(Path(f))
            self._analizar()

    def _analizar(self) -> None:
        ruta = self.cmb.currentData()
        if not ruta:
            self._traer()
            return
        idx, g = self.win.index, self._game_dir()
        carpetas = history.folders_for(idx.resolved) if idx is not None else None

        def trabajo(progress):
            log = WarningsLog.read(ruta)
            diag = diagnose(log, idx, game_dir=g, progress=progress)
            progress("Comparando con la ejecución anterior…", 0, 0)
            return diag, history.build(diag, game_dir=g, folders=carpetas)

        self.win._correr(trabajo, self._listo, "Analizando el log…")

    def _listo(self, res: tuple[Diagnosis, history.History]) -> None:
        self.diag, self.hist = res
        self._mostrar()
        self._mostrar_hist()
        nuevos = len(self.hist.new)
        self.tabs.setTabText(1, f"Historial ({nuevos} nuevos)" if self.hist.baseline else "Historial")
        self.win.statusBar().showMessage("Log analizado.")

    # ------------------------------------------------------------ lanzador

    def _lanzar(self) -> None:
        g = self._game_dir()
        mod = self.win.index.resolved.name if self.win.index else self.win.cfg.mod
        if g is None or not mod:
            return
        dev, nomovies = self.chk_dev.isChecked(), self.chk_movies.isChecked()
        try:
            cmd = launcher.command(g, mod, dev=dev, nomovies=nomovies)
        except Exception as e:
            QMessageBox.warning(self, "Dawn Tool", str(e))
            return
        self.lbl.setText("Juego abierto con: " + " ".join(cmd) + "\nAl cerrarlo, Dawn Tool guarda el log y lo "
                         "analiza.")

        def trabajo(progress):
            return launcher.run_and_collect(g, mod, dev=dev, nomovies=nomovies,
                                            progress=lambda t: progress(t, 0, 0))

        def fin(ruta) -> None:
            if ruta is None:
                self.lbl.setText("El juego se cerró sin dejar un log nuevo (no llegó a arrancar).")
                return
            self._llenar_logs(ruta)
            self._analizar()

        # Si el juego ya está abierto, run_and_collect falla y _correr muestra el motivo.
        self.win._correr(trabajo, fin, "Esperando a que se cierre Dark Crusade…")

    # ------------------------------------------------------------- mostrar

    def _mostrar(self) -> None:
        self.tree.clear()
        self.txt.clear()
        d = self.diag
        if d is None:
            return
        ver_ruido = self.chk_ruido.isChecked()
        for f in d.findings:
            if f.severity == "ruido" and not ver_ruido:
                continue
            it = QTreeWidgetItem(self.tree, [f.title, f.severity, str(f.count)])
            it.setForeground(1, QColor(_COLOR[f.severity]))
            it.setData(0, _RUTA, f)
            for det in f.details[:500]:
                hijo = QTreeWidgetItem(it, [det.splitlines()[0] if det else "", "", ""])
                hijo.setToolTip(0, det)
                ruta = next((p for p in f.files if p in det), None)
                if ruta:
                    hijo.setData(0, _RUTA, ruta)
                    hijo.setForeground(0, QColor("#1565c0"))
            if len(f.details) > 500:
                QTreeWidgetItem(it, [f"… y {len(f.details) - 500} más", "", ""])
        self.tree.resizeColumnToContents(1)
        self.tree.resizeColumnToContents(2)
        log = d.log
        n = {s: len(d.by_severity(s)) for s in ("error", "aviso", "info", "ruido")}
        cierre = "se cerró normalmente" if log.closed_ok else "NO se cerró normalmente"
        cuando = f", iniciado {log.started:%d-%m-%Y %H:%M}" if log.started else ""
        mods = ", ".join(b.name for b in log.blocks) or "ninguno"
        sin_mod = "" if self.win.index else " Abre el mod para revisar archivos y quién usa cada cosa."
        self.lbl.setText(f"{Path(str(log.path)).name}{cuando}: mod {mods}; el juego {cierre}. "
                         f"{n['error']} errores, {n['aviso']} avisos, {n['info']} informativos y {n['ruido']} de "
                         f"ruido normal ({d.seconds:.1f} s). Doble clic en una fila azul abre el archivo.{sin_mod}")

    def _detalle(self, it: QTreeWidgetItem | None) -> None:
        if it is None:
            return
        top = it if it.parent() is None else it.parent()
        f: Finding = top.data(0, _RUTA)
        if not isinstance(f, Finding):
            return
        e = html.escape
        partes = [f"<h3 style='color:{_COLOR[f.severity]}'>{e(f.title)}</h3>",
                  f"<p><b>Causa:</b> {e(f.cause)}</p>", f"<p><b>Qué hacer:</b> {e(f.action)}</p>"]
        if f.files:
            enlaces = " · ".join(f"<a href='archivo:{e(p)}'>{e(p)}</a>" for p in f.files[:30])
            partes.append(f"<p><b>Archivos:</b> {enlaces}" + (" …" if len(f.files) > 30 else "") + "</p>")
        if f.lines:
            ls = ", ".join(str(n) for n in f.lines[:40]) + (" …" if len(f.lines) > 40 else "")
            partes.append(f"<p><b>Líneas del log:</b> {ls}</p>")
        if it is not top:
            partes.append(f"<pre>{e(it.toolTip(0))}</pre>")
        self.txt.setHtml("".join(partes))

    # ------------------------------------------------------------ historial

    def _mostrar_hist(self) -> None:
        self.tree_hist.clear()
        self.btn_deshacer.setEnabled(False)
        h = self.hist
        if h is None:
            return
        self.lbl_hist.setText(h.summary())
        if not h.baseline:
            return
        raiz = QTreeWidgetItem(self.tree_hist, [f"Problemas nuevos ({len(h.new)})", "", ""])
        for p in h.new:
            f = p.finding
            it = QTreeWidgetItem(raiz, [f.title, f.severity, f"{len(p.new_lines)} líneas nuevas"])
            it.setForeground(1, QColor(_COLOR[f.severity]))
            it.setData(0, _RUTA, p)
            for s in p.suspects:
                self._fila_tx(it, s.tx, ("tocó " + ", ".join(s.files)) if s.files else "mismo intervalo",
                              fuerte=bool(s.files))
        cambios = QTreeWidgetItem(self.tree_hist, [f"Cambios entre las dos ejecuciones ({len(h.changes)})", "", ""])
        for tx in reversed(h.changes):
            self._fila_tx(cambios, tx, f"{len(tx.files)} archivos")
        res = QTreeWidgetItem(self.tree_hist, [f"Mensajes de error que ya no salen ({len(h.resolved)})", "", ""])
        for r in h.resolved[:500]:
            hijo = QTreeWidgetItem(res, [r.split("|", 1)[-1], "", ""])
            hijo.setToolTip(0, r)
        raiz.setExpanded(True)
        cambios.setExpanded(len(h.changes) <= 20)

    def _fila_tx(self, padre: QTreeWidgetItem, tx: Transaction, detalle: str, fuerte: bool = False) -> None:
        t = history.tx_time(tx)
        cuando = f"{t:%d-%m %H:%M}" if t else tx.created
        it = QTreeWidgetItem(padre, [f"{cuando}  {tx.description}", tx.status, detalle])
        it.setData(0, _RUTA, tx)
        it.setToolTip(2, detalle)
        if fuerte:
            it.setForeground(0, QColor("#1565c0"))
        if tx.status != ESTADO_APLICADA:
            it.setForeground(1, QColor(_COLOR["ruido"]))

    def _detalle_hist(self, it: QTreeWidgetItem | None) -> None:
        self.btn_deshacer.setEnabled(False)
        if it is None:
            return
        dato = it.data(0, _RUTA)
        e = html.escape
        if isinstance(dato, history.NewProblem):
            f = dato.finding
            partes = [f"<h3 style='color:{_COLOR[f.severity]}'>{e(f.title)}</h3>",
                      f"<p><b>Causa:</b> {e(f.cause)}</p>", f"<p><b>Qué hacer:</b> {e(f.action)}</p>"]
            ls = ", ".join(str(n) for n in dato.new_lines[:40]) + (" …" if len(dato.new_lines) > 40 else "")
            partes.append(f"<p><b>Líneas nuevas en este log:</b> {ls}</p>")
            if dato.by_file:
                partes.append("<p>Apareció después de un cambio que tocó uno de sus archivos: elige el cambio "
                              "y usa «Deshacer este cambio» para probar sin él.</p>")
            elif dato.suspects:
                partes.append("<p>Ningún cambio tocó sus archivos; los de abajo solo coinciden en el tiempo.</p>")
            else:
                partes.append("<p>No hubo cambios de Dawn Tool entre las dos ejecuciones: la causa está fuera "
                              "(otro programa, la configuración del juego o el mapa elegido).</p>")
            self.txt.setHtml("".join(partes))
        elif isinstance(dato, Transaction):
            arch = "".join(f"<li>{e(f.rel)}</li>" for f in dato.files[:60])
            nota = "" if dato.status == ESTADO_APLICADA else (
                f"<p>Estado «{e(dato.status)}»: ya no está aplicado (no se guarda cuándo se deshizo).</p>")
            self.txt.setHtml(f"<h3>{e(dato.description)}</h3><p>{e(dato.created)} · {e(str(dato.root))}</p>"
                             f"{nota}<p><b>Archivos:</b></p><ul>{arch}</ul>")
            self.btn_deshacer.setEnabled(dato.status == ESTADO_APLICADA)
        else:
            self.txt.setPlainText(it.toolTip(0) or it.text(0))

    def _deshacer(self) -> None:
        it = self.tree_hist.currentItem()
        tx = it.data(0, _RUTA) if it else None
        if not isinstance(tx, Transaction) or tx.status != ESTADO_APLICADA:
            return
        lista = "\n".join(f"  {f.rel}" for f in tx.files[:20]) + ("\n  …" if len(tx.files) > 20 else "")
        if QMessageBox.question(self, "Dawn Tool", f"¿Deshacer «{tx.description}» ({tx.created})?\n\n"
                                f"Se restauran estos archivos desde el respaldo:\n{lista}") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            tx.undo()
        except TransactionError as err:
            if QMessageBox.question(self, "Dawn Tool", f"{err}\n\n¿Deshacer igual y sobrescribir esos archivos?") \
                    != QMessageBox.StandardButton.Yes:
                return
            try:
                tx.undo(force=True)
            except TransactionError as err2:
                QMessageBox.warning(self, "Dawn Tool", str(err2))
                return
        self._mostrar_hist()
        self.win.statusBar().showMessage(f"Deshecho: {tx.description}. Lanza el juego otra vez para comprobarlo.")
        if self.win.index is not None:
            self.win.recargar()

    def _doble_clic(self, it: QTreeWidgetItem, _col: int) -> None:
        ruta = it.data(0, _RUTA)
        if isinstance(ruta, str):
            if self.win.index is None:
                QMessageBox.information(self, "Dawn Tool", "Abre el mod para ver el archivo.")
                return
            self.win.ir_a(ruta)
