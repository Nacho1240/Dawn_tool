"""Árbol tecnológico (herramienta 9)."""

import synth
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.tech import tree as T


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def _req(tipo: str, **campos) -> RgdTable:
    return _t(**{"$REF": f"requirements\\{tipo}.lua", "is_display_requirement": True}, **campos)


def _reqs(*reqs) -> RgdTable:
    t = _t(**{f"required_{i}": r for i, r in enumerate(reqs, 1)})
    t[f"required_{len(reqs) + 1}"] = _t(**{"$REF": "requirements\\required_none.lua"})
    return t


def rgd(**ext) -> bytes:
    f = RgdFile()
    for k, v in ext.items():
        f.root[k] = v
    return f.to_bytes()


def edificio(squads=(), research=(), addons=(), reqs=()):
    ext = {}
    if squads:
        ext["spawner_ext"] = _t(squad_table=_t(**{f"squad_{i:02d}": s for i, s in enumerate(squads, 1)}))
    if research:
        ext["research_ext"] = _t(research_table=_t(**{f"research_{i:02d}": s for i, s in enumerate(research, 1)}))
    if addons:
        ext["addon_ext"] = _t(addons=_t(**{f"addon_{i:02d}": s for i, s in enumerate(addons, 1)}))
    if reqs:
        ext["requirement_ext"] = _t(requirements=_reqs(*reqs))
    return rgd(**ext)


B = "ebps\\races\\orden\\structures\\"
MOD = (
    [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/racebps/orden_race.rgd": rgd(
            starting_buildings=_t(**{"$REF": "tables\\building_table.lua", "building_01": "orden_hq"}),
            starting_squads=_t(**{"$REF": "tables\\squad_table.lua", "squad_01": "orden_squad_obrero"}),
            race_path=_t(building_path="Races/Orden/Structures")),
        "Data/attrib/ebps/races/orden/structures/orden_hq.rgd": edificio(
            squads=["sbps\\races\\orden\\orden_squad_obrero.lua"], addons=["addons\\orden_hq_addon.lua"],
            research=["research\\orden_granadas.lua"]),
        "Data/attrib/ebps/races/orden/structures/orden_cuartel.rgd": edificio(
            squads=["sbps\\races\\orden\\orden_squad_marine.lua", "sbps\\races\\orden\\no_existe.lua"],
            reqs=[_req("required_structure", structure_name=B + "orden_hq.lua")]),
        # requiere algo que nadie produce: no se puede construir
        "Data/attrib/ebps/races/orden/structures/orden_templo.rgd": edificio(
            squads=["sbps\\races\\orden\\orden_squad_heroe.lua"],
            reqs=[_req("required_research", research_name="research\\orden_secreto.lua")]),
        # requisito sobre sí mismo (como el HQ del Caos): no bloquea
        "Data/attrib/ebps/races/orden/structures/orden_torre.rgd": edificio(
            reqs=[_req("required_structure", structure_name="orden_torre")]),
        "Data/attrib/sbps/races/orden/orden_squad_obrero.rgd": rgd(),
        "Data/attrib/sbps/races/orden/orden_squad_marine.rgd": rgd(squad_requirement_ext=_t(requirements=_reqs(
            _req("global_required_addon", global_addon_name="addons\\orden_hq_addon.lua"),
            _req("required_squad_cap", max_squad_cap=8.0)))),
        "Data/attrib/sbps/races/orden/orden_squad_heroe.rgd": rgd(),
        "Data/attrib/sbps/races/orden/orden_squad_marine_advance_sp.rgd": rgd(),
        "Data/attrib/sbps/races/orden/orden_squad_demonio.rgd": rgd(),
        "Data/attrib/abilities/orden_invocar.rgd": rgd(spawn=_t(squad="sbps\\races\\orden\\orden_squad_demonio.lua")),
        "Data/attrib/research/orden_granadas.rgd": rgd(requirements=_reqs(
            _req("required_structure_either", structure_name_either=B + "orden_cuartel.lua",
                 structure_name_or=B + "orden_templo.lua"))),
        "Data/attrib/research/orden_secreto.rgd": rgd(),
        "Data/attrib/addons/orden_hq_addon.rgd": rgd(requirements=_reqs(
            _req("required_research", research_name="research\\orden_granadas.lua", research_must_not_be_complete=True),
        )),
    },
)


def _arbol(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    return T.build(Index.build(resolve(g, "MiMod")))


def test_estructura(tmp_path):
    tr = _arbol(tmp_path)
    hq = tr.nodes["attrib/ebps/races/orden/structures/orden_hq.rgd"]
    assert hq.kind == T.EDIFICIO and hq.race == "orden"
    assert set(hq.produces) == {"attrib/sbps/races/orden/orden_squad_obrero.rgd", "attrib/addons/orden_hq_addon.rgd",
                                "attrib/research/orden_granadas.rgd"}
    assert tr.nodes["attrib/research/orden_granadas.rgd"].race == "orden"      # la del edificio que la produce
    cuartel = tr.nodes["attrib/ebps/races/orden/structures/orden_cuartel.rgd"]
    assert cuartel.broken_refs == ["sbps\\races\\orden\\no_existe.lua"]
    [r] = cuartel.requires
    assert r.kind == "required_structure" and r.targets == [hq.path] and r.display
    marine = tr.nodes["attrib/sbps/races/orden/orden_squad_marine.rgd"]
    assert [x.kind for x in marine.requires] == ["global_required_addon", "required_squad_cap"]
    assert not marine.requires[1].links and marine.requires[1].values == {"max_squad_cap": 8.0}
    assert set(tr.races["orden"]["starting"]) == {hq.path, "attrib/sbps/races/orden/orden_squad_obrero.rgd"}
    assert tr.nodes["attrib/sbps/races/orden/orden_squad_demonio.rgd"].summoned_by == [
        "attrib/abilities/orden_invocar.rgd"]


def test_que_se_puede_conseguir(tmp_path):
    tr = _arbol(tmp_path)
    ok, malos = tr.reachable("orden")
    assert {"attrib/sbps/races/orden/orden_squad_marine.rgd", "attrib/ebps/races/orden/structures/orden_torre.rgd",
            "attrib/research/orden_granadas.rgd", "attrib/addons/orden_hq_addon.rgd"} <= ok
    por = {tr.nodes[m.path].stem: m for m in malos}
    assert set(por) == {"orden_templo", "orden_squad_heroe", "orden_squad_marine_advance_sp", "orden_squad_demonio",
                        "orden_secreto"}
    assert por["orden_templo"].category == T.ERROR and "orden_secreto" in por["orden_templo"].reason
    assert por["orden_squad_heroe"].category == T.ERROR and "Lo producen" in por["orden_squad_heroe"].reason
    assert por["orden_secreto"].category == T.SIN_USO and por["orden_secreto"].reason.startswith("Ningún edificio")
    assert por["orden_squad_marine_advance_sp"].category == T.CAMPANA
    assert por["orden_squad_demonio"].category == T.INVOCADA and "orden_invocar" in por["orden_squad_demonio"].reason


def test_consola_arbol(tmp_path, monkeypatch, capsys):
    from dawn_tool import cli, config
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    assert cli.main(["arbol", "orden"]) == 1
    out = capsys.readouterr().out
    assert "2 no, 3 de campaña, invocadas o sin usar" in out and "orden_templo" in out
