import pytest

import synth
from dawn_tool import cli, config
from dawn_tool.formats.rgd import RgdFile, RgdTable, WStr
from dawn_tool.index.dictionary import build_dictionary, user_dic_dir
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.search import Query, search


def _unidad(arma: str, nombre: str) -> bytes:
    f = RgdFile()
    combat = RgdTable()
    hp = RgdTable()
    wt = RgdTable()
    w1 = RgdTable()
    w1["weapon"] = f"weapon\\{arma}.lua"
    w1["name_for_this_weapon_choice"] = nombre
    wt["weapon_01"] = w1
    hp["weapon_table"] = wt
    hps = RgdTable()
    hps["hardpoint_01"] = hp
    combat["hardpoints"] = hps
    f.root["combat_ext"] = combat
    ui = RgdTable()
    ui["screen_name_id"] = WStr("$12345")
    f.root["ui_ext"] = ui
    return f.to_bytes()


def _arma(dano: float) -> bytes:
    f = RgdFile()
    f.root["reload_time"] = 1.5
    ae = RgdTable()
    wd = RgdTable()
    wd["min_damage"] = dano
    ae["weapon_damage"] = wd
    f.root["area_effect"] = ae
    return f.to_bytes()


LUA_UNIDAD = b'GameData["combat_ext"]["hardpoints"]["hardpoint_01"]["weapon_table"]["weapon_01"]["weapon"] = 1\n' \
             b'GameData["ui_ext"]["screen_name_id"] = 1\nname_for_this_weapon_choice = 1\nreload_time = 1\n' \
             b'area_effect = 1\nweapon_damage = 1\n'

