"""Prueba de humo de la interfaz, sin pantalla (QT_QPA_PLATFORM=offscreen)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="PySide6 no instalado (extra gui)")

import synth  # noqa: E402
from dawn_tool import config  # noqa: E402
from dawn_tool.formats.rgd import RgdFile, RgdTable  # noqa: E402

from PySide6.QtCore import QThreadPool, Qt  # noqa: E402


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
    assert not win.nav.is_enabled(win.pag_archivos)
    win.pag_resumen.refresh()
    assert "Para empezar" in win.pag_resumen.estado.text()

    win._abrir()
    _esperar(app, lambda: win.index is not None)
    assert win.nav.is_enabled(win.pag_archivos) and win.nav.is_enabled(win.pag_buscar)
    win.pag_resumen.refresh()
    assert "MiMod</b> abierto" in win.pag_resumen.estado.text()
    assert "no hay mod de parches" in win.pag_resumen.estado.text()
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

    # pestaña Texturas: los modelos falsos de make_game no son chunky → se informan como dañados
    win.tab_tex._revisar()
    _esperar(app, lambda: win.tab_tex.rep is not None and win.tab_tex.btn.isEnabled())
    assert win.tab_tex.rep.errors and "no se pudieron leer" in win.tab_tex.lbl.text()
    win.close()


def _fin_tareas(app):
    _esperar(app, lambda: QThreadPool.globalInstance().activeThreadCount() == 0)


def test_dano_vista_previa_aplicar_y_deshacer(app, tmp_path, monkeypatch):
    import test_attrib
    from dawn_tool.attrib.damage import weapon_damage
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    from PySide6.QtWidgets import QMessageBox

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_attrib.MOD})
    (g / "DXP2" / "DXP2Data.sga").write_bytes(synth.make_sga({"attrib/weapon/plasma.rgd": test_attrib.arma(30, 40)}))
    from dawn_tool.patch import PatchMod
    PatchMod(g, "MiMod").plan_create().apply()
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    from dawn_tool.gui import changes
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None and win.tab_dano.users is not None)
    tab = win.tab_dano
    assert tab.cmb_modo.currentIndex() == 0 and tab.model.stringList() == [
        "Escuadra de marines — attrib/sbps/escuadra_marines.rgd"]
    tab._elegir(tab.model.stringList()[0])
    assert tab.cmb_miembro.count() == 3 and tab.unit == "attrib/ebps/marine.rgd"
    assert "Escuadra de marines" in tab.lbl_squad.text()
    tab.cmb_miembro.setCurrentIndex(1)
    assert tab.unit == "attrib/ebps/sargento.rgd" and tab.tbl.rowCount() == 1
    tab.cmb_modo.setCurrentIndex(1)
    assert "attrib/ebps/marine.rgd" in tab.model.stringList()
    tab._unidad("attrib/ebps/marine.rgd")
    assert tab.tbl.rowCount() == 3
    assert tab.tbl.item(0, 8).text() == "2 unidades"          # el bólter lo comparte el sargento
    tab.tbl.item(0, 0).setCheckState(Qt.CheckState.Unchecked)  # solo plasma y espada
    tab.pct.setValue(50)
    tab._preview()
    assert {(r.weapon, r.field) for r in tab.dp.rows} == {
        ("attrib/weapon/plasma.rgd", "min_damage"), ("attrib/weapon/plasma.rgd", "max_damage"),
        ("attrib/weapon/espada.rgd", "min_damage"), ("attrib/weapon/espada.rgd", "max_damage")}
    assert tab.btn_apl.isEnabled() and "MiMod" in tab.lbl_prev.text()
    tab._aplicar()
    _esperar(app, lambda: win.index is not None and win.tab_dano.users is not None)
    _fin_tareas(app)
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i2, "attrib/weapon/espada.rgd")["min_damage"] == 60.0
    assert weapon_damage(i2, "attrib/weapon/plasma.rgd")["min_damage"] == 45.0
    i2.close()
    fila = next(r for r in range(tab.tbl.rowCount()) if "espada" in tab.tbl.item(r, 3).text())
    assert tab.tbl.item(fila, 7).text() == "+50 %"            # respecto al original
    win.deshacer_ultimo()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    i3 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i3, "attrib/weapon/espada.rgd")["min_damage"] == 40.0
    assert i3.winner("attrib/weapon/plasma.rgd").source.module == "DXP2"  # la copia del mod se borró
    i3.close()
    win.close()


def test_errores_analiza_el_log(app, tmp_path, monkeypatch):
    import test_logs
    from dawn_tool.logs import store

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_logs.MOD})
    (g / "warnings.log").write_text(test_logs.LOG_MOD, encoding="latin-1")
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    tab = win.tab_err
    assert win.nav.is_enabled(tab)  # funciona sin abrir el mod
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    tab._traer()
    _esperar(app, lambda: tab.diag is not None)
    _fin_tareas(app)
    assert len(store.archived()) == 1 and tab.cmb.count() == 1
    primero = tab.tree.topLevelItem(0)
    assert primero.text(1) == "error"
    tipos = {tab.tree.topLevelItem(i).text(1) for i in range(tab.tree.topLevelItemCount())}
    assert "ruido" not in tipos
    tab.chk_ruido.setChecked(True)
    assert "ruido" in {tab.tree.topLevelItem(i).text(1) for i in range(tab.tree.topLevelItemCount())}
    # una fila de detalle con archivo lleva a «Archivos»
    trad = next(tab.tree.topLevelItem(i) for i in range(tab.tree.topLevelItemCount())
                if "otro idioma" in tab.tree.topLevelItem(i).text(0))
    hijo = trad.child(0)
    tab.tree.setCurrentItem(hijo)
    assert "Causa:" in tab.txt.toPlainText()
    tab._doble_clic(hijo, 0)
    assert win.nav.current() is win.pag_archivos and win.tbl_versiones.rowCount() == 1
    win.close()


def test_errores_historial_y_deshacer(app, tmp_path, monkeypatch):
    import test_logs
    from dawn_tool.logs import store
    from dawn_tool.safety.transaction import ChangePlan

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_logs.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    rgd = "Data/attrib/ebps/races/x/marine.rgd"
    (g / "MiMod" / rgd).parent.mkdir(parents=True, exist_ok=True)
    (g / "MiMod" / rgd).write_bytes(b"original")
    plan = ChangePlan(g / "MiMod", "Cambio de prueba")
    plan.write(rgd, b"cambiado")
    tx = plan.apply()
    d = store.logs_dir()
    d.mkdir(parents=True)
    cab = ("10:00:04.58   DARKCRUSADE started at {f} 10:00\n10:00:05.00   MOD -- Initializing Mod MiMod, 1.0\n")
    (d / "warnings_2000-01-01_100004.log").write_text(cab.format(f="2000-01-01")
                                                      + "Application closed without errors\n", encoding="latin-1")
    (d / "warnings_2099-01-01_100004.log").write_text(
        cab.format(f="2099-01-01") + "10:00:10.00   SIM -- Failed to load blueprint for "
        "data:attrib\\ebps\\races\\x\\marine.rgd!\nApplication closed without errors\n", encoding="latin-1")

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    tab = win.tab_err
    tab.cargar()
    assert tab.cmb.currentData().endswith("2099-01-01_100004.log")
    tab._analizar()
    _esperar(app, lambda: tab.hist is not None)
    _fin_tareas(app)
    assert tab.hist.baseline and "1 nuevos" in tab.tabs.tabText(1)
    nuevos = tab.tree_hist.topLevelItem(0)
    problema = nuevos.child(0)
    assert "marine.rgd" in problema.text(0)
    fila = problema.child(0)
    assert "Cambio de prueba" in fila.text(0) and "tocó" in fila.text(2)
    tab.tree_hist.setCurrentItem(fila)
    assert tab.btn_deshacer.isEnabled()
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    tab._deshacer()
    assert (g / "MiMod" / rgd).read_bytes() == b"original"
    from dawn_tool.safety.transaction import load_transaction
    assert load_transaction(tx.id).status == "deshecha"
    _fin_tareas(app)
    win.close()


def test_parche_crear_y_recetas(app, tmp_path, monkeypatch):
    import test_attrib
    from dawn_tool.gui import changes
    from dawn_tool.patch import RecipeBook

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_attrib.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    vistos = []
    monkeypatch.setattr(changes, "confirmar_plan", lambda _p, _t, texto, plan, **_k: vistos.append(
        [f"{c.kind.value}: {c.rel}" for c in plan.preview()]) or True)

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    tab = win.tab_patch
    assert tab.btn_crear.isEnabled() and not tab.btn_reaplicar.isEnabled()
    assert win.asegurar_parche() is False  # lo crea y vuelve a abrir el mod
    assert vistos[0] == ["crear: DawnTool_MiMod.module", "crear: DawnTool_MiMod/recetas.json"]
    _esperar(app, lambda: win.index is not None and win.index.resolved.name == "DawnTool_MiMod")
    _fin_tareas(app)
    assert [win.cmb_mod.itemData(i) for i in range(win.cmb_mod.count())].count("DawnTool_MiMod") == 0
    assert tab.btn_reaplicar.isEnabled() and "DawnTool_MiMod" in tab.lbl.text()
    assert win.asegurar_parche() is True

    # un cambio con receta, y la pestaña lo muestra
    from dawn_tool.attrib.damage import plan_damage
    plan_damage(win.index, ["attrib/weapon/espada.rgd"], 10).plan.apply()
    win.recargar()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    assert tab.tbl.rowCount() == 1 and "espada" in tab.tbl.item(0, 1).text()
    tab._detalle(0)
    assert "×1.1" in tab.txt.toPlainText()
    assert len(RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas) == 1
    win.close()


def test_textos_editar_y_guardar_en_el_parche(app, tmp_path, monkeypatch):
    import test_texts
    from dawn_tool.formats.ucs import UcsFile
    from dawn_tool.gui import changes

    mod = (test_texts.MOD[0], {k: v for k, v in test_texts.MOD[1].items() if "Extra" not in k})
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": mod})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_txt
    assert tab._doc().name == "MiMod.ucs" and tab.tbl.rowCount() == 3
    tab.tbl.item(0, 1).setText("Uno")             # 5000
    tab._nuevo()                                  # primer ID libre: 5001
    fila = next(r for r in range(tab.tbl.rowCount()) if tab.tbl.item(r, 0).text() == "5001")
    tab.tbl.item(fila, 1).setText("dos")
    assert tab.pend[id(tab._doc())] == {5000: "Uno", 5001: "dos"} and tab.btn_guardar.isEnabled()
    tab.txt_filtro.setText("tres")
    assert sum(not tab.tbl.isRowHidden(r) for r in range(tab.tbl.rowCount())) == 1
    tab._guardar()                                # sin parche: lo crea y vuelve a abrir
    _esperar(app, lambda: win.index is not None and win.index.resolved.name == "DawnTool_MiMod")
    _fin_tareas(app)
    tab.pend = {id(tab._doc()): {5000: "Uno", 5001: "dos"}}
    tab._guardar()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    copia = g / "DawnTool_MiMod" / "Locale" / "Spanish" / "MiMod.ucs"
    assert UcsFile.read(copia).get(5001) == "dos"
    assert tab._doc().module == "DawnTool_MiMod"   # ahora se muestra la copia que carga el juego
    tab._revisar()
    _esperar(app, lambda: tab.refs is not None)
    _fin_tareas(app)
    textos = [tab.tree.topLevelItem(i).text(0) for i in range(tab.tree.topLevelItemCount())]
    assert any(t.startswith("Textos que usa el mod y no existen (2)") for t in textos)   # 5005 y 9999
    win.close()


def test_traduccion(app, tmp_path, monkeypatch):
    import test_translate
    from dawn_tool.formats.ucs import UcsFile
    from dawn_tool.gui import changes
    from dawn_tool.patch import PatchMod

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_translate.MOD})
    PatchMod(g, "MiMod").plan_create().apply()
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "DawnTool_MiMod")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_trad
    assert tab.cmb_lang.currentData() == "english" and tab.cmb_file.currentData() == "MiMod.ucs"
    assert tab.tbl.rowCount() == 4                                   # sin traducir
    fila = next(r for r in range(tab.tbl.rowCount()) if tab.tbl.item(r, 0).text() == "5000")
    tab.tbl.item(fila, 2).setText("Marine espacial")
    assert tab.edits == {("MiMod.ucs", 5000): "Marine espacial"}
    tab._guardar()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    copia = g / "DawnTool_MiMod" / "Locale" / "Spanish" / "MiMod.ucs"
    assert UcsFile.read(copia).get(5000) == "Marine espacial"
    # 5002 tiene el mismo original («Marine»): la sugerencia sale de la memoria
    tab._sugerencias()
    assert tab.edits == {("MiMod.ucs", 5002): "Marine espacial"}
    win.close()


def test_edicion_masiva(app, tmp_path, monkeypatch):
    import test_bulk
    from dawn_tool.attrib.damage import weapon_damage
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    from dawn_tool.patch import PatchMod

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_bulk.MOD})
    PatchMod(g, "MiMod").plan_create().apply()
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    from dawn_tool.gui import changes
    vistos = []
    monkeypatch.setattr(changes, "confirmar_plan", lambda _p, titulo, texto, plan, **_k: vistos.append(texto) or True)

    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_bulk
    tab.cmb_race.setCurrentIndex(tab.cmb_race.findData("tyranids"))
    tab.cmb_stat.setCurrentIndex(tab.cmb_stat.findData("max_damage"))
    tab._buscar()
    _esperar(app, lambda: tab.tbl.rowCount() > 0)
    assert tab.tbl.rowCount() == 4  # garra, escupidor, compartida y la que no usa nadie
    tab.pct.setValue(100)
    tab._preview()
    assert len(tab.bp.rows) == 4 and tab.btn_apl.isEnabled()
    tab._aplicar()
    assert "Se cambian 4 valores" in vistos[0]
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i2, "attrib/weapon/tyranids_garra.rgd")["max_damage"] == 60.0
    i2.close()
    win.close()


def test_dialogo_diccionario(app, tmp_path, monkeypatch):
    import test_coverage
    from dawn_tool.formats.rgd_hash import name_hash

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_coverage.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    win._diccionario()
    dlg = win._dlg_dic
    _esperar(app, lambda: dlg.cov is not None)
    assert dlg.tbl.rowCount() == 1 and "Aprendidos ahora: 4" in dlg.lbl.text()
    assert win.dic.name_of(name_hash("faith")) == "faith"
    dlg.txt.setText("zzz_secreto")
    dlg._probar()
    assert "Correcto" in dlg.lbl_probar.text() and dlg.tbl.rowCount() == 0
    win.close()


def test_comparar_versiones(app, tmp_path, monkeypatch):
    import test_attrib
    import test_versions
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_attrib.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    viejo = tmp_path / "MiMod_viejo"
    test_versions._escribir(viejo, {"Data/attrib/weapon/espada.rgd": test_versions._arma(1, 2)})

    from dawn_tool.gui.main_window import MainWindow
    from dawn_tool.gui.versions_dialog import VersionsDialog
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None and win.tab_dano.users is not None)
    _fin_tareas(app)
    dlg = VersionsDialog(win)
    assert dlg.cmb_nuevo.currentText().endswith("MiMod")
    dlg.txt_viejo.setText(str(viejo))
    dlg._comparar()
    _esperar(app, lambda: dlg.diff is not None)
    _fin_tareas(app)
    titulos = [dlg.tree.topLevelItem(i).text(0) for i in range(dlg.tree.topLevelItemCount())]
    assert any(t.startswith("Archivos cambiados (1)") for t in titulos)
    # marine usa la espada que cambió; las unidades que la carpeta vieja no tenía también cuentan
    from dawn_tool.diff.versions import affected_units
    af = {a.unit: a.reasons for a in affected_units(dlg.diff, win.tab_dano.users)}
    assert f"Unidades afectadas ({len(af)})" in titulos
    assert any(r.startswith("arma espada.rgd: cambiado") for r in af["attrib/ebps/marine.rgd"])
    win.close()


def test_dialogo_conflictos(app, tmp_path, monkeypatch):
    import test_conflicts
    from test_versions import _arma
    b = test_conflicts._mod("ModB", {"attrib/weapon/w.rgd": _arma(10, 20)})
    a = test_conflicts._mod("ModA", {"attrib/weapon/w.rgd": _arma(15, 20)})
    g = synth.make_game(tmp_path / "juego", extra_modules={"ModB": b, "ModA": a})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "ModA")

    from dawn_tool.gui.conflicts_dialog import ConflictsDialog
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    dlg = ConflictsDialog(win)
    assert [dlg.cmb.itemData(i) for i in range(dlg.cmb.count())] == ["ModB"]
    dlg._comparar()
    _esperar(app, lambda: dlg.rep is not None)
    _fin_tareas(app)
    raiz = dlg.tree.topLevelItem(0)
    assert raiz.text(0).startswith("RGD con campos en conflicto (1)")
    assert raiz.child(0).child(0).text(1) == "conflicto"
    win.close()


def test_dialogo_empaquetar(app, tmp_path, monkeypatch):
    import test_pack
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_pack.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: None)

    from dawn_tool.gui.main_window import MainWindow
    from dawn_tool.gui.pack_dialog import PackDialog
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    dlg = PackDialog(win)
    assert dlg.cmb.currentData() == "MiMod" and "2 archivos van al SGA" in dlg.txt.toPlainText()
    dlg.chk_red.setChecked(True)
    assert "1 archivos van al SGA" in dlg.txt.toPlainText()
    dlg.txt_out.setText(str(tmp_path / "out"))
    dlg._empaquetar()
    _esperar(app, lambda: (tmp_path / "out" / "MiMod.module").is_file())
    _fin_tareas(app)
    assert (tmp_path / "out" / "MiMod" / "MiModData.sga").is_file()
    win.close()


def test_probar_paquete_en_el_juego(app, tmp_path, monkeypatch):
    import test_pack
    from dawn_tool.gui import changes
    from dawn_tool.logs import launcher
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_pack.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)
    mensajes = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda _p, _t, texto, *a: mensajes.append(texto))
    instalado = []

    def juego(game_dir, mod, **_k):   # el «juego»: comprueba que el módulo está y deja un log
        instalado.append((g / f"{mod}.module").is_file() and (g / mod / f"{mod}Data.sga").is_file())
        log = tmp_path / "warnings.log"
        log.write_text("10:00:00.00   DARKCRUSADE started at 2026-12-01 10:00\n"
                       f"10:00:01.00   MOD -- Initializing Mod {mod.lower()}, 1.0\n"
                       "Application closed without errors\n", encoding="latin-1")
        return log

    monkeypatch.setattr(launcher, "run_and_collect", juego)
    from dawn_tool.gui.main_window import MainWindow
    from dawn_tool.gui.pack_dialog import PackDialog
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    dlg = PackDialog(win)
    dlg._probar()
    _esperar(app, lambda: bool(mensajes))
    _fin_tareas(app)
    assert instalado == [True]
    assert "El juego cargó DTprueba_MiMod" in mensajes[0] and "se desinstaló" in mensajes[0]
    assert not (g / "DTprueba_MiMod.module").exists() and not (g / "DTprueba_MiMod").exists()
    win.close()


def test_arbol_tecnologico(app, tmp_path, monkeypatch):
    import test_tech
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_tech.MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_arbol
    tab._calcular()
    _esperar(app, lambda: tab.tree is not None)
    _fin_tareas(app)
    assert tab.cmb.currentData() == "orden"
    primero = tab.arbol.topLevelItem(0)
    assert primero.text(0).endswith("(inicio)") and primero.childCount() == 3
    errores = tab.problemas.topLevelItem(0)
    assert errores.text(0) == "No se pueden conseguir (2)"
    tab.problemas.setCurrentItem(errores.child(0))
    assert "Requisitos" in tab.txt.toPlainText() or "no se puede conseguir" in tab.txt.toPlainText()
    tab.txt_filtro.setText("cuartel")
    visibles = [tab.arbol.topLevelItem(i).text(0) for i in range(tab.arbol.topLevelItemCount())
                if not tab.arbol.topLevelItem(i).isHidden()]
    assert visibles == ["orden_cuartel"]
    win.close()


def test_editar_arbol_tecnologico(app, tmp_path, monkeypatch):
    import test_tech
    from dawn_tool.gui import changes
    from dawn_tool.patch import PatchMod
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_tech.MOD})
    PatchMod(g, "MiMod").plan_create().apply()
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)
    respuestas = []

    def elegir(_p, _t, _l, opciones, *_a):
        quiero = respuestas.pop(0)
        return next(o for o in opciones if o.startswith(quiero)), True

    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem", elegir)
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_arbol
    tab._calcular()
    _esperar(app, lambda: tab.tree is not None)
    _fin_tareas(app)

    def seleccionar(texto):
        for i in range(tab.arbol.topLevelItemCount()):
            it = tab.arbol.topLevelItem(i)
            if it.text(0).startswith(texto):
                tab.arbol.setCurrentItem(it)
                return it
        raise AssertionError(texto)

    seleccionar("orden_cuartel")
    assert tab.btn_add.isEnabled() and not tab.btn_quitar.isEnabled()
    respuestas[:] = ["squad", "orden_squad_heroe"]
    tab._agregar_produccion()
    assert "1 cambios sin guardar" in tab.lbl_cambios.text()
    seleccionar("orden_templo")
    respuestas[:] = ["1: investigación", "orden_granadas"]
    tab._cambiar_requisito()
    assert len(tab.sesion.changes) == 2 and tab.btn_guardar.isEnabled()
    tab._guardar()
    _esperar(app, lambda: tab.tree is not None and tab.sesion is not None and not tab.sesion.changes
             and "attrib/ebps/races/orden/structures/orden_templo.rgd" in tab.ok)
    _fin_tareas(app)
    assert tab.cmb.currentData() == "orden"
    errores = tab.problemas.topLevelItem(0)
    assert errores.text(0) == "No se pueden conseguir (0)"     # el templo y el héroe ya se consiguen
    win.close()


def _elegir(lista, texto):
    for i in range(lista.count()):
        if lista.item(i).text().startswith(texto):
            lista.setCurrentRow(i)
            return
    raise AssertionError(texto)


def test_trasplantar_y_clonar(app, tmp_path, monkeypatch):
    import test_transplant as tt
    from dawn_tool.gui import changes
    g = tt._con_parche(tmp_path, "Destino")
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "Destino")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    tab = win.tab_tras
    assert tab.cmb_origen.findData("Origen") >= 0
    tab.cmb_origen.setCurrentIndex(tab.cmb_origen.findData("Origen"))
    tab._cargar_origen()
    _esperar(app, lambda: tab.src is not None)
    _fin_tareas(app)
    assert tab.txt_prefijo.text() == "origen"
    _elegir(tab.lista, "orden/orden_squad_x")
    tab._analizar()
    _esperar(app, lambda: tab.analysis is not None)
    _fin_tareas(app)
    assert "1 chocan" in tab.lbl.text()
    assert tab.arbol.topLevelItem(0).text(0).startswith("Chocan")
    tab.cmb_edificio.setCurrentIndex(tab.cmb_edificio.findData(tt.CUARTEL))
    tab._preparar()
    _esperar(app, lambda: win.index is not None and "attrib/weapon/origen_orden_rifle.rgd" in win.index)
    _fin_tareas(app)
    assert tt.SQUAD in win.index
    # clonar el squad traído
    tab.rb_clon.setChecked(True)
    tab._cargar_origen()
    _elegir(tab.lista, "orden/orden_squad_x")
    assert tab.txt_nuevo.text() == "orden_squad_x_copia"
    tab.txt_visible.setText("Copia de X")
    tab._preparar()
    _esperar(app, lambda: win.index is not None and "attrib/sbps/races/orden/orden_squad_x_copia.rgd" in win.index)
    _fin_tareas(app)
    assert "attrib/ebps/races/orden/troops/orden_x_copia.rgd" in win.index
    win.close()


def test_archivos_danados(app, tmp_path, monkeypatch):
    import test_damaged as td
    from dawn_tool.gui import changes
    g = td._juego(tmp_path)
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(changes, "confirmar_plan", lambda *_a, **_k: True)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        lambda *_a, **_k: QtWidgets.QMessageBox.StandardButton.Yes)
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    win._danados()
    dlg = win._dlg_dan
    dlg._revisar()
    _esperar(app, lambda: dlg.items)
    _fin_tareas(app)
    assert dlg.tree.topLevelItemCount() == 4 and "3 se pueden eliminar" in dlg.lbl.text()
    dlg._marcar(True)
    assert len(dlg.marcados()) == 3
    dlg._eliminar()
    _esperar(app, lambda: win.index is not None and "art/ebps/roto.rtx" not in win.index)
    _fin_tareas(app)
    assert dlg.btn_deshacer.isEnabled()
    dlg._deshacer()
    _esperar(app, lambda: win.index is not None and "art/ebps/roto.rtx" in win.index)
    _fin_tareas(app)
    win.close()


def test_herencia_lua(app, tmp_path, monkeypatch):
    import test_lua_inherit as tl
    keys = [("UIName", "MiMod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
            ("RequiredMod.1", "DXP2")]
    files = {"Data/attrib/ebps/x/hijo.lua": tl.HIJO.encode(), "Data/attrib/ebps/x/padre.lua": tl.PADRE.encode()}
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": (keys, files)})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    vistos = []
    monkeypatch.setattr(QtWidgets.QDialog, "exec", lambda self: vistos.append(self.findChild(QtWidgets.QTableWidget)))
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    win._mostrar("attrib/ebps/x/hijo.lua")
    assert win.btn_origen.isEnabled()
    win._origenes()
    [t] = vistos
    filas = {t.item(r, 0).text(): (t.item(r, 1).text(), t.item(r, 2).text()) for r in range(t.rowCount())}
    assert filas["projectile_ext/speed"] == ("50", "hijo.lua")
    assert filas["projectile_ext/explode_on_miss"][1] == "padre.lua"
    win.close()


def test_historial_y_deshacer_en_cadena(app, tmp_path, monkeypatch):
    """Etapa 10, parte 3: el historial lista los cambios del mod y deshacer uno viejo deshace los
    posteriores que tocaron sus mismos archivos, del más nuevo al más viejo."""
    import test_attrib
    from dawn_tool.gui import changes
    from dawn_tool.patch import PatchMod
    from dawn_tool.safety.transaction import ChangePlan, list_transactions, load_transaction

    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": test_attrib.MOD})
    patch = PatchMod(g, "MiMod")
    crear = patch.plan_create().apply()
    data = patch.data

    def cambio(desc, rel, contenido):
        plan = ChangePlan(patch.folder, desc)
        plan.write(f"Data/{rel}", contenido)
        return plan.apply()

    a = cambio("A", "x.txt", b"1")
    b = cambio("B", "otro.txt", b"1")
    c = cambio("C", "x.txt", b"2")
    otro_mod = synth.make_game(tmp_path / "otro")
    plan = ChangePlan(otro_mod, "de otro juego")
    plan.write("suelto.txt", b"z")
    ajeno = plan.apply()

    todas = list_transactions()
    assert [t.id for t in changes.cadena(a, todas)] == [c.id, a.id]
    assert [t.id for t in changes.cadena(b, todas)] == [b.id]

    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    from dawn_tool.gui.main_window import MainWindow
    win = MainWindow()
    win._abrir()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    pag = win.pag_hist
    pag.cargar()
    ids = [t.id for t in pag.txs]
    assert ids == [c.id, b.id, a.id, crear.id] and ajeno.id not in ids
    pag.chk_todos.setChecked(True)
    assert ajeno.id in [t.id for t in pag.txs]
    pag.chk_todos.setChecked(False)
    pag.tbl.setCurrentCell(ids.index(a.id), 0)
    assert "deshace" in pag.txt.toPlainText() and "C" in pag.txt.toPlainText()
    pag._deshacer()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    assert not (data / "x.txt").exists() and (data / "otro.txt").read_bytes() == b"1"
    assert load_transaction(c.id).status == load_transaction(a.id).status == "deshecha"
    assert load_transaction(b.id).status == "aplicada"
    assert [t.id for t in pag.txs] == [b.id, crear.id], [(t.description, t.status) for t in pag.txs]

    # el botón de la barra deshace el último del mod (B), no el del otro juego
    win.deshacer_ultimo()
    _esperar(app, lambda: win.index is not None)
    _fin_tareas(app)
    assert load_transaction(b.id).status == "deshecha" and load_transaction(ajeno.id).status == "aplicada"
    win.close()


def test_dialogo_vista_previa(app, tmp_path):
    from dawn_tool.gui import changes
    from dawn_tool.safety.transaction import ChangePlan

    (tmp_path / "a.txt").write_text("uno\n", encoding="utf-8")
    plan = ChangePlan(tmp_path, "prueba")
    plan.write("a.txt", "dos\n".encode())
    plan.write("b.rgd", b"\x00\x01")
    dlg = changes.PreviewDialog(None, "T", "texto", [c for c in plan.preview()], avisos=["ojo"],
                                boton="Guardar en el parche")
    assert dlg.lista.topLevelItemCount() == 2
    assert dlg.lista.topLevelItem(0).text(0) == "Cambia" and "+dos" in dlg.diff.toPlainText()
    dlg.lista.setCurrentItem(dlg.lista.topLevelItem(1))
    assert dlg.lista.topLevelItem(1).text(0) == "Nuevo" and "binario" in dlg.diff.toPlainText()
    dlg.close()
