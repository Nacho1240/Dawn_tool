"""Asistente de traducción (herramienta 12)."""

import pytest

import synth
from dawn_tool.errors import DawnToolError
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.resolver import resolve
from dawn_tool.patch import PatchMod
from dawn_tool.texts import translate as tr_
from dawn_tool.texts.catalog import TextCatalog

MOD = (
    [("UIName", "Mi Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
     ("RequiredMod.1", "DXP2")],
    {
        "Data/x.txt": b"",
        # el mod solo trae inglés (el caso de 3rd Generation)
        "Locale/English/MiMod.ucs": synth.make_ucs([(5000, "Marine"), (5001, "Heavy bolter"), (5002, "Marine"),
                                                    (5003, "  spaced  "), (5004, "")]),
    },
)


@pytest.fixture
def game(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    return g


def _load(g, mem=None):
    patch = PatchMod(g, "MiMod")
    return tr_.load(resolve(g, "DawnTool_MiMod"), patch, "english", memory=mem), patch


def test_idiomas_y_estado_inicial(game):
    r = resolve(game, "DawnTool_MiMod")
    assert tr_.source_languages(r) == ["english"]
    tr, _p = _load(game)
    assert tr.target_lang == "spanish" and tr.target_folder == "Spanish"
    [p] = tr.pairs
    assert p.target is None and p.count(tr_.SIN_TRADUCIR) == 4      # el texto vacío no cuenta
    assert p.count(tr_.TRADUCIDO) == 1
    with pytest.raises(DawnToolError):
        tr_.load(r, PatchMod(game, "MiMod"), "spanish")


def test_traducir_guardar_y_actualizacion_del_mod(game, tmp_path):
    resp = tmp_path / "resp"
    tr, patch = _load(game)
    s = tr_.plan_save(tr, patch, {("MiMod.ucs", 5000): "Marine espacial", ("MiMod.ucs", 5001): "Bólter pesado"})
    assert s.files == ["Locale/Spanish/MiMod.ucs"] and s.changed == 2
    s.plan.apply(backup_root=resp)
    copia = game / "DawnTool_MiMod" / "Locale" / "Spanish" / "MiMod.ucs"
    d = UcsFile.read(copia).to_dict()
    assert d == {5000: "Marine espacial", 5001: "Bólter pesado", 5002: "Marine", 5003: "  spaced  ", 5004: ""}
    # el juego carga la copia del parche en español
    cat = TextCatalog.load(resolve(game, "DawnTool_MiMod"))
    assert cat.text(5001)[0] == "Bólter pesado"

    tr, _p = _load(game)
    [p] = tr.pairs
    estados = {r.id: r.state for r in p.rows}
    assert estados[5000] == estados[5001] == tr_.TRADUCIDO
    fila = next(r for r in p.rows if r.id == 5002)
    assert fila.state == tr_.SIN_TRADUCIR and fila.suggestion == "Marine espacial"   # mismo texto original

    # el mod se actualiza: cambia el original de 5001, 5000 pasa a 6000 y aparece 5005
    UcsFile.new([(6000, "Marine"), (5001, "Heavy bolter (upgraded)"), (5002, "Marine"), (5005, "New")]).write(
        game / "MiMod" / "Locale" / "English" / "MiMod.ucs")
    tr, _p = _load(game)
    [p] = tr.pairs
    filas = {r.id: r for r in p.rows}
    assert filas[5001].state == tr_.CAMBIO and filas[5001].remembered == "Heavy bolter"
    assert filas[5001].target == "Bólter pesado"
    assert filas[6000].state == tr_.SIN_TRADUCIR and filas[6000].suggestion == "Marine espacial"
    assert filas[5005].state == tr_.SIN_TRADUCIR and filas[5005].suggestion is None
    assert p.extra == {5000: "Marine espacial", 5003: "  spaced  ", 5004: ""}   # ya no están en el original

    # revisar 5001 y aceptar la sugerencia de 6000
    s = tr_.plan_save(tr, patch, {("MiMod.ucs", 5001): "Bólter pesado (mejorado)",
                                  ("MiMod.ucs", 6000): filas[6000].suggestion})
    s.plan.apply(backup_root=resp)
    mem = tr_.Memory.load(game / "DawnTool_MiMod" / tr_.MEMORY_FILE)
    assert mem.files["mimod.ucs"][5001] == ("Heavy bolter (upgraded)", "Bólter pesado (mejorado)")
    tr, _p = _load(game)
    assert {r.id: r.state for r in tr.pairs[0].rows}[5001] == tr_.TRADUCIDO


def test_guardar_en_el_parche_una_traduccion_del_mod(tmp_path):
    # el usuario tradujo a mano dentro de la carpeta del mod; se guarda en el parche para que sobreviva
    mod = (MOD[0], dict(MOD[1], **{"Locale/Spanish/MiMod.ucs": synth.make_ucs([(5000, "Marine espacial"),
                                                                                 (5001, "Heavy bolter")])}))
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": mod})
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    tr, patch = _load(g)
    [p] = tr.pairs
    assert p.target_path.parent.parent.parent.name == "MiMod"
    assert p.count(tr_.TRADUCIDO) == 2 and {r.id for r in p.rows if r.state == tr_.SIN_TRADUCIR} == {5001, 5002,
                                                                                                    5003}
    s = tr_.plan_save(tr, patch, {}, files=["MiMod.ucs"])
    assert s.changed == 0
    s.plan.apply(backup_root=tmp_path / "resp")
    assert UcsFile.read(g / "DawnTool_MiMod" / "Locale" / "Spanish" / "MiMod.ucs").get(5000) == "Marine espacial"
    assert tr_.Memory.load(g / "DawnTool_MiMod" / tr_.MEMORY_FILE).files["mimod.ucs"] == {
        5000: ("Marine", "Marine espacial")}
