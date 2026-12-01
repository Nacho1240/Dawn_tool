import pytest

import synth
from dawn_tool.attrib.compare import MISSING, compare_versions
from dawn_tool.attrib.damage import (
    path_to_weapon_ref, plan_damage, target_folder, unit_weapons, weapon_damage, weapon_ref_to_path, weapon_users,
)
from dawn_tool.errors import DawnToolError
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.patch import PatchMissing, PatchMod, RecipeBook, plan_reapply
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


@pytest.fixture
def pidx(idx, tmp_path):
    """El mismo juego, con el mod de parches creado y abierto."""
    g = idx.resolved.game_dir
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    i = Index.build(resolve(g, "DawnTool_MiMod"))
    yield i
    i.close()


def _reabrir(i):
    return Index.build(resolve(i.resolved.game_dir, i.resolved.name))


def test_sin_parche_no_se_escribe(idx):
    with pytest.raises(PatchMissing, match="DawnTool_MiMod"):
        target_folder(idx)
    with pytest.raises(PatchMissing):
        plan_damage(idx, ["attrib/weapon/espada.rgd"], 50)


def test_subir_dano_aplicar_y_deshacer(pidx, tmp_path):
    g = pidx.resolved.game_dir
    assert [m.name for m in pidx.resolved.modules][:2] == ["DawnTool_MiMod", "MiMod"]
    assert target_folder(pidx) == g / "DawnTool_MiMod" / "Data"
    original = (g / "MiMod" / "Data" / "attrib" / "weapon" / "espada.rgd").read_bytes()
    dp = plan_damage(pidx, ["attrib/weapon/espada.rgd"], 50, unit="attrib/ebps/marine.rgd")
    assert [(r.field, r.before, r.after) for r in dp.rows] == [("min_damage", 40.0, 60.0), ("max_damage", 60.0, 90.0)]
    assert dp.warnings == []
    prev = dp.plan.preview()
    assert [(p.rel, p.kind) for p in prev] == [("Data/attrib/weapon/espada.rgd", ChangeKind.CREATE),
                                               ("recetas.json", ChangeKind.MODIFY)]
    t = dp.plan.apply(backup_root=tmp_path / "resp")
    i2 = _reabrir(pidx)
    assert i2.winner("attrib/weapon/espada.rgd").source.module == "DawnTool_MiMod"
    assert weapon_damage(i2, "attrib/weapon/espada.rgd") == {"min_damage": 60.0, "max_damage": 90.0,
                                                             "morale_damage": 4.0}
    ap = RgdFile.parse(i2.read("attrib/weapon/espada.rgd")).root["area_effect"]["weapon_damage"]["armour_damage"]
    assert ap["armour_piercing"] == 50.0  # los porcentajes de perforación no se tocan
    assert (g / "MiMod" / "Data" / "attrib" / "weapon" / "espada.rgd").read_bytes() == original
    [receta] = RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas
    assert receta.origen == "editor de daño" and [(o.op, o.campo, o.valor, o.antes, o.despues)
                                                  for o in receta.operaciones] == [
        ("multiplicar", "area_effect/weapon_damage/armour_damage/min_damage", 1.5, 40.0, 60.0),
        ("multiplicar", "area_effect/weapon_damage/armour_damage/max_damage", 1.5, 60.0, 90.0)]
    t.undo()
    i3 = _reabrir(pidx)
    assert weapon_damage(i3, "attrib/weapon/espada.rgd")["min_damage"] == 40.0
    assert RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas == []  # deshacer quita la receta


def test_dano_respecto_al_original_se_puede_bajar(pidx, tmp_path):
    from dawn_tool.attrib.damage import original_damage
    g = pidx.resolved.game_dir
    resp = tmp_path / "resp"
    espada = "attrib/weapon/espada.rgd"
    # el caso del usuario: +200 %, +10 % y +20 % acumulados sobre el valor actual
    i = pidx
    for pct in (200, 10, 20):
        plan_damage(i, [espada], pct).plan.apply(backup_root=resp)
        i = _reabrir(i)
    assert weapon_damage(i, espada)["min_damage"] == pytest.approx(158.4)
    assert original_damage(i, espada) == {"min_damage": 40.0, "max_damage": 60.0, "morale_damage": 4.0}
    assert len(RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas) == 3

    # bajar a +50 % respecto al original, sin deshacer nada
    dp = plan_damage(i, [espada], 50, from_original=True)
    assert [(r.field, r.after) for r in dp.rows] == [("min_damage", 60.0), ("max_damage", 90.0)]
    assert dp.rows[0].before == pytest.approx(158.4)
    dp.plan.apply(backup_root=resp)
    i = _reabrir(i)
    assert weapon_damage(i, espada)["max_damage"] == 90.0
    [receta] = RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas   # reemplazó a las tres
    assert {(o.op, o.valor, o.antes) for o in receta.operaciones} == {("multiplicar", 1.5, 40.0),
                                                                      ("multiplicar", 1.5, 60.0)}
    patch = PatchMod.for_index(i)
    rp = plan_reapply(i, patch, RecipeBook.load(patch.recipes_path))
    assert not rp.skipped and [p for p in rp.plan.preview() if p.kind != ChangeKind.UNCHANGED] == []

    # 0 % respecto al original: vuelve al original y el arma sale del parche
    dp = plan_damage(i, [espada], 0, from_original=True)
    assert [(p.rel, p.kind) for p in dp.plan.preview()] == [("Data/attrib/weapon/espada.rgd", ChangeKind.DELETE),
                                                            ("recetas.json", ChangeKind.MODIFY)]
    dp.plan.apply(backup_root=resp)
    i = _reabrir(i)
    assert i.winner(espada).source.module == "MiMod"
    assert RecipeBook.load(g / "DawnTool_MiMod" / "recetas.json").recetas == []


