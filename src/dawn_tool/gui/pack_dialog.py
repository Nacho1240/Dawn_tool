"""Diálogo «Empaquetar para publicar» (herramienta 8)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout,
)

from dawn_tool.pack import packager as pk

if TYPE_CHECKING:
    from dawn_tool.gui.main_window import MainWindow


class PackDialog(QDialog):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.pp: pk.PackPlan | None = None
        self.setWindowTitle("Empaquetar para publicar")
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Arma, en una carpeta aparte, una copia del mod lista para publicar: un .module que apunta a un SGA con "
            "lo que hoy está suelto en Data, y los textos de Locale. El mod instalado no se toca."))
        h = QHBoxLayout()
        h.addWidget(QLabel("Módulo:"))
        self.cmb = QComboBox()
        for m in win.index.resolved.modules:
            if m.name.lower() not in pk.GAME_MODULES:
                self.cmb.addItem(m.name, m.name)
        self.cmb.currentIndexChanged.connect(lambda _i: self._revisar())
        h.addWidget(self.cmb, 1)
        self.chk_red = QCheckBox("Dejar fuera las copias idénticas al juego base")
        self.chk_red.toggled.connect(lambda _b: self._revisar())
        h.addWidget(self.chk_red)
        lay.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(QLabel("Carpeta de salida:"))
        self.txt_out = QLineEdit(str(Path.home() / "Documents" / "DawnTool" / "paquetes"))
        h.addWidget(self.txt_out, 1)
        b = QPushButton("Elegir…")
        b.clicked.connect(self._elegir)
        h.addWidget(b)
        lay.addLayout(h)
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        lay.addWidget(self.txt, 1)
        h = QHBoxLayout()
        h.addStretch(1)
        self.btn_probar = QPushButton("Probar el paquete en el juego…")
        self.btn_probar.setToolTip("Instala el paquete como un módulo de prueba aparte (DTprueba_…), abre el juego "
                                   "con él y lo desinstala al cerrarlo. El mod y su parche no se tocan.")
        self.btn_probar.clicked.connect(self._probar)
        h.addWidget(self.btn_probar)
        self.btn = QPushButton("Empaquetar")
        self.btn.clicked.connect(self._empaquetar)
        h.addWidget(self.btn)
        lay.addLayout(h)
        self._revisar()

    def _elegir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.txt_out.text())
        if d:
            self.txt_out.setText(d)

    def _revisar(self) -> None:
        mod = self.cmb.currentData()
        if not mod:
            return
        try:
            self.pp = pk.plan_pack(self.win.index, mod, skip_redundant=self.chk_red.isChecked())
        except Exception as e:
            self.pp = None
            self.txt.setPlainText(str(e))
            self.btn.setEnabled(False)
            return
        pp = self.pp
        partes = [f"{len(pp.files)} archivos van al SGA {pp.mod_folder}\\{pp.archive_name}.sga."]
        for i in pp.issues:
            partes.append(f"[{i.severity}] {i.text}")
        if pp.junk:
            partes.append(f"\nNo se empaquetan {len(pp.junk)} archivos de desarrollo:")
            partes += [f"  {j}" for j in pp.junk[:200]]
        if pp.redundant:
            accion = "quedan fuera" if self.chk_red.isChecked() else "se incluyen; puedes dejarlos fuera"
            partes.append(f"\n{len(pp.redundant)} archivos son idénticos a los del juego base ({accion}):")
            partes += [f"  {r}" for r in pp.redundant[:200]]
        partes.append(f"\n{pp.module}.module del paquete:\n{pp.module_text}")
        self.txt.setPlainText("\n".join(partes))
        self.btn.setEnabled(not pp.errors)
        self.btn_probar.setEnabled(not pp.errors)

    def _empaquetar(self) -> None:
        if self.pp is None:
            return
        out, pp, idx = Path(self.txt_out.text().strip()), self.pp, self.win.index

        def fin(res) -> None:
            QMessageBox.information(self, "Dawn Tool", f"Listo: {res['archivos']} archivos en el SGA "
                                    f"({res['tamano_sga'] / 1e6:.1f} MB) y {res['textos']} textos, en {out}.")

        self.win._correr(lambda p: pk.pack(idx, pp, out, progress=p), fin, "Empaquetando…")

    # ------------------------------------------------------------ prueba en el juego

    def _probar(self) -> None:
        if self.pp is None:
            return
        import tempfile

        from dawn_tool import config
        from dawn_tool.gui.patch_tab import confirmar, preview_lines
        idx, pp = self.win.index, self.pp
        game = idx.resolved.game_dir
        work_root = config.data_dir() / "tmp"
        work_root.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=work_root) as work:
                plan, nombre = pk.plan_test_install(idx, pp, work)
                lineas = preview_lines(plan)
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        texto = (f"Se instala el módulo de prueba <b>{nombre}</b> (en el menú del juego empieza con «SGA»), con respaldo. Requiere a "
                 f"los mismos mods que {pp.module}, pero sus datos están <b>solo en el SGA</b>: si en el juego ves "
                 f"los cambios, es que el juego lee los SGA de Dawn Tool. Al cerrar el juego se desinstala solo. "
                 f"{pp.module} y el mod original no se tocan.")
        if not confirmar(self, "Probar el paquete en el juego", texto, lineas):
            return
        try:
            tx = plan.apply()
        except Exception as e:
            QMessageBox.critical(self, "Dawn Tool", str(e))
            return
        self.btn_probar.setEnabled(False)

        def trabajo(progress):
            from dawn_tool.logs import launcher
            try:
                return launcher.run_and_collect(game, nombre, progress=lambda t: progress(t, 0, 0)), None
            except Exception as e:  # se desinstala igual
                return None, e

        def fin(res) -> None:
            ruta, error = res
            self.btn_probar.setEnabled(True)
            try:
                tx.undo(force=True)
                quitado = f"El módulo de prueba {nombre} se desinstaló."
            except Exception as e:
                quitado = (f"No se pudo desinstalar {nombre}: {e}. Deshazlo desde «Errores» → «Historial» "
                           f"(transacción {tx.id}).")
            if error is not None:
                QMessageBox.warning(self, "Dawn Tool", f"No se pudo abrir el juego: {error}\n\n{quitado}")
                return
            QMessageBox.information(self, "Dawn Tool", resultado_prueba(ruta, nombre) + "\n\n" + quitado)
            self.win.tab_err.cargar()

        self.win._correr(trabajo, fin, f"Juego abierto con {nombre}; se espera a que lo cierres…")


def resultado_prueba(ruta, nombre: str) -> str:
    """Qué dice el log de la prueba: si el juego cargó el módulo de prueba o lo rechazó."""
    from dawn_tool.logs import WarningsLog, diagnose
    if ruta is None:
        return "El juego no dejó un log nuevo (no llegó a arrancar)."
    log = WarningsLog.read(ruta)
    rechazo = [f for f in diagnose(log, find_refs=False).findings if f.rule == "mod_rechazado"]
    if rechazo:
        return f"El juego rechazó el módulo de prueba: {rechazo[0].cause}"
    if any(b.name.lower() == nombre.lower() for b in log.blocks):
        return (f"El juego cargó {nombre}. Si viste los cambios del parche (por ejemplo, el daño de las armas), el "
                "juego lee los SGA de Dawn Tool: cuéntaselo a Claude para anotarlo. El log quedó guardado en «Errores».")
    return f"El log no muestra que se haya cargado {nombre}: revísalo en «Errores»."
