"""Modelo de unidad (B3) y caché de datos derivados (B4)."""

import os

import synth
from dawn_tool.attrib.unit import UnitModel, extract_entity, extract_squad, model_path, race_of
from dawn_tool.formats.rgd import RgdFile, RgdTable, WStr
from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def entidad(hp=390.0, req=47.5) -> bytes:
    f = RgdFile()
    f.root["health_ext"] = _t(hitpoints=hp, morale_death=40.0)
    f.root["cost_ext"] = _t(time_cost=_t(cost=_t(**{"$REF": "tables\\cost_table.lua", "requisition": req,
                                                    "power": 0.0}), time_seconds=5.5))
    f.root["type_ext"] = _t(type_armour=_t(**{"$REF": "type_armour\\tp_infantry_heavy_med.lua"}))
    f.root["moving_ext"] = _t(speed_max=16.0)
    f.root["sight_ext"] = _t(sight_radius=25.0)
    f.root["ability_ext"] = _t(abilities=_t(ability_01="abilities\\granadas.lua", ability_02=""))
    f.root["entity_blueprint_ext"] = _t(animator="Races/Chaos/Troops/Marine")
    f.root["ui_ext"] = _t(ui_info=_t(screen_name_id=WStr("$501"), icon_name="chaos_icons/marine"))
    f.root["combat_ext"] = _t(hardpoints=_t(hardpoint_01=_t(weapon_table=_t(
        weapon_01=_t(weapon="weapon\\bolter.lua"), weapon_02=_t(weapon="weapon\\plasma.lua")))))
    return f.to_bytes()


def squad() -> bytes:
    f = RgdFile()
    f.root["squad_loadout_ext"] = _t(trooper_base=_t(type="ebps\\races\\chaos\\marine.lua"), unit_min=4.0,
                                     unit_max=10.0)
    f.root["squad_leader_ext"] = _t(max_leaders=1.0, leader_1=_t(
        leader=_t(type="ebps\\races\\chaos\\campeon.lua"),
        cost_time=_t(cost=_t(requisition=65.0, power=10.0), time_seconds=20.0)))
    f.root["squad_morale_ext"] = _t(max=300.0)
    f.root["squad_reinforce_ext"] = _t(cost=_t(cost=_t(requisition=50.0), time_seconds=9.0), max_upgrades=2.0)
    f.root["squad_cap_ext"] = _t(squad_cap_usage=2.0)
    f.root["squad_ui_ext"] = _t(ui_info=_t(screen_name_id=WStr("$500")))
    f.root["squad_requirement_ext"] = _t(requirements=_t(required_1=_t(structure_name="ebps\\templo.lua")))
    f.root["squad_jump_ext"] = _t(requirements=_t(required_1=_t(research_name="salto")))
    return f.to_bytes()


MOD = (
    [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/sbps/races/chaos/escuadra.rgd": squad(),
        "Data/attrib/ebps/races/chaos/marine.rgd": entidad(),
        "Data/attrib/ebps/races/chaos/campeon.rgd": entidad(650.0, 55.0),
        "Data/art/ebps/races/chaos/troops/marine.whm": b"whm",
        "Locale/Spanish/mimod.ucs": synth.make_ucs([(500, "Escuadra"), (501, "Marine")]),
    },
)


def test_extraccion_de_entidad_y_squad():
    e = extract_entity(entidad())
    assert (e.hitpoints, e.morale_death, e.armour_type, e.speed, e.sight) == (
        390.0, 40.0, "tp_infantry_heavy_med", 16.0, 25.0)
    assert e.cost == {"requisition": 47.5, "power": 0.0} and e.cost_seconds == 5.5
    assert e.abilities == ["abilities\\granadas.lua"] and e.name_id == "$501"
    assert e.weapons == [("hardpoint_01", "weapon_01", "weapon\\bolter.lua"),
                         ("hardpoint_01", "weapon_02", "weapon\\plasma.lua")]
    s = extract_squad(squad())
    assert (s.unit_min, s.unit_max, s.max_leaders, s.morale, s.cap, s.max_upgrades) == (4, 10, 1, 300, 2, 2)
    assert s.reinforce_cost == {"requisition": 50.0} and s.reinforce_seconds == 9.0
    [ld] = s.leaders
    assert ld.ref.endswith("campeon.lua") and ld.cost == {"requisition": 65.0, "power": 10.0}
    assert {(r.ext, r.kind, r.to_build) for r in s.requirements} == {
        ("squad_requirement_ext", "structure_name", True), ("squad_jump_ext", "research_name", False)}


