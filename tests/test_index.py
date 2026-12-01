import struct
import time

import pytest

import synth
from dawn_tool.errors import ConfigError
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve, substitute

MI_MOD = (
    [("UIName", "Mi Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
     ("ArchiveFile.1", ""), ("RequiredMod.1", "MiAssets"), ("RequiredMod.2", "DXP2"), ("RequiredMod.3", "W40K")],
    {"Data/attrib/weapon/Bolter.rgd": b"mod-bolter", "Data/ai/default.ai": b"ai"},
)
MI_ASSETS = (
    [("UIName", "Assets"), ("Playable", "0"), ("ModFolder", "MiAssets"), ("DataFolder.1", "Data"),
     ("ArchiveFile.1", "MiAssets"), ("RequiredMod.1", "DXP2"), ("RequiredMod.2", "W40K")],
    {"Data/attrib/weapon/bolter.rgd": b"assets-bolter",
     "MiAssets.sga": synth.make_sga({"attrib/weapon/solo_sga_assets.rgd": b"sga-assets",
                                     "attrib/weapon/bolter.rgd": b"sga-assets-bolter"}),
     "Locale/English/MiAssets.ucs": synth.make_ucs([(500, "texto")])},
)


@pytest.fixture
def juego(tmp_path):
    return synth.make_game(tmp_path / "Dawn of War Dark Crusade",
                           extra_modules={"MiMod": MI_MOD, "MiAssets": MI_ASSETS})


# ------------------------------------------------------------------ resolver

def test_cadena_de_modulos_recursiva_sin_repetir(juego):
    r = resolve(juego, "MiMod.module")
    assert [m.name for m in r.modules] == ["MiMod", "MiAssets", "DXP2", "W40k"]


def test_variables(juego):
    r = resolve(juego, "MiMod")
    assert r.language == "spanish"
    assert r.variables["LOCALE"] == "Locale\\spanish"
    assert (r.variables["MODEL-LEVEL"], r.variables["SOUND-LEVEL"], r.variables["TEXTURE-LEVEL"]) == \
        ("High", "Full", "Full")
    assert "Local.ini" in r.variable_notes["MODEL-LEVEL"]
    assert substitute("%LOCALE%\\Data_%NOPE%", r.variables) == ("Locale\\spanish\\Data_%NOPE%", ["NOPE"])


def test_variables_supuestas_se_marcan(tmp_path):
    g = synth.make_game(tmp_path / "g", detail=0)
    r = resolve(g, "DXP2")
    assert r.variables["MODEL-LEVEL"] == "Low"
    assert "[verificar" in r.variable_notes["MODEL-LEVEL"]


def test_idioma_por_mod(juego):
    (juego / "Regions.ini").write_text("[global]\nlang = spanish\n[mods]\nmimod = english\n", encoding="utf-8")
    assert resolve(juego, "MiMod").language == "english"
    assert resolve(juego, "DXP2").language == "spanish"


def test_origenes_en_orden_y_rutas(juego):
    r = resolve(juego, "MiMod")
    claves = [(s.module, s.key) for s in r.sources]
    assert claves[:3] == [("MiMod", "DataFolder.1"), ("MiAssets", "DataFolder.1"), ("MiAssets", "ArchiveFile.1")]
    dxp2_loc = next(s for s in r.sources if s.module == "DXP2" and s.key == "DataFolder.1")
    assert dxp2_loc.path == juego / "DXP2" / "Locale" / "spanish" / "Data" and not dxp2_loc.exists
    goty = next(s for s in r.sources if s.template == "W40kDataGOTY")
    assert goty.kind == "sga" and goty.path.name == "W40kDataGOTY.sga" and not goty.exists
    whm = next(s for s in r.sources if "MODEL-LEVEL" in s.template)
    assert whm.path.name == "W40kData-Whm-High.sga" and whm.exists


def test_avisos(juego):
    r = resolve(juego, "MiMod")
    textos = [i.message for i in r.issues]
    assert any("ArchiveFile.1 está vacío" in t for t in textos)
    idioma = [i for i in r.issues if "Locale\\English" in i.message]
    assert idioma and idioma[0].severity == "error" and idioma[0].module == "MiAssets"
    assert "Regions.ini" in idioma[0].message
    assert not any(i.module in ("DXP2", "W40k") and "Locale" in i.message for i in r.issues)


def test_requerido_que_no_existe_y_ciclo(juego):
    (juego / "Roto.module").write_bytes(synth.make_module(
        [("ModFolder", "Roto"), ("RequiredMod.1", "NoExiste"), ("RequiredMod.2", "Ciclo")]))
    (juego / "Ciclo.module").write_bytes(synth.make_module([("ModFolder", "Ciclo"), ("RequiredMod.1", "Roto")]))
    r = resolve(juego, "Roto")
    textos = " ".join(i.message for i in r.issues if i.severity == "error")
    assert "NoExiste" in textos and "circular" in textos
    assert "No existe la carpeta" in textos


def test_mod_que_no_existe(juego):
    with pytest.raises(ConfigError, match="NoHay"):
        resolve(juego, "NoHay")


# ------------------------------------------------------------------ indexador

def test_indice_prioridad_y_versiones(juego):
    idx = Index.build(resolve(juego, "MiMod"))
    v = idx.versions("ATTRIB\\Weapon\\BOLTER.rgd")
    assert [e.read() for e in v] == [b"mod-bolter", b"assets-bolter", b"sga-assets-bolter",
                                     b"dxp2-bolter", b"w40k-bolter"]
    assert idx.winner("attrib/weapon/bolter.rgd").original == "attrib/weapon/Bolter.rgd"
    assert [idx.rank_of(e) for e in v] == sorted(idx.rank_of(e) for e in v)
    assert idx.read("attrib/weapon/solo_w40k.rgd") == b"w40k"
    assert idx.read("data:attrib/weapon/solo_sga_assets.rgd") == b"sga-assets"
    assert "attrib/weapon/suelto_dxp2.rgd" in idx
    assert idx.read("art/ebps/x_high.whm") == b"high"
    with pytest.raises(KeyError):
        idx.read("attrib/no/existe.rgd")
    idx.close()


def test_indice_consultas(juego):
    idx = Index.build(resolve(juego, "MiMod"))
    assert idx.glob("attrib/weapon/solo_*.rgd") == [
        "attrib/weapon/solo_dxp2.rgd", "attrib/weapon/solo_sga_assets.rgd", "attrib/weapon/solo_w40k.rgd"]
    assert idx.under("ATTRIB/weapon", ".rgd") == idx.glob("attrib/weapon/*.rgd")
    pisadas = dict(idx.shadowed())
    assert list(pisadas) == ["attrib/weapon/bolter.rgd"]
    assert idx.similar("art/ebps/races/chaos/troops/chaos_marines.whm") == [
        "art/ebps/races/chaos/troops/chaos_marine.whm"]
    assert idx.similar("otra/carpeta/x_high.whm") == ["art/ebps/x_high.whm"]
    st = idx.stats()
    assert st["pisadas"] == 1 and st["rutas"] == len(idx)
    cuentas = {si.source.label: si.count for si in idx.sources if si.count}
    assert cuentas["MiAssets › MiAssets.sga"] == 2
    progreso = []
    Index.build(resolve(juego, "MiMod"), progress=lambda e, h, t: progreso.append((h, t)))
    assert progreso[-1][0] == progreso[-1][1]


def test_sga_danado_no_impide_indexar(juego):
    sga = juego / "MiAssets" / "MiAssets.sga"
    b = bytearray(sga.read_bytes())
    struct.pack_into("<2H", b, 8, 5, 0)  # versión 5.0: no se puede leer
    sga.write_bytes(bytes(b))
    idx = Index.build(resolve(juego, "MiMod"))
    roto = next(si for si in idx.sources if si.source.location == sga)
    assert roto.error and "5.0" in roto.error and roto.count == 0
    assert idx.read("attrib/weapon/solo_w40k.rgd") == b"w40k"


# ---------------------------------------------------------- archivos reales

@pytest.mark.real
def test_real_dow3g(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    r = resolve(game_dir, "DOW3G_Data_DC")
    assert [m.name for m in r.modules] == ["DOW3G_Data_DC", "DOW3G_Assets", "DXP2", "W40k"]
    t = time.perf_counter()
    idx = Index.build(r)
    assert time.perf_counter() - t < 30
    assert len(idx) > 80_000
    assert idx.winner("attrib/weapon/chaos_bolter.rgd").source.module == "DOW3G_Assets"
    labels = {si.source.label for si in idx.sources if si.count}
    assert "DXP2 › DXP2Data-Sound-Speech.sga" in labels  # %LOCALE% = Locale\spanish
    idx.close()


def test_carpeta_engine_al_final(tmp_path):
    from dawn_tool.index.indexer import Index
    g = synth.make_game(tmp_path / "juego")
    (g / "Engine").mkdir()
    (g / "Engine" / "Engine.sga").write_bytes(synth.make_sga({"art/ui/cursor.tga": b"motor",
                                                              "attrib/weapon/bolter.rgd": b"motor"}))
    r = resolve(g, "DXP2")
    assert [(s.module, s.key) for s in r.sources][-1] == ("Engine", "motor (Engine)")
    idx = Index.build(r)
    assert idx.read("art/ui/cursor.tga") == b"motor"
    assert idx.winner("attrib/weapon/bolter.rgd").source.module == "DXP2"   # el motor nunca pisa
    idx.close()