def test_dano_respecto_al_original_en_una_copia(pidx, tmp_path):
    from dawn_tool.attrib.damage import original_damage
    resp = tmp_path / "resp"
    plan_damage(pidx, ["attrib/weapon/bolter.rgd"], 100, unit="attrib/ebps/marine.rgd",
                duplicate_shared=True).plan.apply(backup_root=resp)
    i = _reabrir(pidx)
    copia = "attrib/weapon/bolter_marine.rgd"
    assert original_damage(i, copia) == original_damage(i, "attrib/weapon/bolter.rgd")
    base = original_damage(i, copia)["min_damage"]
    dp = plan_damage(i, [copia], 10, from_original=True)
    assert dp.rows[0].after == round(base * 1.1, 3)


def test_arma_del_juego_base_se_escribe_en_el_parche(pidx, tmp_path):
    dp = plan_damage(pidx, ["attrib/weapon/plasma.rgd"], -10, fields=("min_damage", "max_damage", "morale_damage"))
    prev = dp.plan.preview()
    assert ("Data/attrib/weapon/plasma.rgd", ChangeKind.CREATE) in [(p.rel, p.kind) for p in prev]
    sga = pidx.resolved.game_dir / "DXP2" / "DXP2Data.sga"
    antes = sga.read_bytes()
    dp.plan.apply(backup_root=tmp_path / "resp")
    assert sga.read_bytes() == antes  # el juego base no se toca
    i2 = _reabrir(pidx)
    assert i2.winner("attrib/weapon/plasma.rgd").source.module == "DawnTool_MiMod"
    assert weapon_damage(i2, "attrib/weapon/plasma.rgd") == pytest.approx(  # float32
        {"min_damage": 27.0, "max_damage": 36.0, "morale_damage": 3.6})
    i2.close()


def test_arma_compartida_avisa(pidx):
    dp = plan_damage(pidx, ["attrib/weapon/bolter.rgd"], 20, unit="attrib/ebps/marine.rgd")
    assert dp.warnings and "sargento.rgd" in dp.warnings[0]


def test_arma_compartida_duplicada(pidx, tmp_path):
    dp = plan_damage(pidx, ["attrib/weapon/bolter.rgd"], 100, unit="attrib/ebps/marine.rgd", duplicate_shared=True)
    assert dp.warnings == []
    assert {(p.rel, p.kind) for p in dp.plan.preview()} == {
        ("Data/attrib/weapon/bolter_marine.rgd", ChangeKind.CREATE),
        ("Data/attrib/ebps/marine.rgd", ChangeKind.CREATE), ("recetas.json", ChangeKind.MODIFY)}
    assert [o.op for o in dp.operations] == ["copiar", "fijar", "multiplicar", "multiplicar"]
    dp.plan.apply(backup_root=tmp_path / "resp")
    i2 = _reabrir(pidx)
    assert weapon_damage(i2, "attrib/weapon/bolter.rgd")["min_damage"] == 18.5        # el sargento no cambia
    assert weapon_damage(i2, "attrib/weapon/bolter_marine.rgd")["min_damage"] == 37.0
    armas = [s.path for s in unit_weapons(i2, "attrib/ebps/marine.rgd")]
    assert armas[0] == "attrib/weapon/bolter_marine.rgd" and "attrib/weapon/plasma.rgd" in armas
    assert [s.path for s in unit_weapons(i2, "attrib/ebps/sargento.rgd")] == ["attrib/weapon/bolter.rgd"]
    i2.close()


