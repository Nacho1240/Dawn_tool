import pytest

import synth
from dawn_tool.attrib.compare import MISSING, compare_versions
from dawn_tool.attrib.damage import (
    path_to_weapon_ref, plan_damage, target_folder, unit_weapons, weapon_damage, weapon_ref_to_path, weapon_users,
)
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.safety.transaction import ChangeKind


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def unidad(*hardpoints: list[str]) -> bytes:
    hps = RgdTable()
    for i, armas in enumerate(hardpoints, 1):
        wt = RgdTable()
        for j, a in enumerate(armas, 1):
            wt[f"weapon_{j:02d}"] = _t(weapon=a, name_for_this_weapon_choice="x")
        hps[f"hardpoint_{i:02d}"] = _t(weapon_table=wt)
    f = RgdFile()
    f.root["combat_ext"] = _t(hardpoints=hps)
    return f.to_bytes()


def arma(mn: float, mx: float, moral: float = 4.0, ap: float = 50.0) -> bytes:
    f = RgdFile()
    f.root["reload_time"] = 1.5
    f.root["area_effect"] = _t(weapon_damage=_t(armour_damage=_t(
        min_damage=mn, max_damage=mx, morale_damage=moral, armour_piercing=ap)))
    return f.to_bytes()


def squad(tropa: str, *lideres: str, nombre: str = "$500") -> bytes:
    f = RgdFile()
    f.root["squad_loadout_ext"] = _t(trooper_base=_t(type=tropa))
    if lideres:
        f.root["squad_leader_ext"] = _t(**{f"leader_{i}": _t(leader=_t(type=l)) for i, l in enumerate(lideres, 1)})
    f.root["squad_ui_ext"] = _t(ui_info=_t(screen_name_id=nombre))
    f.root["squad_requirement_ext"] = _t(requirements=_t(required_1=_t(structure_name="ebps\\edificio.lua")))
    return f.to_bytes()


