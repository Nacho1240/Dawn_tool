"""Gestor de textos .ucs (herramienta 7)."""

import pytest

import synth
from dawn_tool.errors import DawnToolError
from dawn_tool.formats.rgd import RgdFile, RgdTable, WStr
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.logs.refs import find_ucs_refs
from dawn_tool.patch import PatchMod, RecipeBook, plan_reapply
from dawn_tool.texts.catalog import TextCatalog, plan_texts


def _rgd(*ids):
    r = RgdFile()
    t = RgdTable()
    for n, i in enumerate(ids):
        t[f"screen_name_{n}"] = WStr(f"${i}")
    r.root["ui_ext"] = t
    return r.to_bytes()


MOD = (
    [("UIName", "Mi Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
     ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/ebps/marine.rgd": _rgd(5000, 5001, 5005, 9999),
        # 5000-5010 con un hueco; Extra (5003) cae en el rango de MiMod y no se carga
        "Locale/Spanish/MiMod.ucs": synth.make_ucs([(5000, "uno"), (5002, "tres"), (5010, "once")]),
        "Locale/Spanish/Extra.ucs": synth.make_ucs([(5003, "cuatro")]),
        "Locale/Spanish/Otro.ucs": synth.make_ucs([(6000, "seis mil"), (6000, "repetido")]),
    },
)


@pytest.fixture
def game(tmp_path):
    return synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})


def _doc(cat, name):
    return next(d for d in cat.docs if d.name == name)


def test_orden_de_carga_rangos_y_textos_perdidos(game):
    cat = TextCatalog.load(resolve(game, "MiMod"))
    assert [d.name for d in cat.docs][:3] == ["Extra.ucs", "MiMod.ucs", "Otro.ucs"]
    assert {"DXP2.ucs", "W40k.ucs"} <= {d.name for d in cat.docs}
    # alfabético: Extra se carga primero y bloquea a MiMod (5000-5010 cruza 5003)
    mimod, extra = _doc(cat, "MiMod.ucs"), _doc(cat, "Extra.ucs")
    assert extra.loaded and mimod.blocked_by is extra
    assert cat.lost(mimod) == [5000, 5002, 5010]
    assert cat.text(5003) == ("cuatro", extra)
    assert cat.text(1)[0] == "Marine"
    assert list(cat.duplicates()[_doc(cat, "Otro.ucs")]) == [6000]


@pytest.fixture
def game2(tmp_path):
    mod = (MOD[0], {k: v for k, v in MOD[1].items() if "Extra" not in k})
    return synth.make_game(tmp_path / "juego", extra_modules={"MiMod": mod})


def test_ids_libres_y_crecer_sin_cruzar(game2):
    cat = TextCatalog.load(resolve(game2, "MiMod"))
    m = _doc(cat, "MiMod.ucs")
    assert cat.free_ids(m, 3) == [5001, 5003, 5004]
    assert cat.free_ids(m, 2, start=5011) == [5011, 5012]
    # 5000..5999 libres por encima; el 6000 ya es de Otro.ucs
    assert len(cat.free_ids(m, 5000, start=5011)) == 6000 - 5011
    assert cat.can_hold(m, {5500}) is None
    assert cat.can_hold(m, {6500}).name == "Otro.ucs"


def test_textos_que_faltan_y_sin_usar(game2):
    idx = Index.build(resolve(game2, "MiMod"))
    refs = find_ucs_refs(idx, None)
    assert set(refs) == {5000, 5001, 5005, 9999}
    cat = TextCatalog.load(idx.resolved)
    falt = {m.id: m for m in cat.missing(refs)}
    assert set(falt) == {5001, 5005, 9999}
    assert falt[5001].owner.name == "MiMod.ucs" and falt[9999].owner is None
    sin_uso = {d.name: ids for d, ids in cat.unused(refs).items()}
    assert sin_uso["MiMod.ucs"] == [5002, 5010]
    idx.close()


def test_editar_en_el_parche_y_volver_a_aplicar(game2, tmp_path):
    resp = tmp_path / "resp"
    PatchMod(game2, "MiMod").plan_create().apply(backup_root=resp)
    r = resolve(game2, "DawnTool_MiMod")
    patch = PatchMod(game2, "MiMod")
    cat = TextCatalog.load(r)
    m = _doc(cat, "MiMod.ucs")
    with pytest.raises(DawnToolError, match="Otro.ucs"):
        plan_texts(cat, patch, m, {6500: "no cabe"})
    te = plan_texts(cat, patch, m, {5000: "Uno", 5001: "dos"})
    assert te.target == "Locale/Spanish/MiMod.ucs" and len(te.operations) == 2 and te.warnings
    tx = te.plan.apply(backup_root=resp)
    original = game2 / "MiMod" / "Locale" / "Spanish" / "MiMod.ucs"
    assert UcsFile.read(original).get(5000) == "uno"          # el original no se toca
    copia = game2 / "DawnTool_MiMod" / "Locale" / "Spanish" / "MiMod.ucs"
    assert UcsFile.read(copia).to_dict() == {5000: "Uno", 5001: "dos", 5002: "tres", 5010: "once"}
    # el juego carga la copia del parche y no el original
    cat2 = TextCatalog.load(resolve(game2, "DawnTool_MiMod"))
    assert cat2.text(5000)[1].module == "DawnTool_MiMod"
    assert next(d for d in cat2.docs if d.path == original).blocked_by.module == "DawnTool_MiMod"
    book = RecipeBook.load(patch.recipes_path)
    assert [o.op for o in book.recetas[-1].operaciones] == ["texto", "texto"]

    # el mod se actualiza: cambia el texto 5000 del original y aparece uno nuevo
    UcsFile.new([(5000, "uno (v2)"), (5002, "tres"), (5010, "once"), (5011, "doce")]).write(original)
    idx = Index.build(resolve(game2, "DawnTool_MiMod"))
    rp = plan_reapply(idx, patch, book)
    filas = {o.campo: (ok, nota) for (ok, nota, o) in ((x.applied, x.note, x.operation) for x in rp.rows)}
    assert filas["5001"][0] and not filas["5000"][0] and "cambió" in filas["5000"][1]
    rp.plan.apply(backup_root=resp)
    assert UcsFile.read(copia).to_dict() == {5000: "uno (v2)", 5001: "dos", 5002: "tres", 5010: "once",
                                             5011: "doce"}
    idx.close()
    # deshacer la primera edición quita la copia del parche… salvo que se haya rehecho después
    assert tx.status == "aplicada"
