"""Herencia de los .lua del attrib (visor de herencia)."""

import synth
from dawn_tool.attrib import lua_inherit as L
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve

BS = chr(92)
HIJO = f"""-- File: 'ebps{BS}x{BS}hijo.lua'
GameData = Inherit([[ebps{BS}x{BS}padre.lua]])
MetaData = InheritMeta([[ebps{BS}x{BS}padre.lua]])

GameData["projectile_ext"]["speed"] = 50.00000
GameData["entity_blueprint_ext"]["animator"] = "Races/X/Hijo"
GameData["type_ext"]["type_armour"] = Reference([[type_armour{BS}tp_vehicle.lua]])
MetaData["$METADATATAG"] = {{desc = [[]], type = 7, }}
"""
PADRE = f"""GameData = Inherit([[ebps{BS}x{BS}base.nil]])
GameData["projectile_ext"]["speed"] = 30.00000
GameData["projectile_ext"]["explode_on_miss"] = true
"""
BASE = """GameData = Inherit([[]])
GameData["projectile_ext"]["speed"] = 10.00000
GameData["health_ext"]["hitpoints"] = 100.00000
"""


def test_parse():
    padre, valores = L.parse(HIJO)
    assert padre == f"ebps{BS}x{BS}padre.lua"
    assert valores == {"projectile_ext/speed": 50.0, "entity_blueprint_ext/animator": "Races/X/Hijo",
                       "type_ext/type_armour/$REF": f"type_armour{BS}tp_vehicle.lua"}


def test_cadena_y_origenes(tmp_path):
    keys = [("UIName", "MiMod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
            ("RequiredMod.1", "DXP2")]
    files = {"Data/attrib/ebps/x/hijo.lua": HIJO.encode(), "Data/attrib/ebps/x/padre.lua": PADRE.encode(),
             "Data/attrib/ebps/x/base.nil": BASE.encode(),
             "Data/attrib/ebps/x/huerfano.lua": f"GameData = Inherit([[ebps{BS}no_esta.nil]])\n".encode()}
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": (keys, files)})
    idx = Index.build(resolve(g, "MiMod"))
    niveles = L.chain(idx, "attrib/ebps/x/hijo.lua")
    assert [lv.path for lv in niveles] == ["attrib/ebps/x/hijo.lua", "attrib/ebps/x/padre.lua",
                                           "attrib/ebps/x/base.nil"]
    o = {x.field: x for x in L.origins(niveles)}
    assert o["projectile_ext/speed"].value == 50.0 and o["projectile_ext/speed"].level == 0
    assert o["projectile_ext/speed"].overridden == ((1, 30.0), (2, 10.0))
    assert o["projectile_ext/explode_on_miss"].level == 1 and o["health_ext/hitpoints"].level == 2
    roto = L.chain(idx, "attrib/ebps/x/huerfano.lua")
    assert roto[-1].missing and roto[-1].path == f"ebps{BS}no_esta.nil"
    idx.close()
