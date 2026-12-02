"""Página «Inicio»: qué hacer para empezar y, con el mod abierto, su estado de un vistazo.

Sin mod abierto muestra los pasos (carpeta del juego, mod, abrir). Con el mod abierto dice si
el parche existe o necesita reparación, si hay problemas en los .module, si quedan cambios
sin guardar en el árbol y cuál es el último log guardado, con enlaces a la herramienta que
resuelve cada cosa. Debajo van los detalles técnicos del mod (cadena de módulos y orígenes).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from dawn_tool import config

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow

_OK, _AVISO, _ERROR, _PASO = "#2e7d32", "#ef6c00", "#c62828", "#546e7a"


def _fila(color: str, simbolo: str, texto: str) -> str:
    return (f"<tr><td style='color:{color}; padding-right:8px; font-size:15px'>{simbolo}</td>"
            f"<td style='padding-bottom:6px'>{texto}</td></tr>")


def _log_date(path) -> str:
    """Fecha legible de una copia `warnings_AAAA-MM-DD_HHMMSS.log`."""
    try:
        d = datetime.strptime(path.stem.removeprefix("warnings_"), "%Y-%m-%d_%H%M%S")
        return d.strftime("%d-%m-%Y %H:%M")
    except ValueError:
        return path.name


class HomePage(QWidget):
    def __init__(self, win: "MainWindow", details: QWidget) -> None:
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

        self.estado = QLabel()
        self.estado.setWordWrap(True)
        self.estado.setTextFormat(Qt.TextFormat.RichText)
        self.estado.linkActivated.connect(self._enlace)
        marco = QFrame()
        marco.setFrameShape(QFrame.Shape.StyledPanel)
        marco.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        mv = QVBoxLayout(marco)
        mv.addWidget(self.estado)
        v.addWidget(marco)

        self.acciones = QWidget()
        g = QGridLayout(self.acciones)
        g.setContentsMargins(0, 4, 0, 4)
        botones = [
            ("Probar el mod en el juego", "Abre Dark Crusade con el mod (y el parche) y al cerrar explica el log",
             None),
            ("Cambiar el daño de una unidad", "Elige una unidad y cambia el daño de sus armas", "tab_dano"),
            ("Agregar o quitar unidades de un edificio", "Árbol tecnológico de cada raza", "tab_arbol"),
            ("Traer una unidad de otro mod", "Copia una unidad con todo lo que necesita", "tab_tras"),
            ("Traducir textos", "Qué falta traducir y qué cambió en el original", "tab_trad"),
            ("Buscar en el mod", "Un texto, campo, ruta o número", "pag_buscar"),
        ]
        for k, (texto, ayuda, destino) in enumerate(botones):
            b = QPushButton(texto)
            b.setToolTip(ayuda)
            b.setMinimumHeight(34)
            if destino is None:
                b.clicked.connect(self._lanzar)
            else:   # las páginas se crean después que esta: se buscan al pulsar
                b.clicked.connect(lambda _=False, a=destino: win.nav.show_page(getattr(win, a)))
            g.addWidget(b, k // 3, k % 3)
        v.addWidget(self.acciones)

        self.lbl_det = QLabel("<b>Detalles del mod</b>")
        v.addWidget(self.lbl_det)
        v.addWidget(details, 1)
        self.details = details
        v.addStretch(0)   # sin mod, los pasos quedan arriba

    # ------------------------------------------------------------------ estado

    def refresh(self) -> None:
        win = self.win
        if win.index is None:
            self._pasos()
            return
        self.acciones.show()
        self.lbl_det.show()
        self.details.show()
        filas = []
        r = win.index.resolved
        filas.append(_fila(_OK, "●", f"<b>{r.name}</b> abierto: {len(r.modules)} módulos, idioma {r.language}."))

        patch_tab = win.tab_patch
        patch = patch_tab._patch()
        if patch is None:
            filas.append(_fila(_PASO, "○", "Todavía no hay mod de parches. Se crea solo la primera vez que guardes "
                                           "un cambio; el mod original nunca se toca. <a href='parche'>Ver «Parche»</a>"))
        elif patch_tab.needs_repair:
            filas.append(_fila(_ERROR, "✖", "<b>El parche necesita reparación</b> (" + ", ".join(patch_tab.needs_repair)
                                            + "). <a href='parche'>Repararlo en «Parche»</a>"))
        else:
            n = len(patch_tab.book.recetas) if patch_tab.book else 0
            filas.append(_fila(_OK, "✔", f"Parche <b>{patch.name}</b> al día, con {n} recetas. "
                                         "En el juego, elige este mod para jugar con los cambios."))

        errores = sum(1 for i in r.issues if i.severity == "error")
        avisos = sum(1 for i in r.issues if i.severity == "aviso")
        if errores:
            filas.append(_fila(_ERROR, "✖", f"{errores} errores en los .module. Ver los detalles abajo."))
        elif avisos:
            filas.append(_fila(_AVISO, "!", f"{avisos} avisos en los .module (no impiden jugar). Ver los detalles abajo."))

        sesion = getattr(win.tab_arbol, "sesion", None)
        n = len(sesion.changes) if sesion else 0
        if n:
            filas.append(_fila(_AVISO, "!", f"{n} cambios del árbol tecnológico sin guardar. "
                                            "<a href='arbol'>Guardarlos o descartarlos</a>"))

        from dawn_tool.logs import store
        logs = store.archived()
        if logs:
            filas.append(_fila(_PASO, "○", f"Último log guardado: {_log_date(logs[0])}. "
                                           "<a href='errores'>Revisarlo en «Errores del juego»</a>"))
        else:
            filas.append(_fila(_PASO, "○", "Todavía no hay logs guardados. Prueba el mod en el juego para revisar "
                                           "si aparecen errores."))
        self.estado.setText("<table>" + "".join(filas) + "</table>")

    def _pasos(self) -> None:
        cfg = self.win.cfg
        juego = cfg.game_dir is not None and config.is_game_dir(cfg.game_dir)
        hay_mods = self.win.cmb_mod.count() > 0
        filas = [
            _fila(_OK if juego else _PASO, "✔" if juego else "1",
                  f"Carpeta de Dark Crusade: <b>{cfg.game_dir}</b>" if juego else
                  "Elige la carpeta de Dark Crusade con «Cambiar…» (arriba)."),
            _fila(_OK if hay_mods else _PASO, "✔" if hay_mods else "2",
                  "Elige el mod en la lista de arriba." if hay_mods else "Elige el mod (aparecen al elegir el juego)."),
            _fila(_PASO, "3", "Pulsa «Abrir mod». La primera vez tarda unos segundos; después usa la caché."),
        ]
        texto = ("<p style='font-size:15px'><b>Para empezar</b></p><table>" + "".join(filas) + "</table>"
                 "<p>Dawn Tool no escribe en el mod: los cambios van a un mod de parches aparte, siempre con "
                 "vista previa, respaldo y deshacer. «Errores del juego» y «Comparar versiones» funcionan sin "
                 "abrir el mod.</p>")
        self.estado.setText(texto)
        self.acciones.hide()
        self.lbl_det.hide()
        self.details.hide()

    # ---------------------------------------------------------------- enlaces

    def _enlace(self, destino: str) -> None:
        win = self.win
        pagina = {"parche": win.tab_patch, "arbol": win.tab_arbol, "errores": win.tab_err}.get(destino)
        if pagina is not None:
            win.nav.show_page(pagina)

    def _lanzar(self) -> None:
        self.win.nav.show_page(self.win.tab_err)
        self.win.tab_err._lanzar()

    def showEvent(self, ev) -> None:  # noqa: N802
        self.refresh()
        super().showEvent(ev)