MOD = (
    [("UIName", "Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
     ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/ebps/marine.rgd": unidad(["weapon\\bolter.lua", "weapon\\plasma.lua"], ["weapon\\espada.lua"], []),
        "Data/attrib/ebps/sargento.rgd": unidad(["weapon\\bolter.lua"]),
        "Data/attrib/ebps/roto.rgd": unidad(["weapon\\no_existe.lua", ""]),
        "Data/attrib/weapon/bolter.rgd": arma(18.5, 23.0),
        "Data/attrib/weapon/espada.rgd": arma(40.0, 60.0),
        "Data/attrib/sbps/escuadra_marines.rgd": squad("ebps\\marine.lua", "ebps\\sargento.lua", "ebps\\falta.lua"),
        "Locale/Spanish/mimod.ucs": synth.make_ucs([(500, "Escuadra de marines")]),
    },
)


@pytest.fixture
def idx(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    # el plasma solo está en el juego base (DXP2Data.sga)
    (g / "DXP2" / "DXP2Data.sga").write_bytes(synth.make_sga({"attrib/weapon/plasma.rgd": arma(30.0, 40.0)}))
    i = Index.build(resolve(g, "MiMod"))
    yield i
    i.close()


def test_rutas_de_armas():
    assert weapon_ref_to_path("weapon\\Chaos_Bolter.lua") == "attrib/weapon/chaos_bolter.rgd"
    assert weapon_ref_to_path("  ") is None
    assert path_to_weapon_ref("attrib/weapon/bolter_marine.rgd") == "weapon\\bolter_marine.lua"


def test_armas_de_una_unidad(idx):
    s = unit_weapons(idx, "attrib/ebps/marine.rgd")
    assert [(x.hardpoint, x.slot, x.path, x.exists) for x in s] == [
        ("hardpoint_01", "weapon_01", "attrib/weapon/bolter.rgd", True),
        ("hardpoint_01", "weapon_02", "attrib/weapon/plasma.rgd", True),   # mejora: también cuenta
        ("hardpoint_02", "weapon_01", "attrib/weapon/espada.rgd", True),
    ]
    rotas = unit_weapons(idx, "attrib/ebps/roto.rgd")
    assert [(x.path, x.exists) for x in rotas] == [("attrib/weapon/no_existe.rgd", False)]


def test_quien_usa_cada_arma(idx):
    u = weapon_users(idx)
    assert u["attrib/weapon/bolter.rgd"] == ["attrib/ebps/marine.rgd", "attrib/ebps/sargento.rgd"]
    assert u["attrib/weapon/espada.rgd"] == ["attrib/ebps/marine.rgd"]


def test_subir_dano_aplicar_y_deshacer(idx, tmp_path):
    assert target_folder(idx) == idx.resolved.game_dir / "MiMod" / "Data"
    dp = plan_damage(idx, ["attrib/weapon/espada.rgd"], 50, unit="attrib/ebps/marine.rgd")
    assert [(r.field, r.before, r.after) for r in dp.rows] == [("min_damage", 40.0, 60.0), ("max_damage", 60.0, 90.0)]
    assert dp.warnings == []
    prev = dp.plan.preview()
    assert [p.kind for p in prev] == [ChangeKind.MODIFY]
    t = dp.plan.apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(idx.resolved.game_dir, "MiMod"))
    assert weapon_damage(i2, "attrib/weapon/espada.rgd") == {"min_damage": 60.0, "max_damage": 90.0,
                                                             "morale_damage": 4.0}
    ap = RgdFile.parse(i2.read("attrib/weapon/espada.rgd")).root["area_effect"]["weapon_damage"]["armour_damage"]
    assert ap["armour_piercing"] == 50.0  # los porcentajes de perforación no se tocan
    t.undo()
    i3 = Index.build(resolve(idx.resolved.game_dir, "MiMod"))
    assert weapon_damage(i3, "attrib/weapon/espada.rgd")["min_damage"] == 40.0


def test_arma_del_juego_base_se_escribe_en_el_mod(idx, tmp_path):
    dp = plan_damage(idx, ["attrib/weapon/plasma.rgd"], -10, fields=("min_damage", "max_damage", "morale_damage"))
    prev = dp.plan.preview()
    assert [(p.rel, p.kind) for p in prev] == [("attrib/weapon/plasma.rgd", ChangeKind.CREATE)]
    sga = idx.resolved.game_dir / "DXP2" / "DXP2Data.sga"
    antes = sga.read_bytes()
    dp.plan.apply(backup_root=tmp_path / "resp")
    assert sga.read_bytes() == antes  # el juego base no se toca
    i2 = Index.build(resolve(idx.resolved.game_dir, "MiMod"))
    assert i2.winner("attrib/weapon/plasma.rgd").source.module == "MiMod"
    assert weapon_damage(i2, "attrib/weapon/plasma.rgd") == pytest.approx(  # float32
        {"min_damage": 27.0, "max_damage": 36.0, "morale_damage": 3.6})
    i2.close()


def test_arma_compartida_avisa(idx):
    dp = plan_damage(idx, ["attrib/weapon/bolter.rgd"], 20, unit="attrib/ebps/marine.rgd")
    assert dp.warnings and "sargento.rgd" in dp.warnings[0]


def test_arma_compartida_duplicada(idx, tmp_path):
    dp = plan_damage(idx, ["attrib/weapon/bolter.rgd"], 100, unit="attrib/ebps/marine.rgd", duplicate_shared=True)
    assert dp.warnings == []
    assert {(p.rel, p.kind) for p in dp.plan.preview()} == {
        ("attrib/weapon/bolter_marine.rgd", ChangeKind.CREATE), ("attrib/ebps/marine.rgd", ChangeKind.MODIFY)}
    dp.plan.apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(idx.resolved.game_dir, "MiMod"))
    assert weapon_damage(i2, "attrib/weapon/bolter.rgd")["min_damage"] == 18.5        # el sargento no cambia
    assert weapon_damage(i2, "attrib/weapon/bolter_marine.rgd")["min_damage"] == 37.0
    armas = [s.path for s in unit_weapons(i2, "attrib/ebps/marine.rgd")]
    assert armas[0] == "attrib/weapon/bolter_marine.rgd" and "attrib/weapon/plasma.rgd" in armas
    assert [s.path for s in unit_weapons(i2, "attrib/ebps/sargento.rgd")] == ["attrib/weapon/bolter.rgd"]
    i2.close()


