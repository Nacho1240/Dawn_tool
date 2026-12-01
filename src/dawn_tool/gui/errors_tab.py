"""Pestaña «Errores» (herramienta 3 y lanzador): interpreta warnings.log con causa y acción."""

from __future__ import annotations

import html
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSplitter,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from dawn_tool.logs import Diagnosis, Finding, WarningsLog, diagnose, launcher, store

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_COLOR = {"error": "#c62828", "aviso": "#ef6c00", "info": "#546e7a", "ruido": "#9e9e9e"}
_RUTA = Qt.ItemDataRole.UserRole


class ErrorsTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.diag: Diagnosis | None = None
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
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Problema", "Tipo", "Líneas"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.tree.currentItemChanged.connect(lambda cur, _prev: self._detalle(cur))
        self.tree.itemDoubleClicked.connect(self._doble_clic)
        split.addWidget(self.tree)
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

        def trabajo(progress):
            log = WarningsLog.read(ruta)
            return diagnose(log, idx, game_dir=g, progress=progress)

        self.win._correr(trabajo, self._listo, "Analizando el log…")

    def _listo(self, diag: Diagnosis) -> None:
        self.diag = diag
        self._mostrar()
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

    def _doble_clic(self, it: QTreeWidgetItem, _col: int) -> None:
        ruta = it.data(0, _RUTA)
        if isinstance(ruta, str):
            if self.win.index is None:
                QMessageBox.information(self, "Dawn Tool", "Abre el mod para ver el archivo.")
                return
            self.win.ir_a(ruta)
