"""Edición masiva (M1)."""

import pytest

import synth
from dawn_tool.attrib.bulk import Filter, apply_filter, category_of, collect, plan_bulk, races
from dawn_tool.attrib.damage import weapon_damage
from dawn_tool.attrib.unit import UnitModel
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.patch import PatchMod, RecipeBook, plan_reapply
from test_attrib import arma


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def ent(armadura: str, *armas: str, hp: float = 100.0) -> bytes:
    f = RgdFile()
    f.root["health_ext"] = _t(hitpoints=hp)
    f.root["type_ext"] = _t(type_armour=_t(**{"$REF": f"type_armour\\{armadura}.lua"}))
    f.root["combat_ext"] = _t(hardpoints=_t(hardpoint_01=_t(weapon_table=_t(
        **{f"weapon_{i:02d}": _t(weapon=a) for i, a in enumerate(armas, 1)}))))
    return f.to_bytes()


MOD = (
    [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/ebps/races/tyranids/guerrero.rgd": ent("tp_infantry_heavy_med", "weapon\\tyranids_garra.lua",
                                                           "weapon\\compartida.lua", hp=300.0),
        "Data/attrib/ebps/races/tyranids/termagante.rgd": ent("tp_infantry_low", "weapon\\tyranids_escupidor.lua"),
        "Data/attrib/ebps/races/chaos/marine.rgd": ent("tp_infantry_heavy_med", "weapon\\chaos_bolter.lua",
                                                       "weapon\\compartida.lua"),
        "Data/attrib/weapon/tyranids_garra.rgd": arma(20.0, 30.0),
        "Data/attrib/weapon/tyranids_escupidor.rgd": arma(5.0, 8.0),
        "Data/attrib/weapon/chaos_bolter.rgd": arma(10.0, 12.0),
        "Data/attrib/weapon/compartida.rgd": arma(1.0, 2.0),
        "Data/attrib/weapon/tyranids_sin_uso.rgd": arma(3.0, 4.0),
    },
)


@pytest.fixture
def pidx(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    i = Index.build(resolve(g, "DawnTool_MiMod"))
    yield i
    i.close()


def test_categorias():
    assert category_of("tp_infantry_heavy_high") == "infantería pesada"
    assert category_of("tp_infantry_low") == "infantería" and category_of("tp_vehicle_med") == "vehículo"
    assert category_of("tp_building_low") == "edificio" and category_of(None) == "otro"


def test_filtros(pidx):
    m = UnitModel(pidx)
    assert races(pidx) == ["chaos", "tyranids"]
    armas = {t.name: t for t in collect(m, "arma")}
    assert armas["compartida"].races == {"chaos", "tyranids"}
    assert armas["tyranids_sin_uso"].races == {"tyranids"} and armas["tyranids_sin_uso"].users == []
    sel = apply_filter(list(armas.values()), Filter(race="tyranids", category="infantería pesada"))
    assert sorted(t.name for t in sel) == ["compartida", "tyranids_garra"]
    sel = apply_filter(list(armas.values()), Filter(stat="max_damage", minimum=5, maximum=12))
    assert sorted(t.name for t in sel) == ["chaos_bolter", "tyranids_escupidor"]
    ents = collect(m, "entidad")
    assert [t.name for t in apply_filter(ents, Filter(text="GUERRERO"))] == ["guerrero"]
    assert apply_filter(ents, Filter(text="guerrero"))[0].values["hitpoints"] == 300.0


def test_cambio_masivo_con_receta(pidx, tmp_path):
    m = UnitModel(pidx)
    f = Filter(race="tyranids", category="infantería pesada")
    sel = apply_filter(collect(m, "arma"), f)
    bp = plan_bulk(pidx, sel, ["max_damage"], percent=50, scope=f)
    assert sorted((r.path.split("/")[-1], r.before, r.after) for r in bp.rows) == [
        ("compartida.rgd", 2.0, 3.0), ("tyranids_garra.rgd", 30.0, 45.0)]
    assert any("chaos" in w for w in bp.warnings)  # la compartida también la usa el Caos
    bp.plan.apply(backup_root=tmp_path / "resp")
    g = pidx.resolved.game_dir
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i2, "attrib/weapon/tyranids_garra.rgd")["max_damage"] == 45.0
    assert weapon_damage(i2, "attrib/weapon/tyranids_garra.rgd")["min_damage"] == 20.0
    book = RecipeBook.load(PatchMod(g, "MiMod").recipes_path)
    [r] = book.recetas
    assert r.origen == "edición masiva" and "tyranids" in r.descripcion and len(r.operaciones) == 2
    assert not plan_reapply(i2, PatchMod(g, "MiMod"), book).skipped


def test_respecto_al_original_se_puede_bajar(pidx, tmp_path):
    resp = tmp_path / "resp"
    g = pidx.resolved.game_dir
    garra = "attrib/weapon/tyranids_garra.rgd"

    def sel(i):
        return [t for t in collect(UnitModel(i), "arma") if t.path == garra]

    i = pidx
    for pct in (200, 10):   # acumulado sobre el valor actual: 30 → 90 → 99
        plan_bulk(i, sel(i), ["max_damage"], percent=pct).plan.apply(backup_root=resp)
        i = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i, garra)["max_damage"] == pytest.approx(99.0)
    bp = plan_bulk(i, sel(i), ["max_damage"], percent=50, from_original=True)
    assert [(r.before, r.after) for r in bp.rows] == [(pytest.approx(99.0), 45.0)]
    bp.plan.apply(backup_root=resp)
    i = Index.build(resolve(g, "DawnTool_MiMod"))
    assert weapon_damage(i, garra)["max_damage"] == 45.0
    patch = PatchMod(g, "MiMod")
    [r] = RecipeBook.load(patch.recipes_path).recetas            # reemplazó a las dos anteriores
    assert [(o.op, o.valor, o.antes) for o in r.operaciones] == [("multiplicar", 1.5, 30.0)]
    assert not plan_reapply(i, patch, RecipeBook.load(patch.recipes_path)).skipped
    # 0 % respecto al original: el arma vuelve a la del mod y sale del parche
    plan_bulk(i, sel(i), ["max_damage"], percent=0, from_original=True).plan.apply(backup_root=resp)
    i = Index.build(resolve(g, "DawnTool_MiMod"))
    assert i.winner(garra).source.module == "MiMod" and RecipeBook.load(patch.recipes_path).recetas == []


def test_fijar_valor(pidx):
    m = UnitModel(pidx)
    sel = apply_filter(collect(m, "entidad"), Filter(race="tyranids"))
    bp = plan_bulk(pidx, sel, ["hitpoints"], value=250.0)
    assert sorted(r.after for r in bp.rows) == [250.0, 250.0]
    assert [o.op for o in bp.operations] == ["fijar", "fijar"]
    with pytest.raises(ValueError):
        plan_bulk(pidx, sel, ["hitpoints"], value=1.0, percent=5)
