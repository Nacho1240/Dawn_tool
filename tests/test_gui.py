"""Prueba de humo de la interfaz, sin pantalla (QT_QPA_PLATFORM=offscreen)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="PySide6 no instalado (extra gui)")

import synth  # noqa: E402
from dawn_tool import config  # noqa: E402
from dawn_tool.formats.rgd import RgdFile, RgdTable  # noqa: E402

from PySide6.QtCore import QThreadPool  # noqa: E402


def _esperar(app, cond, segundos=30):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()
        if cond():
            return
    raise AssertionError("la tarea no terminó a tiempo")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_abrir_mod_archivos_y_buscar(app, tmp_path, monkeypatch):
    unidad = RgdFile()
    w = RgdTable()
    w["weapon"] = "weapon\\chaos_bolter.lua"
    unidad.root["combat_ext"] = w
    mod = ([("UIName", "Mi Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
            ("RequiredMod.1", "DXP2")],
           {"Data/attrib/ebps/marine.rgd": unidad.to_bytes(),
            # de aquí salen los nombres de campo del diccionario
            "Data/attrib/ebps/nombres.lua": b'GameData["combat_ext"]["weapon"] = 1\n'})
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": mod})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    mods = [win.cmb_mod.itemData(i) for i in range(win.cmb_mod.count())]
    assert "MiMod" in mods and "W40k" not in mods  # W40k no es jugable
    assert win.cmb_mod.currentData() == "MiMod"
    assert not win.tabs.isTabEnabled(1)

    win._abrir()
    _esperar(app, lambda: win.index is not None)
    assert win.tabs.isTabEnabled(1) and win.tabs.isTabEnabled(2)
    assert "MiMod → DXP2 → W40k" in win.lbl_cadena.text()
    assert win.tbl_origenes.rowCount() == len(win.index.sources)

    win.ir_a("attrib/ebps/marine.rgd")
    assert win.tbl_versiones.rowCount() == 1
    raiz = win.tree_rgd.topLevelItem(0)
    assert raiz.text(0) == "combat_ext" and raiz.child(0).text(0) == "weapon"

    win.txt_filtro.setText("attrib/weapon/*.rgd")
    assert win.proxy_rutas.rowCount() == len(win.index.glob("attrib/weapon/*.rgd")) > 0

    win.txt_buscar.setText("weapon\\chaos_bolter")
    win._buscar()
    _esperar(app, lambda: win.btn_buscar.isEnabled() and win.tbl_res.rowCount() > 0)
    assert win.tbl_res.item(0, 0).text() == "attrib/ebps/marine.rgd"
    assert win.tbl_res.item(0, 2).text() == "combat_ext/weapon"
    win.close()