def test_volver_a_aplicar_recetas(pidx, tmp_path):
    g = pidx.resolved.game_dir
    patch = PatchMod(g, "MiMod")
    plan_damage(pidx, ["attrib/weapon/bolter.rgd"], 100, unit="attrib/ebps/marine.rgd",
                duplicate_shared=True).plan.apply(backup_root=tmp_path / "resp")
    i2 = _reabrir(pidx)
    plan_damage(i2, ["attrib/weapon/espada.rgd"], 50).plan.apply(backup_root=tmp_path / "resp")
    i3 = _reabrir(pidx)
    book = RecipeBook.load(patch.recipes_path)
    assert len(book.recetas) == 2

    # sin cambios en el original, volver a aplicar no cambia nada
    rp = plan_reapply(i3, patch, book)
    assert not rp.skipped and all(p.kind == ChangeKind.UNCHANGED for p in rp.plan.preview())

    # el mod se actualiza: la espada cambia en el original y el bólter no
    (g / "MiMod" / "Data" / "attrib" / "weapon" / "espada.rgd").write_bytes(arma(45.0, 60.0))
    (g / "DawnTool_MiMod" / "Data" / "attrib" / "weapon" / "espada.rgd").unlink()  # p. ej. se borró el parche
    i4 = _reabrir(pidx)
    rp = plan_reapply(i4, patch, book)
    [salt] = rp.skipped
    assert salt.operation.campo.endswith("min_damage") and "45.0" in salt.note
    rp.plan.apply(backup_root=tmp_path / "resp")
    i5 = _reabrir(pidx)
    assert weapon_damage(i5, "attrib/weapon/espada.rgd")["min_damage"] == 45.0   # no se pisó
    assert weapon_damage(i5, "attrib/weapon/espada.rgd")["max_damage"] == 90.0   # sí se aplicó
    assert weapon_damage(i5, "attrib/weapon/bolter_marine.rgd")["min_damage"] == 37.0


def test_traer_cambios_hechos_en_el_mod(idx, tmp_path):
    from dawn_tool.patch.migrate import apply_move, pending, plan_move
    from dawn_tool.safety.transaction import ChangePlan
    g = idx.resolved.game_dir
    # un cambio de la etapa 2, escrito directo en el mod (arma del juego base copiada al mod)
    viejo = ChangePlan(g / "MiMod" / "Data", "Daño +10 %: plasma.rgd")
    viejo.write("attrib/weapon/plasma.rgd", arma(33.0, 44.0))
    viejo.apply(backup_root=tmp_path / "resp")
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    pi = Index.build(resolve(g, "DawnTool_MiMod"))
    patch = PatchMod.for_index(pi)
    pend = pending(pi, patch, backup_root=tmp_path / "resp")
    assert [t.description for t in pend] == ["Daño +10 %: plasma.rgd"]
    mp = plan_move(pi, patch, pend, label=lambda h: {name_hash("min_damage"): "min_damage"}.get(h, f"0x{h:08x}"))
    assert {(o.op, o.campo.split("/")[-1], o.antes, o.valor) for o in mp.operations} >= {
        ("fijar", "min_damage", 30.0, 33.0)}
    _t2, problemas = apply_move(mp, backup_root=tmp_path / "resp")
    assert problemas == []
    assert not (g / "MiMod" / "Data" / "attrib" / "weapon" / "plasma.rgd").exists()  # el mod quedó como antes
    i2 = _reabrir(pi)
    assert i2.winner("attrib/weapon/plasma.rgd").source.module == "DawnTool_MiMod"
    assert weapon_damage(i2, "attrib/weapon/plasma.rgd")["min_damage"] == 33.0
    rp = plan_reapply(i2, patch, RecipeBook.load(patch.recipes_path))
    assert not rp.skipped


def test_modulo_del_parche(idx):
    texto = PatchMod(idx.resolved.game_dir, "MiMod").module_text()
    assert "ModFolder = DawnTool_MiMod" in texto and "RequiredMod.1 = MiMod" in texto
    assert "RequiredMod.2 = DXP2" in texto and "DataFolder.1 = Data" in texto and "\r\n" in texto
    assert "\r\nArchiveFile.1 = \r\n" in texto
    from dawn_tool.formats.module import ModuleFile
    assert ModuleFile.parse(texto.encode("utf-8")).too_long() == []


