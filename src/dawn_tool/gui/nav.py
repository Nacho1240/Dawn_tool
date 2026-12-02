"""Navegación de la ventana principal: panel lateral con las herramientas agrupadas por tarea.

Cada herramienta es una página de un QStackedWidget. Las páginas que necesitan el mod abierto
se ven en gris hasta que se abre. Las herramientas que nacieron como diálogos se muestran como
página con `DialogPage`, que crea el diálogo al mostrarlo y lo rehace cuando cambia el mod.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

_PAGE = Qt.ItemDataRole.UserRole


class DialogPage(QWidget):
    """Muestra dentro de la ventana un QDialog que lee el mod abierto al crearse."""

    def __init__(self, factory: Callable[[], QDialog], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._factory = factory
        self.dialog: QDialog | None = None
        self._mod: str | None = None
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)

    def ensure(self) -> QDialog:
        if self.dialog is None:
            d = self._factory()
            d.setWindowFlags(Qt.WindowType.Widget)
            d.reject = lambda: None      # Esc no debe esconder la página
            self._lay.addWidget(d)
            d.show()
            self.dialog = d
        return self.dialog

    def reset(self, mod: str | None = None) -> None:
        """Se abrió un mod. Si es otro, el diálogo se vuelve a crear (si es el mismo, que se
        recargó después de escribir, se conserva lo que el usuario estaba viendo)."""
        if mod is not None and mod == self._mod:
            return
        self._mod = mod
        if self.dialog is not None:
            self._lay.removeWidget(self.dialog)
            self.dialog.deleteLater()
            self.dialog = None
        if self.isVisible():
            self.ensure()

    def showEvent(self, ev) -> None:  # noqa: N802
        self.ensure()
        super().showEvent(ev)


class Navigator(QWidget):
    """Lista de herramientas agrupadas a la izquierda y la herramienta elegida a la derecha."""

    changed = Signal(QWidget)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumWidth(190)
        self.tree.setMaximumWidth(260)
        self.stack = QStackedWidget()
        self.title = QLabel()
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setBold(True)
        self.title.setFont(f)
        self.help = QLabel()
        self.help.setWordWrap(True)
        self.help.setStyleSheet("color: palette(placeholder-text);")

        der = QWidget()
        dv = QVBoxLayout(der)
        dv.setContentsMargins(6, 0, 0, 0)
        dv.addWidget(self.title)
        dv.addWidget(self.help)
        dv.addWidget(self.stack, 1)
        split = QSplitter()
        split.addWidget(self.tree)
        split.addWidget(der)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        self._groups: dict[str, QTreeWidgetItem] = {}
        self._items: dict[int, QTreeWidgetItem] = {}       # id(página) → fila
        self._info: dict[int, tuple[str, str, bool]] = {}  # id(página) → (título, ayuda, necesita el mod)
        self._enabled = False
        self.tree.currentItemChanged.connect(self._elegido)

    # ------------------------------------------------------------------ armar

    def add(self, group: str, title: str, page: QWidget, help: str = "", needs_mod: bool = True) -> QWidget:
        g = self._groups.get(group)
        if g is None:
            g = QTreeWidgetItem(self.tree, [group])
            fuente = QFont(g.font(0))
            fuente.setBold(True)
            g.setFont(0, fuente)
            g.setFlags(Qt.ItemFlag.ItemIsEnabled)          # no se puede elegir
            g.setExpanded(True)
            self._groups[group] = g
        it = QTreeWidgetItem(g, [title])
        it.setData(0, _PAGE, id(page))
        it.setToolTip(0, help)
        self.stack.addWidget(page)
        self._items[id(page)] = it
        self._info[id(page)] = (title, help, needs_mod)
        if self.tree.currentItem() is None:
            self.tree.setCurrentItem(it)
        self._estado(it, page)
        return page

    # ------------------------------------------------------------------ estado

    def set_mod_open(self, on: bool) -> None:
        self._enabled = on
        for i in range(self.stack.count()):
            p = self.stack.widget(i)
            self._estado(self._items[id(p)], p)

    def is_enabled(self, page: QWidget) -> bool:
        return self._enabled or not self._info[id(page)][2]

    def _estado(self, it: QTreeWidgetItem, page: QWidget) -> None:
        on = self.is_enabled(page)
        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        it.setFlags(flags if on else Qt.ItemFlag.NoItemFlags)
        it.setToolTip(0, self._info[id(page)][1] if on else "Abre un mod para usar esta herramienta.")

    # ---------------------------------------------------------------- navegar

    def show_page(self, page: QWidget) -> None:
        self.tree.setCurrentItem(self._items[id(page)])

    def current(self) -> QWidget:
        return self.stack.currentWidget()

    def pages(self) -> list[QWidget]:
        return [self.stack.widget(i) for i in range(self.stack.count())]

    def set_title(self, page: QWidget, title: str) -> None:
        """Cambia el nombre que se ve en la lista (por ejemplo, con un contador)."""
        self._items[id(page)].setText(0, title)

    def _elegido(self, cur: QTreeWidgetItem | None, _prev) -> None:
        if cur is None:
            return
        pid = cur.data(0, _PAGE)
        if pid is None:
            return
        page = next(p for p in self.pages() if id(p) == pid)
        titulo, ayuda, _n = self._info[pid]
        self.title.setText(titulo)
        self.help.setText(ayuda)
        self.help.setVisible(bool(ayuda))
        self.stack.setCurrentWidget(page)
        self.changed.emit(page)