MOD = (
    [("UIName", "Mod"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"), ("ArchiveFile.1", "MiMod"),
     ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/ebps/races/chaos/marine.rgd": _unidad("chaos_bolter", "Chaos_Bolter"),
        "Data/attrib/ebps/races/chaos/lord.rgd": _unidad("chaos_plasma", "Plasma"),
        "Data/attrib/weapon/chaos_bolter.rgd": _arma(12.5),
        "Data/attrib/ebps/campos.lua": LUA_UNIDAD,
        "Data/ai/tacticas.ai": b'-- usa\nx = GetAbilityID( "chaos_forced_labor" )\n',
        "MiMod.sga": synth.make_sga({"attrib/ebps/races/chaos/dentro_sga.rgd": _unidad("chaos_bolter", "B")}),
    },
)


@pytest.fixture
def idx(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    i = Index.build(resolve(g, "MiMod"))
    yield i
    i.close()


def test_que_unidades_usan_un_arma(idx):
    d = build_dictionary(idx, use_cache=False)
    r = search(idx, Query("weapon/chaos_bolter", paths=False, texts=False), d)
    rutas = sorted({h.path for h in r.hits})
    assert rutas == ["attrib/ebps/races/chaos/dentro_sga.rgd", "attrib/ebps/races/chaos/marine.rgd"]
    h = next(h for h in r.hits if h.path.endswith("marine.rgd"))
    assert h.kind == "valor" and h.value == "weapon\\chaos_bolter.lua"
    assert h.field == "combat_ext/hardpoints/hardpoint_01/weapon_table/weapon_01/weapon"
    assert r.errors == []


def test_rutas_campos_y_textos(idx):
    d = build_dictionary(idx, use_cache=False)
    r = search(idx, Query("chaos_bolter"), d)
    tipos = {(h.path, h.kind) for h in r.hits}
    assert ("attrib/weapon/chaos_bolter.rgd", "ruta") in tipos
    r = search(idx, Query("weapon_damage", texts=False), d)
    campo = [h for h in r.hits if h.kind == "campo"]
    assert campo and campo[0].field == "area_effect/weapon_damage/min_damage" and campo[0].value == 12.5
    r = search(idx, Query("chaos_forced_labor"), d)
    texto = [h for h in r.hits if h.kind == "texto"]
    assert texto and texto[0].path == "ai/tacticas.ai" and texto[0].field == "línea 2"


def test_texto_utf16_y_mayusculas(idx):
    r = search(idx, Query("$12345", paths=False, texts=False), build_dictionary(idx, use_cache=False))
    assert {h.path for h in r.hits} >= {"attrib/ebps/races/chaos/marine.rgd"}
    r2 = search(idx, Query("CHAOS_BOLTER.LUA", paths=False, texts=False))
    assert {h.path for h in r2.hits} == {"attrib/ebps/races/chaos/dentro_sga.rgd",
                                         "attrib/ebps/races/chaos/marine.rgd"}


@pytest.mark.parametrize("workers", [1, 2])
def test_numeros(idx, workers):
    r = search(idx, Query("12.5", number=True), workers=workers)
    assert [h.path for h in r.hits] == ["attrib/weapon/chaos_bolter.rgd"]
    r = search(idx, Query("12,5", number=True, folder="attrib/ebps"), workers=workers)
    assert r.hits == []
    with pytest.raises(ValueError):
        search(idx, Query("doce", number=True))


def test_hash_sin_nombre_y_carpeta(idx):
    from dawn_tool.formats.rgd_hash import name_hash
    h = f"0x{name_hash('min_damage'):08x}"
    r = search(idx, Query(h, texts=False), None)  # sin diccionario: los campos salen en hexadecimal
    assert r.hits and r.hits[0].field.endswith(h)
    r = search(idx, Query("chaos", folder="ATTRIB\\weapon", texts=False))
    assert {x.path for x in r.hits} == {"attrib/weapon/chaos_bolter.rgd"}


def test_patron_y_limite(idx):
    r = search(idx, Query("attrib/ebps/races/chaos/*.rgd"))
    assert {h.path for h in r.hits} == {"attrib/ebps/races/chaos/dentro_sga.rgd",
                                        "attrib/ebps/races/chaos/lord.rgd", "attrib/ebps/races/chaos/marine.rgd"}
    assert all(h.kind == "ruta" for h in r.hits)
    r = search(idx, Query("chaos", limit=2))
    assert len(r.hits) == 2 and r.truncated
    assert search(idx, Query("   ")).hits == []


def test_rgd_danado_no_corta(idx, tmp_path):
    p = idx.resolved.game_dir / "MiMod" / "Data" / "attrib" / "ebps" / "roto.rgd"
    # Tiene que contener el texto: el filtro previo salta sin leer los archivos que no lo tienen.
    p.write_bytes(b"Relic Chunky\r\n\x1a\x00" + b"\x01\x00\x00\x00" * 2 + b"basura chaos_bolter")
    i2 = Index.build(resolve(idx.resolved.game_dir, "MiMod"))
    r = search(i2, Query("chaos_bolter", paths=False))
    assert any(e[0] == "attrib/ebps/roto.rgd" for e in r.errors)
    assert {h.path for h in r.hits} >= {"attrib/ebps/races/chaos/marine.rgd"}
    i2.close()


def test_diccionario_cache_y_del_usuario(idx):
    d1 = build_dictionary(idx)
    cache = list(config.cache_dir().glob("rgd_nombres_mimod_*.rgd_dic"))
    assert len(cache) == 1 and d1.name_of(0x09CEA8A9) == "reload_time"
    ud = user_dic_dir()
    ud.mkdir(parents=True)
    (ud / "mio.rgd_dic").write_text("#RGD_DIC\n0xDEADBEEF=campo_secreto\n", encoding="utf-8")
    d2 = build_dictionary(idx)
    assert d2.name_of(0xDEADBEEF) == "campo_secreto"
    assert len(list(config.cache_dir().glob("rgd_nombres_mimod_*.rgd_dic"))) == 1  # reemplaza la vieja


def test_cli(idx, monkeypatch, capsys):
    monkeypatch.setenv(config.ENV_GAME_DIR, str(idx.resolved.game_dir))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    assert cli.main(["indexar"]) == 0
    out = capsys.readouterr().out
    assert "MiMod → DXP2 → W40k" in out and "orden de prioridad" in out
    assert cli.main(["buscar", "weapon\\chaos_bolter", "--sin-textos"]) == 0
    out = capsys.readouterr().out
    assert "attrib/ebps/races/chaos/marine.rgd" in out and "resultados" in out
    assert cli.main(["versiones", "attrib/weapon/bolter.rgd"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("gana") and "DXP2" in out
    assert cli.main(["versiones", "attrib/weapon/chaos_boltr.rgd"]) == 1
    assert "chaos_bolter.rgd" in capsys.readouterr().out


@pytest.mark.real
def test_real_busqueda(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    i = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    d = build_dictionary(i)
    r = search(i, Query("weapon\\chaos_bolter_tactical", folder="attrib/ebps", texts=False), d)
    assert len({h.path for h in r.hits}) >= 3
    assert all("weapon_table" in h.field for h in r.hits if h.kind == "valor")
    assert r.seconds < 15
    i.close()