def test_rutas_derivadas():
    assert race_of("attrib/sbps/races/tau/x.rgd") == "tau" and race_of("attrib/ebps/environment/x.rgd") == ""
    assert model_path("Races/Chaos/Troops/Marine") == "art/ebps/races/chaos/troops/marine.whm"


def test_modelo_y_cache(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    idx = Index.build(resolve(g, "MiMod"))
    from dawn_tool.attrib.squads import load_texts
    cache_path = tmp_path / "cache.pickle"
    c = DerivedCache(cache_path)
    m = UnitModel(idx, load_texts(idx.resolved), c)
    u = m.unit("attrib/sbps/races/chaos/escuadra.rgd")
    assert u.name == "Escuadra" and u.race == "chaos"
    assert [(x.role, x.path, x.exists, x.cost) for x in u.members] == [
        ("tropa", "attrib/ebps/races/chaos/marine.rgd", True, {}),
        ("líder 1", "attrib/ebps/races/chaos/campeon.rgd", True, {"requisition": 65.0, "power": 10.0})]
    t = u.trooper
    assert t.name == "Marine" and t.model == "art/ebps/races/chaos/troops/marine.whm" and t.model in idx
    assert [w.path for w in m.weapons(t)] == ["attrib/weapon/bolter.rgd", "attrib/weapon/plasma.rgd"]
    assert m.weapon_users()["attrib/weapon/bolter.rgd"] == ["attrib/ebps/races/chaos/campeon.rgd",
                                                           "attrib/ebps/races/chaos/marine.rgd"]
    m.prune_and_save()
    assert cache_path.is_file() and c.misses == 3

    # otra apertura: todo sale de la caché
    c2 = DerivedCache(cache_path)
    m2 = UnitModel(idx, None, c2)
    m2.units()
    m2.weapon_users()
    assert c2.misses == 0 and c2.hits > 0

    # cambia un archivo: solo ese se vuelve a leer
    p = g / "MiMod" / "Data" / "attrib" / "ebps" / "races" / "chaos" / "marine.rgd"
    p.write_bytes(entidad(hp=500.0))
    os.utime(p, ns=(p.stat().st_mtime_ns + 10**9, p.stat().st_mtime_ns + 10**9))
    idx2 = Index.build(resolve(g, "MiMod"))
    c3 = DerivedCache(cache_path)
    m3 = UnitModel(idx2, None, c3)
    assert m3.entity("attrib/ebps/races/chaos/marine.rgd").data.hitpoints == 500.0
    m3.units()
    assert c3.misses == 1
    idx.close()
    idx2.close()


def test_cache_danada_se_rehace(tmp_path):
    p = tmp_path / "c.pickle"
    p.write_bytes(b"no es un pickle")
    assert DerivedCache(p)._data == {}


def test_carpetas_vigiladas(tmp_path):
    from dawn_tool.gui.watcher import watched_paths
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    paths = {os.path.normcase(p) for p in watched_paths(resolve(g, "MiMod"))}
    base = g / "MiMod"
    assert os.path.normcase(str(base / "Data" / "attrib" / "ebps" / "races" / "chaos")) in paths
    assert os.path.normcase(str(base / "Locale" / "Spanish")) in paths
    assert os.path.normcase(str(g / "MiMod.module")) in paths
    assert not any("dxp2" in p.lower() for p in paths)  # el juego base no se vigila
