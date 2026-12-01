"""Diálogo «Comparar con otra versión» (herramienta 13)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from dawn_tool.diff import versions as v
from dawn_tool.patch import PatchMod, RecipeBook, is_patch

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

MAX_FILAS = 3000


def _fmt(x: object) -> str:
    if x is None:
        return "—"
    return f"{x:.6g}" if isinstance(x, float) else str(x)


class VersionsDialog(QDialog):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Comparar con otra versión del mod")
        self.resize(1100, 700)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Compara dos carpetas de un mod (por ejemplo, una copia de la versión anterior y la "
                             "instalada): archivos, campos de los RGD y textos. Con el mod abierto dice también qué "
                             "unidades y qué recetas del parche quedan afectadas."))

        h = QHBoxLayout()
        h.addWidget(QLabel("Versión anterior:"))
        self.txt_viejo = QLineEdit()
        self.txt_viejo.setPlaceholderText("Carpeta de la versión anterior (la que tiene Data y Locale)")
        h.addWidget(self.txt_viejo, 1)
        b = QPushButton("Elegir…")
        b.clicked.connect(lambda: self._elegir(self.txt_viejo))
        h.addWidget(b)
        lay.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(QLabel("Versión nueva:"))
        self.cmb_nuevo = QComboBox()
        self.cmb_nuevo.setEditable(True)
        self.cmb_nuevo.setMinimumWidth(500)
        if win.index is not None:
            r = win.index.resolved
            for m in r.modules:
                if m.name.lower() in ("w40k", "wxp", "dxp2", "dxp3") or is_patch(m.name):
                    continue
                self.cmb_nuevo.addItem(str(r.game_dir / (m.mod_folder or m.name)))
        h.addWidget(self.cmb_nuevo, 1)
        b = QPushButton("Elegir…")
        b.clicked.connect(lambda: self._elegir(None))
        h.addWidget(b)
        lay.addLayout(h)
        h = QHBoxLayout()
        self.chk_deep = QCheckBox("Comparar también el contenido de modelos, texturas y sonidos (lento)")
        h.addWidget(self.chk_deep)
        h.addStretch(1)
        self.btn = QPushButton("Comparar")
        self.btn.clicked.connect(self._comparar)
        h.addWidget(self.btn)
        lay.addLayout(h)
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Qué", "Antes", "Ahora"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.tree, 1)
        self.diff: v.VersionDiff | None = None

    def _elegir(self, campo: QLineEdit | None) -> None:
        d = QFileDialog.getExistingDirectory(self, "Elegir carpeta", str(self.win.cfg.game_dir or Path.home()))
        if not d:
            return
        if campo is None:
            self.cmb_nuevo.setEditText(d)
        else:
            campo.setText(d)

    def _comparar(self) -> None:
        viejo, nuevo = Path(self.txt_viejo.text().strip()), Path(self.cmb_nuevo.currentText().strip())
        if not viejo.is_dir() or not nuevo.is_dir():
            self.lbl.setText("Elige dos carpetas que existan.")
            return
        if viejo.resolve() == nuevo.resolve():
            self.lbl.setText("Las dos carpetas son la misma.")
            return
        dic, deep = self.win.dic, self.chk_deep.isChecked()
        label = dic.label if dic is not None else None
        self.btn.setEnabled(False)

        def fin(d) -> None:
            self.btn.setEnabled(True)
            self.diff = d
            self._mostrar()

        self.win._correr(lambda p: v.compare(viejo, nuevo, label=label, progress=p, deep=deep), fin,
                         "Comparando las dos versiones…")

    def _mostrar(self) -> None:
        d = self.diff
        self.tree.clear()
        if d is None:
            return
        self.lbl.setText(d.summary())
        for kind, titulo in ((v.CAMBIADO, "Archivos cambiados"), (v.NUEVO, "Archivos nuevos"),
                             (v.BORRADO, "Archivos borrados")):
            fs = d.by_kind(kind)
            raiz = QTreeWidgetItem(self.tree, [f"{titulo} ({len(fs)})", "", ""])
            for f in fs[:MAX_FILAS]:
                nota = " (por tamaño)" if f.by_size_only else ""
                it = QTreeWidgetItem(raiz, [f.rel + nota, _fmt(f.old_size), _fmt(f.new_size)])
                for c in d.fields.get(f.rel, [])[:200]:
                    QTreeWidgetItem(it, [c.field, _fmt(c.old), _fmt(c.new)])
            if len(fs) > MAX_FILAS:
                QTreeWidgetItem(raiz, [f"… y {len(fs) - MAX_FILAS} más", "", ""])
        raiz = QTreeWidgetItem(self.tree, [f"Textos distintos ({len(d.texts)})", "", ""])
        for t in d.texts[:MAX_FILAS]:
            it = QTreeWidgetItem(raiz, [f"{t.id}  ({t.file})", _fmt(t.old), _fmt(t.new)])
            it.setToolTip(1, t.old or "")
            it.setToolTip(2, t.new or "")
        idx = self.win.index
        users = getattr(self.win.tab_dano, "users", None)
        if idx is not None and users is not None:
            af = v.affected_units(d, users)
            raiz = QTreeWidgetItem(self.tree, [f"Unidades afectadas ({len(af)})", "", ""])
            for a in af[:MAX_FILAS]:
                QTreeWidgetItem(raiz, [a.unit, "", "; ".join(a.reasons)])
        patch = PatchMod.for_index(idx) if idx is not None else None
        if patch is not None:
            try:
                ops = v.affected_recipes(d, RecipeBook.load(patch.recipes_path, patch.base))
            except Exception:
                ops = []
            raiz = QTreeWidgetItem(self.tree, [f"Recetas del parche sobre valores que cambiaron ({len(ops)})",
                                               "", ""])
            raiz.setToolTip(0, "Al volver a aplicar las recetas, estas no se aplican y se avisa: el original ya no "
                               "vale lo que esperaban")
            for o in ops:
                QTreeWidgetItem(raiz, [f"{o.description}: {o.archivo} · {o.campo}", _fmt(o.old), _fmt(o.new)])
        for d_ in d.errors.items():
            QTreeWidgetItem(self.tree, [f"No se pudo leer {d_[0]}", "", d_[1]])