def test_squads_y_nombres(idx):
    from dawn_tool.attrib.squads import list_squads, load_texts, read_squad
    texts = load_texts(idx.resolved)
    assert texts[500] == "Escuadra de marines" and texts[1] == "Marine"  # del mod y de W40k
    sq = read_squad(idx, "attrib/sbps/escuadra_marines.rgd", texts)
    assert sq.name == "Escuadra de marines" and sq.name_id == "$500"
    assert [(m.role, m.path, m.exists) for m in sq.members] == [
        ("tropa", "attrib/ebps/marine.rgd", True),
        ("líder 1", "attrib/ebps/sargento.rgd", True),
        ("líder 2", "attrib/ebps/falta.rgd", False),
    ]  # el edificio requerido no es miembro
    assert sq.label == "Escuadra de marines — attrib/sbps/escuadra_marines.rgd"
    assert [s.path for s in list_squads(idx)] == ["attrib/sbps/escuadra_marines.rgd"]


def test_plantilla_ref_en_comparacion(tmp_path):
    def w(v):
        f = RgdFile()
        f.root["area_effect"] = _t(**{"$REF": "tables\\area_effect_table.lua", "radius": v})
        return f.to_bytes()
    mod = ([("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
           {"Data/attrib/weapon/w.rgd": w(5.0)})
    g = synth.make_game(tmp_path / "j", extra_modules={"MiMod": mod})
    (g / "DXP2" / "DXP2Data.sga").write_bytes(synth.make_sga({"attrib/weapon/w.rgd": w(2.0)}))
    i = Index.build(resolve(g, "MiMod"))
    _v, campos = compare_versions(i, "attrib/weapon/w.rgd")
    [c] = campos
    assert c.values == (5.0, 2.0) and c.template == "tables\\area_effect_table.lua"
    i.close()


def test_arma_inexistente(idx):
    dp = plan_damage(idx, ["attrib/weapon/no_existe.rgd"], 10)
    assert dp.rows == [] and "no existe" in dp.warnings[0]


def test_comparar_versiones(tmp_path):
    base = RgdFile()
    base.root["reload_time"] = 1.0
    base.root["max_range"] = 30.0
    base.root["solo_base"] = True
    mod_v = RgdFile()
    mod_v.root["reload_time"] = 2.0
    mod_v.root["max_range"] = 30.0
    mod = ([("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
           {"Data/attrib/weapon/w.rgd": mod_v.to_bytes()})
    g = synth.make_game(tmp_path / "j", extra_modules={"MiMod": mod})
    (g / "DXP2" / "DXP2Data.sga").write_bytes(synth.make_sga({"attrib/weapon/w.rgd": base.to_bytes()}))
    i = Index.build(resolve(g, "MiMod"))
    versiones, campos = compare_versions(i, "attrib/weapon/w.rgd")
    assert [v.source.module for v in versiones] == ["MiMod", "DXP2"]
    por = {c.field: c for c in campos}
    rt = por[(name_hash("reload_time"),)]
    assert rt.values == (2.0, 1.0) and rt.winner_from == 0       # lo cambia el mod
    sb = por[(name_hash("solo_base"),)]
    assert sb.values == (MISSING, True)
    assert (name_hash("max_range"),) not in por                  # igual en todas: no aparece
    _v, todos = compare_versions(i, "attrib/weapon/w.rgd", only_changed=False)
    mr = next(c for c in todos if c.field == (name_hash("max_range"),))
    assert mr.winner_from == 1                                   # se definió en el juego base
    i.close()


@pytest.mark.real
def test_real_vista_previa_sin_escribir(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    i = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    unit = "attrib/ebps/races/chaos/troops/chaos_marine_bolter.rgd"
    slots = unit_weapons(i, unit)
    assert slots and all(s.exists for s in slots)
    dp = plan_damage(i, [s.path for s in slots], 25, unit=unit)
    assert dp.rows and all(abs(r.after - r.before * 1.25) < 0.01 for r in dp.rows)
    assert dp.target == game_dir / "DOW3G_Data_DC" / "Data"
    dp.plan.preview()  # solo vista previa: nunca se aplica sobre la instalación real
    _v, campos = compare_versions(i, "attrib/weapon/chaos_bolter.rgd")
    assert len(_v) == 3
    i.close()
