"""Pestaña «Parche» (B1 y B2): el mod de parches, sus recetas y volver a aplicarlas."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMessageBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from dawn_tool.patch import PatchMod, RecipeBook, base_of, plan_reapply

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow


def _ro(v: object) -> QTableWidgetItem:
    it = QTableWidgetItem(str(v))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return it


def confirmar(parent: QWidget, titulo: str, texto: str, lineas: list[str]) -> bool:
    """Diálogo de vista previa: texto, lista de cambios y Aplicar / Cancelar."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(titulo)
    dlg.resize(820, 480)
    v = QVBoxLayout(dlg)
    lbl = QLabel(texto)
    lbl.setWordWrap(True)
    v.addWidget(lbl)
    lst = QListWidget()
    lst.addItems(lineas)
    v.addWidget(lst, 1)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.button(QDialogButtonBox.StandardButton.Ok).setText("Aplicar")
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    v.addWidget(bb)
    return dlg.exec() == QDialog.DialogCode.Accepted


def preview_lines(plan) -> list[str]:
    return [f"{p.kind.value}: {p.rel}" for p in plan.preview()]


class PatchTab(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.book: RecipeBook | None = None
        v = QVBoxLayout(self)
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.lbl)
        h = QHBoxLayout()
        self.btn_crear = QPushButton("Crear mod de parches")
        self.btn_crear.clicked.connect(lambda: self.win.asegurar_parche())
        self.btn_reaplicar = QPushButton("Volver a aplicar las recetas")
        self.btn_reaplicar.setToolTip("Rehace los archivos del parche desde el mod original, por ejemplo después "
                                      "de actualizar el mod. Si un valor original cambió, se avisa y no se pisa.")
        self.btn_reaplicar.clicked.connect(self._reaplicar)
        self.btn_traer = QPushButton("Traer cambios hechos en el mod original")
        self.btn_traer.setToolTip("Cambios aplicados antes de existir el parche (directo en el mod): se copian al "
                                  "parche con su receta y el mod vuelve a como estaba.")
        self.btn_traer.clicked.connect(self._traer)
        self.btn_reparar = QPushButton("Reparar el parche")
        self.btn_reparar.setToolTip("Reescribe DawnTool_<mod>.module con el formato que el juego acepta y agrega "
                                    "los archivos que falten: _default de sonido e íconos grises")
        self.btn_reparar.clicked.connect(self._reparar)
        self.btn_reparar.setVisible(False)
        for b in (self.btn_crear, self.btn_reaplicar, self.btn_traer, self.btn_reparar):
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        split = QSplitter(Qt.Orientation.Vertical)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Fecha", "Cambio", "Hecho con", "Operaciones"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().hide()
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.currentCellChanged.connect(lambda r, _c, _r2, _c2: self._detalle(r))
        split.addWidget(self.tbl)
        self.txt = QTextBrowser()
        split.addWidget(self.txt)
        split.setSizes([360, 260])
        v.addWidget(split, 1)
        self.cargar()

    def _patch(self) -> PatchMod | None:
        idx = self.win.index
        return PatchMod.for_index(idx) if idx else None

    def cargar(self) -> None:
        idx = self.win.index
        self.tbl.setRowCount(0)
        self.txt.clear()
        self.book = None
        self.needs_repair: list[str] = []
        patch = self._patch()
        self.btn_crear.setEnabled(idx is not None and patch is None)
        self.btn_reaplicar.setEnabled(patch is not None)
        self.btn_traer.setEnabled(patch is not None)
        modulo_viejo = patch is not None and patch.module_outdated()
        sonido = patch.missing_sound_defaults(idx) if patch is not None and idx is not None else []
        iconos = patch.missing_disabled_icons(idx) if patch is not None and idx is not None else []
        reparar = modulo_viejo or bool(sonido) or bool(iconos)
        self.needs_repair = ((["el .module es de una versión anterior"] if modulo_viejo else [])
                             + ([f"faltan {len(sonido)} archivos _default de sonido"] if sonido else [])
                             + ([f"faltan {len(iconos)} íconos grises"] if iconos else []))
        self.btn_reparar.setVisible(reparar)
        if idx is None:
            self.lbl.setText("Abre un mod.")
            return
        if patch is None:
            self.lbl.setText(
                f"<b>{idx.resolved.name}</b> no tiene mod de parches. Dawn Tool no escribe en el mod original: "
                f"crea <b>DawnTool_{idx.resolved.name}</b>, un mod pequeño que requiere al original y guarda solo "
                "los archivos cambiados. En el juego hay que elegir ese mod (el lanzador de «Errores» ya lo abre).")
            return
        try:
            self.book = RecipeBook.load(patch.recipes_path, patch.base)
        except Exception as e:
            self.lbl.setText(f"No se pudo leer {patch.recipes_path}: {e}")
            return
        n_arch = sum(1 for p in patch.data.rglob("*") if p.is_file()) if patch.data.is_dir() else 0
        self.lbl.setText(f"Mod de parches <b>{patch.name}</b> sobre <b>{patch.base}</b>: {n_arch} archivos cambiados "
                         f"en {patch.data}. {len(self.book.recetas)} recetas en {patch.recipes_path.name}. "
                         "En el juego, elige este mod para jugar con los cambios."
                         + ("<br><span style='color:#c62828'><b>El .module del parche es de una versión anterior "
                            "que el juego no acepta</b> (lo carga como Dark Crusade sin mod). Usa «Reparar el "
                            "parche».</span>" if modulo_viejo else "")
                         + (f"<br><span style='color:#c62828'><b>A las carpetas de sonido del parche les faltan "
                            f"{len(sonido)} archivos _default</b>: en el juego suena un pitido en vez de esos "
                            "sonidos. Usa «Reparar el parche».</span>" if sonido else "")
                         + (f"<br><span style='color:#c62828'><b>A {len(iconos)} íconos del parche les falta su "
                            "versión gris</b> (art/ui/ingame_disabled): cuando el botón no se puede pulsar, se ve "
                            "un cuadro morado. Usa «Reparar el parche».</span>" if iconos else ""))
        self.tbl.setRowCount(len(self.book.recetas))
        for row, r in enumerate(reversed(self.book.recetas)):
            for col, v in enumerate([r.fecha.replace("T", " ")[:19], r.descripcion, r.origen, len(r.operaciones)]):
                self.tbl.setItem(row, col, _ro(v))
        self.tbl.resizeColumnToContents(0)
        self.tbl.resizeColumnToContents(2)

    def _detalle(self, row: int) -> None:
        if self.book is None or row < 0:
            return
        r = list(reversed(self.book.recetas))[row]
        self.txt.setPlainText("\n".join(o.describe() for o in r.operaciones))

    # --------------------------------------------------------------- acciones

    def _reparar(self) -> None:
        patch = self._patch()
        if patch is None:
            return
        try:
            plan = patch.plan_repair(self.win.index)
            lineas = [ln for p in plan.preview() for ln in (p.diff or f"{p.kind.value}: {p.rel}").splitlines()]
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        if confirmar(self, "Reparar el parche",
                     f"Se reescribe <b>{patch.name}.module</b> si es de una versión anterior y se agregan los "
                     "archivos que falten: _default de sonido e íconos grises (con respaldo y deshacer). Las "
                     "recetas no cambian.", lineas):
            self.win.aplicar(plan)

    def _reaplicar(self) -> None:
        idx, patch = self.win.index, self._patch()
        if patch is None or self.book is None:
            return
        book = self.book

        def listo(rp) -> None:
            lineas = [f"⚠ no se aplica — {r.operation.describe()}: {r.note}" for r in rp.skipped]
            try:
                prev = [p for p in rp.plan.preview() if p.kind.value != "sin cambios"]
            except Exception as e:
                QMessageBox.critical(self, "Dawn Tool", str(e))
                return
            lineas += [f"{p.kind.value}: {p.rel}" for p in prev]
            if not prev:
                QMessageBox.information(self, "Dawn Tool", "El parche ya está al día con las recetas."
                                        + (f" {len(rp.skipped)} operaciones no se pueden aplicar porque el original "
                                           "cambió:\n\n" + "\n".join(lineas) if rp.skipped else ""))
                return
            texto = (f"{len(rp.rows) - len(rp.skipped)} operaciones se aplican y {len(rp.skipped)} no "
                     f"(el valor original cambió). Archivos del parche que cambian: {len(prev)}.")
            if confirmar(self, "Volver a aplicar las recetas", texto, lineas):
                self.win.aplicar(rp.plan)

        self.win._correr(lambda _p: plan_reapply(idx, patch, book), listo, "Calculando las recetas…")

    def _traer(self) -> None:
        from dawn_tool.patch.migrate import apply_move, pending, plan_move
        idx, patch = self.win.index, self._patch()
        if patch is None:
            return
        pend = pending(idx, patch)
        if not pend:
            QMessageBox.information(self, "Dawn Tool", f"No hay cambios aplicados directo en {patch.base} para traer.")
            return
        label = self.win.dic.label if self.win.dic else None
        mp = plan_move(idx, patch, pend, label)
        try:
            lineas = preview_lines(mp.plan)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        lineas = [f"⚠ {w}" for w in mp.warnings] + lineas
        texto = ("Se copian al parche los archivos que cambiaste directo en el mod, se guarda cada cambio como "
                 "receta y después se deshace el cambio en el mod original:\n" +
                 "\n".join(f"• {t.description} ({t.created[:16].replace('T', ' ')})" for t in mp.transactions))
        if not confirmar(self, "Traer cambios al parche", texto, lineas):
            return
        try:
            _t, problemas = apply_move(mp)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        if problemas:
            QMessageBox.warning(self, "Dawn Tool", "Se copiaron al parche, pero no se pudo deshacer en el mod:\n\n"
                                + "\n".join(problemas))
        self.win.recargar()


__all__ = ["PatchTab", "base_of", "confirmar", "preview_lines"]
