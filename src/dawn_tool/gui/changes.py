"""Un mismo flujo para escribir (etapa 10, parte 3).

Todas las herramientas que escriben usan lo de aquí:

- `confirmar_plan`: el diálogo de vista previa común. Muestra qué archivos se crean, cambian o borran y,
  al elegir uno, sus diferencias. El botón de aceptar dice qué se hace («Guardar en el parche» casi siempre).
- `deshacer`: deshace uno o varios cambios con la misma pregunta y el mismo manejo de archivos tocados
  por fuera de Dawn Tool.
- `cadena`: qué cambios hay que deshacer junto con uno: los posteriores que tocaron sus mismos archivos
  (si no, deshacer el viejo pisaría a los nuevos).
- `del_mod`: los cambios que tocaron el mod abierto (su parche o sus carpetas).
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QMessageBox, QPlainTextEdit, QSplitter, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from dawn_tool.safety.transaction import (
    ESTADO_APLICADA, ChangeKind, ChangePreview, ConflictError, Transaction, TransactionError,
)

if TYPE_CHECKING:
    from dawn_tool.index.indexer import Index

GUARDAR = "Guardar en el parche"
NOTA_DESHACER = "Se guarda un respaldo: se puede deshacer desde «Mod → Historial de cambios»."

_TIPO = {ChangeKind.CREATE: ("Nuevo", "#2e7d32"), ChangeKind.MODIFY: ("Cambia", "#1565c0"),
         ChangeKind.DELETE: ("Se borra", "#c62828")}


def _tamano(n: int | None) -> str:
    if n is None:
        return "—"
    return f"{n} B" if n < 1024 else f"{n / 1024:.1f} KB"


class PreviewDialog(QDialog):
    """Vista previa de un plan: texto, avisos, archivos y diferencias del archivo elegido."""

    def __init__(self, parent: QWidget | None, titulo: str, texto: str, cambios: list[ChangePreview],
                 avisos: Iterable[str] = (), boton: str = GUARDAR, nota: str | None = NOTA_DESHACER) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.resize(900, 600)
        v = QVBoxLayout(self)
        lbl = QLabel(texto)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(lbl)
        avisos = list(avisos)
        if avisos:
            av = QLabel("".join(f"<div style='color:#ef6c00'>⚠ {a}</div>" for a in avisos[:30])
                        + (f"<div>… y {len(avisos) - 30} avisos más</div>" if len(avisos) > 30 else ""))
            av.setWordWrap(True)
            av.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(av)
        cuenta = {k: sum(1 for c in cambios if c.kind == k) for k in _TIPO}
        plural = {ChangeKind.CREATE: ("nuevo", "nuevos"), ChangeKind.MODIFY: ("cambia", "cambian"),
                  ChangeKind.DELETE: ("se borra", "se borran")}
        resumen = ", ".join(f"{n} {plural[k][n != 1]}" for k, n in cuenta.items() if n)
        v.addWidget(QLabel(f"<b>Archivos</b> ({resumen}). Elige uno para ver qué cambia."))
        split = QSplitter(Qt.Orientation.Vertical)
        self.lista = QTreeWidget()
        self.lista.setHeaderLabels(["Qué pasa", "Archivo", "Tamaño"])
        self.lista.setRootIsDecorated(False)
        for c in cambios:
            nombre, color = _TIPO[c.kind]
            it = QTreeWidgetItem([nombre, c.rel, f"{_tamano(c.old_size)} → {_tamano(c.new_size)}"])
            it.setForeground(0, QColor(color))
            it.setData(0, Qt.ItemDataRole.UserRole, c)
            self.lista.addTopLevelItem(it)
        self.lista.resizeColumnToContents(0)
        self.lista.setColumnWidth(1, 560)
        self.lista.currentItemChanged.connect(lambda it, _p: self._detalle(it))
        split.addWidget(self.lista)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diff.setFont(QFont("Consolas", 9))
        self.diff.setPlaceholderText("Elige un archivo para ver sus diferencias.")
        split.addWidget(self.diff)
        split.setSizes([300, 220])
        v.addWidget(split, 1)
        if nota:
            v.addWidget(QLabel(f"<i>{nota}</i>"))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(boton)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        if cambios:
            self.lista.setCurrentItem(self.lista.topLevelItem(0))

    def _detalle(self, it: QTreeWidgetItem | None) -> None:
        c: ChangePreview | None = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if c is None:
            self.diff.clear()
        elif c.diff:
            self.diff.setPlainText(c.diff)
        elif c.kind == ChangeKind.DELETE:
            self.diff.setPlainText(f"Se borra {c.rel} ({_tamano(c.old_size)}). El respaldo lo guarda.")
        else:
            self.diff.setPlainText(f"{c.rel} es binario (RGD, modelo, textura o SGA): no se muestran líneas.\n"
                                   f"Tamaño: {_tamano(c.old_size)} → {_tamano(c.new_size)}.")


def confirmar_plan(parent: QWidget | None, titulo: str, texto: str, plan, *, avisos: Iterable[str] = (),
                   boton: str = GUARDAR, nota: str | None = NOTA_DESHACER) -> bool:
    """Muestra la vista previa común del plan y devuelve True si se acepta.

    Si calcular la vista previa falla, lo dice y devuelve False. Si el plan no cambia nada, avisa y
    devuelve False (no hay nada que guardar)."""
    try:
        cambios = [c for c in plan.preview() if c.kind != ChangeKind.UNCHANGED]
    except Exception as e:
        QMessageBox.critical(parent, "Dawn Tool", f"No se pudo preparar la vista previa: {e}")
        return False
    if not cambios:
        QMessageBox.information(parent, "Dawn Tool", "No hay nada que guardar: los archivos ya están así.")
        return False
    dlg = PreviewDialog(parent, titulo, texto, cambios, avisos, boton, nota)
    return dlg.exec() == QDialog.DialogCode.Accepted


# ------------------------------------------------------------------ deshacer

def _norm(p: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def archivos(tx: Transaction) -> set[str]:
    """Rutas absolutas (normalizadas) que tocó la transacción."""
    return {_norm(tx.root / Path(f.rel)) for f in tx.files}


def cadena(tx: Transaction, todas: Iterable[Transaction]) -> list[Transaction]:
    """`tx` y los cambios aplicados posteriores que tocaron sus archivos (también de forma indirecta),
    del más nuevo al más viejo: el orden en que hay que deshacerlos."""
    posteriores = sorted((t for t in todas if t.status == ESTADO_APLICADA and t.id != tx.id
                          and (t.created_ns, t.id) > (tx.created_ns, tx.id)),
                         key=lambda t: (t.created_ns, t.id))
    tocados = archivos(tx)
    elegidos = [tx]
    for t in posteriores:
        a = archivos(t)
        if a & tocados:
            elegidos.append(t)
            tocados |= a
    return list(reversed(elegidos))


def _carpetas_del_mod(index: "Index") -> tuple[list[str], set[str]]:
    """Carpetas y archivos sueltos que pertenecen al mod abierto: su parche y el mod original."""
    from dawn_tool.index.resolver import find_module_file
    from dawn_tool.patch import PatchMod, base_of
    r = index.resolved
    base = base_of(r.name) or r.name
    patch = PatchMod(r.game_dir, base)
    carpetas = [_norm(patch.folder)]
    sueltos = {_norm(patch.module_path)}
    modulo = find_module_file(r.game_dir, base)
    if modulo is not None:
        sueltos.add(_norm(modulo))
    for s in r.sources:
        if s.module.lower() == base.lower() and s.kind == "folder":
            carpetas.append(_norm(s.path))
    return carpetas, sueltos


def del_mod(index: "Index | None", todas: Iterable[Transaction]) -> list[Transaction]:
    """Las transacciones que tocaron el mod abierto (o todas si no hay mod)."""
    todas = list(todas)
    if index is None:
        return todas
    carpetas, sueltos = _carpetas_del_mod(index)

    def suyo(p: str) -> bool:
        return p in sueltos or any(p == c or p.startswith(c + os.sep) for c in carpetas)

    return [t for t in todas if any(suyo(p) for p in archivos(t))]


def deshacer(parent: QWidget | None, txs: list[Transaction], motivo: str = "") -> bool:
    """Pregunta y deshace `txs` en orden (el primero, el más nuevo). True si se deshizo al menos uno."""
    txs = [t for t in txs if t.status == ESTADO_APLICADA]
    if not txs:
        QMessageBox.information(parent, "Dawn Tool", "No hay cambios que deshacer.")
        return False
    if len(txs) == 1:
        t = txs[0]
        lista = "\n".join(f"  {f.rel}" for f in t.files[:15]) + ("\n  …" if len(t.files) > 15 else "")
        pregunta = (f"¿Deshacer «{t.description}» ({t.created[:16].replace('T', ' ')})?\n\n"
                    f"Estos archivos vuelven a como estaban:\n{lista}")
    else:
        lista = "\n".join(f"  • {t.description} ({t.created[:16].replace('T', ' ')})" for t in txs)
        pregunta = (f"Hay que deshacer {len(txs)} cambios, del más nuevo al más viejo, porque los posteriores "
                    f"tocaron los mismos archivos:\n{lista}\n\n¿Seguir?")
    if motivo:
        pregunta = f"{motivo}\n\n{pregunta}"
    if QMessageBox.question(parent, "Dawn Tool", pregunta) != QMessageBox.StandardButton.Yes:
        return False
    hecho = False
    for t in txs:
        try:
            t.undo()
        except ConflictError as e:
            r = QMessageBox.question(
                parent, "Dawn Tool",
                f"«{t.description}»: estos archivos cambiaron por fuera de Dawn Tool después del cambio:\n"
                + "\n".join(f"  {f}" for f in e.files[:15])
                + "\n\nSi sigues, vuelven a como estaban antes del cambio y se pierde lo que se hizo por fuera. "
                "¿Deshacer igual?")
            if r != QMessageBox.StandardButton.Yes:
                return hecho
            try:
                t.undo(force=True)
            except TransactionError as e2:
                QMessageBox.warning(parent, "Dawn Tool", str(e2))
                return hecho
        except TransactionError as e:
            QMessageBox.warning(parent, "Dawn Tool", str(e))
            return hecho
        hecho = True
    return hecho


__all__ = ["GUARDAR", "NOTA_DESHACER", "PreviewDialog", "archivos", "cadena", "confirmar_plan", "del_mod",
           "deshacer"]
