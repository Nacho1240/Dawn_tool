"""Diccionario que aprende (M2)."""

import pytest

import synth
from dawn_tool import cli
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.formats.rgd_dict import RgdDictionary
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.coverage import analyze, guess_combinations, save_names, try_name
from dawn_tool.index.dictionary import build_dictionary, user_dic_dir
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def rgd() -> bytes:
    f = RgdFile()
    # campo que se llama como el archivo que nombra
    f.root["squad_cap_ext"] = _t(**{"$REF": "sbpextensions\\squad_cap_ext.lua", "squad_cap_usage": 2.0})
    # numerados: modifier_01 tiene nombre en el .lua, modifier_33 no
    f.root["modifiers"] = _t(modifier_01=1.0, modifier_33=2.0)
    f.root["faith"] = 5.0                    # recurso de la lista corta
    f.root["damage_bonus"] = 1.0             # con nombre: aporta «damage»
    f.root["speed_multiplier"] = 1.0         # con nombre: aporta «multiplier»
    f.root["damage_multiplier"] = 1.5        # combinación de dos palabras de campos que aparecen
    f.root["zzz_secreto"] = 1.0              # no se puede adivinar
    return f.to_bytes()


LUA = (b'GameData["modifiers"]["modifier_01"] = 1\nGameData["squad_cap_usage"] = 1\n'
       b'GameData["damage_bonus"] = 1\nGameData["speed_multiplier"] = 1\n')

MOD = (
    [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
    {"Data/attrib/x.rgd": rgd(), "Data/attrib/nombres.lua": LUA},
)


@pytest.fixture
def idx(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    i = Index.build(resolve(g, "MiMod"))
    yield i
    i.close()


def test_aprende_y_cuenta(idx):
    dic = build_dictionary(idx, use_cache=False)
    assert name_hash("modifier_33") not in dic
    cov = analyze(idx, dic)
    assert set(cov.learned.values()) == {"squad_cap_ext", "modifier_33", "faith", "damage_multiplier"}
    assert [u.hash for u in cov.unknown] == [name_hash("zzz_secreto")]
    assert cov.unknown[0].context == "0x%08x" % name_hash("zzz_secreto") and cov.unknown[0].file == "attrib/x.rgd"
    assert cov.named == cov.hashes - 1 and cov.unnamed_occurrences == 1


def test_sin_combinaciones(idx):
    cov = analyze(idx, build_dictionary(idx, use_cache=False), combinations=False)
    assert "damage_multiplier" not in cov.learned.values()
    assert guess_combinations({name_hash("damage_multiplier")}, ["damage", "multiplier"]) == {
        name_hash("damage_multiplier"): "damage_multiplier"}


def test_guardar_y_probar(idx):
    dic = build_dictionary(idx, use_cache=False)
    cov = analyze(idx, dic)
    p = save_names(cov.learned)
    assert p.parent == user_dic_dir()
    dic2 = build_dictionary(idx, use_cache=False)  # build_dictionary ya lee los aprendidos
    assert dic2.name_of(name_hash("modifier_33")) == "modifier_33"
    h, sirve = try_name("zzz_secreto", cov.unknown_hashes)
    assert sirve and h == name_hash("zzz_secreto")
    assert try_name("otra_cosa", cov.unknown_hashes)[1] is False
    with pytest.raises(ValueError):
        try_name("ñandú", cov.unknown_hashes)


def test_otros_mods_instalados(tmp_path):
    otro = ([("ModFolder", "OtroMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
            {"Data/attrib/a.lua": b'GameData["zzz_secreto"] = 1\n'})
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD, "OtroMod": otro})
    i = Index.build(resolve(g, "MiMod"))
    assert "attrib/a.lua" not in i  # no está en la cadena del mod
    assert build_dictionary(i, use_cache=False).name_of(name_hash("zzz_secreto")) == "zzz_secreto"
    i.close()


def test_consola(tmp_path, monkeypatch, capsys):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    monkeypatch.setenv("DAWN_GAME_DIR", str(g))
    monkeypatch.setenv("DAWN_MOD", "MiMod")
    assert cli.main(["diccionario"]) == 0
    out = capsys.readouterr().out
    assert "Aprendidos 4 nombres" in out and "modifier_33" in out and "zzz_secreto" not in out
    assert RgdDictionary.load(user_dic_dir() / "aprendidos.rgd_dic").name_of(name_hash("faith")) == "faith"