def test_nombre_del_parche_cabe_en_el_juego(tmp_path):
    from dawn_tool.formats.module import ModuleFile
    # el UIName de 3rd Generation + «(Dawn Tool)» tenía 39 caracteres y el juego rechazó el .module
    g = synth.make_game(tmp_path / "juego", extra_modules={"Largo": (
        [("UIName", "Dawn of War: 3rd Generation"), ("ModFolder", "Largo"), ("DataFolder.1", "Data"),
         ("RequiredMod.1", "DXP2")], {"Data/x.txt": b""})})
    m = ModuleFile.parse(PatchMod(g, "Largo").module_text().encode("utf-8"))
    assert m.ui_name == "DT: Dawn of War: 3rd Generation" and len(m.ui_name) == 31 and m.too_long() == []
    viejo = ModuleFile.parse(b"[global]\r\nUIName = Dawn of War: 3rd Generation (Dawn Tool)\r\nModVersion = 1.0\r\n")
    assert viejo.too_long() == [("UIName", 39, 31)]
    with pytest.raises(DawnToolError, match="31"):
        PatchMod(g, "Un_mod_con_nombre_muy_largo").plan_create()


def test_reparar_modulo_del_parche(idx, tmp_path):
    g = idx.resolved.game_dir
    patch = PatchMod(g, "MiMod")
    patch.plan_create().apply(backup_root=tmp_path / "resp")
    assert not patch.needs_repair()
    viejo = patch.module_text().replace("ArchiveFile.1 = \r\n\r\n", "")
    patch.module_path.write_bytes(viejo.encode("utf-8"))
    assert patch.needs_repair()
    tx = patch.plan_repair().apply(backup_root=tmp_path / "resp")
    assert not patch.needs_repair() and "ArchiveFile.1" in patch.module_path.read_text(encoding="utf-8")
    tx.undo()
    assert patch.needs_repair()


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


def test_arma_inexistente(pidx):
    dp = plan_damage(pidx, ["attrib/weapon/no_existe.rgd"], 10)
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
def test_real_vista_previa_sin_escribir(game_dir, tmp_path, monkeypatch):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    i = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    # el parche apunta a una carpeta temporal: la instalación real nunca se escribe
    monkeypatch.setattr(PatchMod, "for_index", classmethod(lambda cls, _i: cls(tmp_path, "DOW3G_Data_DC")))
    unit = "attrib/ebps/races/chaos/troops/chaos_marine_bolter.rgd"
    slots = unit_weapons(i, unit)
    assert slots and all(s.exists for s in slots)
    dp = plan_damage(i, [s.path for s in slots], 25, unit=unit)
    assert dp.rows and all(abs(r.after - r.before * 1.25) < 0.01 for r in dp.rows)
    assert dp.target == tmp_path / "DawnTool_DOW3G_Data_DC" / "Data"
    dp.plan.preview()  # solo vista previa: nunca se aplica sobre la instalación real
    _v, campos = compare_versions(i, "attrib/weapon/chaos_bolter.rgd")
    assert len(_v) == 3
    i.close()


@pytest.mark.real
def test_real_modelo_de_unidad(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    from dawn_tool.attrib.squads import load_texts
    from dawn_tool.attrib.unit import UnitModel
    i = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    m = UnitModel(i, load_texts(i.resolved))
    unidades = m.units()
    assert len(unidades) >= 600 and not m.errors and all(u.error is None for u in unidades)
    u = m.unit("attrib/sbps/races/chaos/chaos_marine_squad.rgd")
    assert u.race == "chaos" and u.data.unit_min == 4 and u.data.unit_max == 10
    assert [r.kind for r in u.data.requirements if r.to_build] == ["structure_name"]
    t = u.trooper
    assert t.data.hitpoints == 390 and t.data.cost["requisition"] == 47.5 and t.data.armour_type
    assert t.model in i and m.weapons(t)
    i.close()


def test_reparar_los_default_de_sonido_del_parche(pidx, tmp_path):
    # un parche con sonidos y sin los _default de su carpeta sound: en el juego, un pitido por cada sonido
    g = pidx.resolved.game_dir
    patch = PatchMod.for_index(pidx)
    base = g / "MiMod" / "Data" / "sound"
    (base / "speech").mkdir(parents=True)
    (base / "_default.rat").write_bytes(b"rat")
    (base / "_default.fda").write_bytes(b"fda")
    (base / "speech" / "_default.rat").write_bytes(b"rat-speech")
    voz = patch.data / "sound" / "speech" / "races" / "orden"
    voz.mkdir(parents=True)
    (voz / "hola.fda").write_bytes(b"fda")
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert not patch.module_outdated() and patch.needs_repair(i2)
    assert {r for r, _d in patch.missing_sound_defaults(i2)} == {
        "sound/_default.rat", "sound/_default.fda", "sound/speech/_default.rat"}
    tx = patch.plan_repair(i2).apply(backup_root=tmp_path / "resp")
    assert (patch.data / "sound" / "speech" / "_default.rat").read_bytes() == b"rat-speech"
    assert not patch.needs_repair(Index.build(resolve(g, "DawnTool_MiMod")))
    tx.undo()
    assert not (patch.data / "sound" / "_default.rat").exists()
    i2.close()
