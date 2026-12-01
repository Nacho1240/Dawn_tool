"""Árbol tecnológico (herramienta 9)."""

import pytest

import synth
from dawn_tool.errors import DawnToolError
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


# ===================================================================== editor

def _parche(tmp_path):
    from dawn_tool.patch import PatchMod
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    idx = Index.build(resolve(g, "DawnTool_MiMod"))
    return g, idx, PatchMod.for_index(idx)


def test_editar_el_arbol_y_guardar_en_el_parche(tmp_path):
    from dawn_tool.formats.rgd import RgdFile as R
    from dawn_tool.patch import RecipeBook, plan_reapply
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _parche(tmp_path)
    tr = T.build(idx)
    s = TreeEditSession(idx, tr)
    templo = "attrib/ebps/races/orden/structures/orden_templo.rgd"
    cuartel = "attrib/ebps/races/orden/structures/orden_cuartel.rgd"
    heroe = "attrib/sbps/races/orden/orden_squad_heroe.rgd"
    granadas = "attrib/research/orden_granadas.rgd"
    # el templo pide una investigación que nadie tiene: se cambia por una que sí
    [(k, tipo, _t), *_resto] = [x for x in s.requirement_slots(templo) if x[1] != "required_none"]
    assert (k, tipo) == (1, "required_research")
    s.set_requirement_target(templo, 1, granadas)
    s.add_production(cuartel, heroe)                       # el cuartel también entrena al héroe
    marine = "attrib/sbps/races/orden/orden_squad_marine.rgd"
    s.remove_requirement(marine, 1)                        # ya no pide el addon
    s.add_requirement(marine, "required_research", granadas)   # en la primera ranura vacía
    with pytest.raises(DawnToolError, match="ya produce"):
        s.add_production(cuartel, heroe)
    plan = s.plan(patch)
    assert {p.rel for p in plan.preview()} == {
        "Data/attrib/ebps/races/orden/structures/orden_templo.rgd",
        "Data/attrib/ebps/races/orden/structures/orden_cuartel.rgd",
        "Data/attrib/sbps/races/orden/orden_squad_marine.rgd", "recetas.json"}
    plan.apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    raw = R.parse(i2.read(cuartel)).root["spawner_ext"]["squad_table"]
    assert raw["squad_03"] == "sbps\\races\\orden\\orden_squad_heroe.lua"   # tras las dos que ya tenía
    t2 = T.build(i2)
    ok, malos = t2.reachable("orden")
    assert templo in ok and heroe in ok
    reqs = t2.nodes[marine].requires
    # la ranura 1 quedó libre al quitar el addon, y ahí va el requisito nuevo
    assert [r.kind for r in reqs] == ["required_research", "required_squad_cap"]
    assert reqs[0].targets == [granadas] and not reqs[0].negated
    [receta] = RecipeBook.load(patch.recipes_path).recetas
    assert receta.origen == "árbol tecnológico"
    # quitar el requisito del addon borra su campo (el juego lee los campos aunque el $REF diga required_none)
    assert {(o.op, o.campo.split("/")[-1]) for o in receta.operaciones if o.op == "quitar"} == {
        ("quitar", "global_addon_name")}
    ranura = R.parse(i2.read(marine)).root["squad_requirement_ext"]["requirements"]["required_1"]
    assert "global_addon_name" not in ranura and ranura["research_name"] == "research\\orden_granadas.lua"
    rp = plan_reapply(i2, patch, RecipeBook.load(patch.recipes_path))
    assert not rp.skipped
    s2 = TreeEditSession(i2, t2)
    s2.remove_production(cuartel, heroe)
    assert s2.changes[0].operations[0].valor == ""
    i2.close()


def test_campos_sobrantes_en_una_ranura_vacia(tmp_path):
    # required_none con un research_name que quedó: el juego lo lee igual y no arranca
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _parche(tmp_path)
    marine = "attrib/sbps/races/orden/orden_squad_marine.rgd"
    f = RgdFile.parse(idx.read(marine))
    ranura = f.root["squad_requirement_ext"]["requirements"]["required_1"]
    ranura["$REF"] = "requirements\\required_none.lua"
    ranura["research_name"] = "orden_inexistente"
    destino = g / "DawnTool_MiMod" / "Data" / "attrib" / "sbps" / "races" / "orden"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "orden_squad_marine.rgd").write_bytes(f.to_bytes())
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    tr = T.build(i2)
    [(p, r)] = tr.fatal()
    assert p == marine and r.leftover and r.absent == ["orden_inexistente"]
    assert "el juego no arranca" in r.describe(tr.label)
    s = TreeEditSession(i2, tr)
    assert s.leftover_slots(marine) == [1]
    ch = s.remove_requirement(marine, 1)
    assert {o.op for o in ch.operations} == {"quitar"}
    limpia = s.files[marine].root["squad_requirement_ext"]["requirements"]["required_1"]
    assert "research_name" not in limpia and "global_addon_name" not in limpia
    i2.close()


def test_quitar_un_requisito_con_una_subtabla(tmp_path):
    # Una ranura con un campo que es una tabla: la receta tiene que poder guardarse
    # («Object of type RgdTable is not JSON serializable»)
    from dawn_tool.patch import RecipeBook
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _parche(tmp_path)
    marine = "attrib/sbps/races/orden/orden_squad_marine.rgd"
    f = RgdFile.parse(idx.read(marine))
    f.root["squad_requirement_ext"]["requirements"]["required_1"]["extra"] = _t(
        **{"$REF": "tables\\algo.lua", "valor": 3.0})
    destino = g / "DawnTool_MiMod" / "Data" / "attrib" / "sbps" / "races" / "orden"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "orden_squad_marine.rgd").write_bytes(f.to_bytes())
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    s = TreeEditSession(i2, T.build(i2))
    s.remove_requirement(marine, 1)
    s.plan(patch).apply(backup_root=tmp_path / "resp")
    ops = [o for r in RecipeBook.load(patch.recipes_path).recetas for o in r.operaciones if o.op == "quitar"]
    [tabla] = [o.antes for o in ops if isinstance(o.antes, dict)]
    assert tabla["$REF"] == "tables\\algo.lua" and 3.0 in tabla.values()
    i2.close()


def test_exclusiones(tmp_path):
    from dawn_tool.patch import RecipeBook, plan_reapply
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _parche(tmp_path)
    s = TreeEditSession(idx, T.build(idx))
    marine = "attrib/sbps/races/orden/orden_squad_marine.rgd"
    granadas, secreto = "attrib/research/orden_granadas.rgd", "attrib/research/orden_secreto.rgd"
    with pytest.raises(DawnToolError, match="Solo se puede excluir"):
        s.add_exclusion(marine, "attrib/sbps/races/orden/orden_squad_heroe.rgd")
    with pytest.raises(DawnToolError, match="no tiene ranuras"):
        s.add_exclusion(granadas, secreto)            # secreto no tiene tabla de requisitos
    assert s.changes == []                            # no quedó nada a medias
    [ch] = s.add_exclusion(marine, granadas, mutual=False)
    assert "se descarta si se investiga" in ch.description
    s.plan(patch).apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    t2 = T.build(i2)
    [r] = [r for r in t2.nodes[marine].requires if r.kind == "required_research"]
    assert r.negated and r.targets == [granadas] and not r.links
    assert "que NO esté completa" in r.describe(t2.label)
    p2 = patch
    assert not plan_reapply(i2, p2, RecipeBook.load(p2.recipes_path)).skipped
    i2.close()


def test_exclusion_entre_addons(tmp_path):
    from dawn_tool.tech.edit import TreeEditSession
    extra = dict(MOD[1])
    vacia = RgdTable()
    vacia["required_1"] = _t(**{"$REF": "requirements\\required_none.lua", "is_display_requirement": False})
    extra["Data/attrib/addons/orden_a.rgd"] = rgd(requirements=vacia)
    vacia2 = RgdTable()
    vacia2["required_1"] = _t(**{"$REF": "requirements\\required_none.lua", "is_display_requirement": False})
    extra["Data/attrib/addons/orden_b.rgd"] = rgd(requirements=vacia2)
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": (MOD[0], extra)})
    idx = Index.build(resolve(g, "MiMod"))
    s = TreeEditSession(idx, T.build(idx))
    a, b = "attrib/addons/orden_a.rgd", "attrib/addons/orden_b.rgd"
    cambios = s.add_exclusion(a, b)
    assert len(cambios) == 2
    ra = s.files[a].root["requirements"]["required_1"]
    assert ra["$REF"] == "requirements\\local_required_addon_exclusive.lua"
    assert ra["mutually_exclusive_with"] == "addons\\orden_b.lua"
    assert s.files[b].root["requirements"]["required_1"]["mutually_exclusive_with"] == "addons\\orden_a.lua"
    idx.close()


def test_sin_ranuras_libres_y_tipos(tmp_path):
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _parche(tmp_path)
    s = TreeEditSession(idx, T.build(idx))
    hq = "attrib/ebps/races/orden/structures/orden_hq.rgd"
    with pytest.raises(DawnToolError, match="no tiene ranuras"):
        s.add_requirement(hq, "required_research", "attrib/research/orden_secreto.rgd")   # el hq no tiene tabla
    with pytest.raises(DawnToolError, match="tiene que apuntar"):
        s.add_requirement("attrib/sbps/races/orden/orden_squad_marine.rgd", "required_structure",
                          "attrib/research/orden_secreto.rgd")
    with pytest.raises(DawnToolError, match="no tiene la tabla"):
        s.add_production("attrib/ebps/races/orden/structures/orden_torre.rgd",
                         "attrib/sbps/races/orden/orden_squad_heroe.rgd")
    with pytest.raises(DawnToolError, match="No hay cambios"):
        s.plan(patch)


def _con_botones(tmp_path, botones: dict[str, float]):
    """MOD con el cuartel produciendo squads cuyas entidades tienen esos ui_index_hint."""
    archivos, squads = dict(MOD[1]), []
    for nombre, hint in botones.items():
        archivos[f"Data/attrib/ebps/races/orden/troops/{nombre}.rgd"] = rgd(ui_ext=_t(ui_index_hint=hint))
        archivos[f"Data/attrib/sbps/races/orden/orden_squad_{nombre}.rgd"] = rgd(squad_loadout_ext=_t(
            trooper_base=_t(type=f"ebps\\races\\orden\\troops\\{nombre}.lua")))
        squads.append(f"sbps\\races\\orden\\orden_squad_{nombre}.lua")
    archivos["Data/attrib/ebps/races/orden/structures/orden_cuartel.rgd"] = edificio(squads=squads)
    from dawn_tool.patch import PatchMod
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": (MOD[0], archivos)})
    PatchMod(g, "MiMod").plan_create().apply(backup_root=tmp_path / "resp")
    idx = Index.build(resolve(g, "DawnTool_MiMod"))
    return g, idx, PatchMod.for_index(idx)


def test_agregar_a_un_edificio_busca_un_boton_libre(tmp_path):
    # Con el botón de otra unidad del edificio, una de las dos no se ve
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _con_botones(tmp_path, {"choque": 1.0, "rhino": 2.0, "chimera": 3.0, "thunder": 1.0,
                                            "propio": 7.0})
    cuartel = "attrib/ebps/races/orden/structures/orden_cuartel.rgd"
    # el cuartel no produce thunder ni propio todavía
    raw = RgdFile.parse(idx.read(cuartel))
    raw.root["spawner_ext"]["squad_table"]["squad_04"] = ""
    raw.root["spawner_ext"]["squad_table"]["squad_05"] = ""
    destino = g / "DawnTool_MiMod" / "Data" / "attrib" / "ebps" / "races" / "orden" / "structures"
    destino.mkdir(parents=True)
    (destino / "orden_cuartel.rgd").write_bytes(raw.to_bytes())
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    s = TreeEditSession(i2, T.build(i2))
    ch = s.add_production(cuartel, "attrib/sbps/races/orden/orden_squad_thunder.rgd")
    assert "botón 4" in ch.description and "el 1 ya lo usa" in ch.description
    ent = "attrib/ebps/races/orden/troops/thunder.rgd"
    assert [(o.archivo, o.campo, o.antes, o.valor) for o in ch.operations if o.archivo == ent] == [
        (ent, "ui_ext/ui_index_hint", 1.0, 4.0)]
    # con un botón propio que nadie usa, no se toca
    ch2 = s.add_production(cuartel, "attrib/sbps/races/orden/orden_squad_propio.rgd")
    assert [o.archivo for o in ch2.operations] == [cuartel] and "botón" not in ch2.description
    s.plan(patch).apply(backup_root=tmp_path / "resp")
    i3 = Index.build(resolve(g, "DawnTool_MiMod"))
    assert RgdFile.parse(i3.read(ent)).root["ui_ext"]["ui_index_hint"] == 4.0
    # las entidades que solo se leyeron no se copian al parche
    assert not (g / "DawnTool_MiMod" / "Data" / "attrib" / "ebps" / "races" / "orden" / "troops" /
                "choque.rgd").exists()
    for i in (idx, i2, i3):
        i.close()


def test_sin_botones_libres(tmp_path):
    from dawn_tool.tech.edit import BUTTONS, TreeEditSession
    botones = {f"u{k}": float(k) for k in range(1, BUTTONS + 1)}
    g, idx, patch = _con_botones(tmp_path, botones)
    archivos_extra = g / "DawnTool_MiMod" / "Data" / "attrib"
    (archivos_extra / "sbps" / "races" / "orden").mkdir(parents=True)
    (archivos_extra / "ebps" / "races" / "orden" / "troops").mkdir(parents=True)
    (archivos_extra / "ebps" / "races" / "orden" / "troops" / "extra.rgd").write_bytes(rgd(ui_ext=_t(ui_index_hint=1.0)))
    (archivos_extra / "sbps" / "races" / "orden" / "orden_squad_extra.rgd").write_bytes(rgd(squad_loadout_ext=_t(
        trooper_base=_t(type="ebps\\races\\orden\\troops\\extra.lua"))))
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    s = TreeEditSession(i2, T.build(i2))
    with pytest.raises(DawnToolError, match=f"sus {BUTTONS} botones"):
        s.add_production("attrib/ebps/races/orden/structures/orden_cuartel.rgd",
                         "attrib/sbps/races/orden/orden_squad_extra.rgd")
    assert not s.changes and not s.changed_files()
    idx.close()
    i2.close()


def test_avisa_si_la_unidad_no_parece_jugable(tmp_path):
    # Una entidad que no se mueve ni tiene armas ni transporte (pieza de una escena): crearla cerró el juego
    from dawn_tool.tech.edit import TreeEditSession
    g, idx, patch = _con_botones(tmp_path, {"decorado": 1.0, "tanque": 2.0})
    base = g / "DawnTool_MiMod" / "Data" / "attrib" / "ebps" / "races" / "orden" / "troops"
    base.mkdir(parents=True)
    (base / "tanque.rgd").write_bytes(rgd(ui_ext=_t(ui_index_hint=2.0), moving_ext=_t(speed_max=0.0),
                                          combat_ext=_t(hardpoints=_t())))
    (base / "decorado.rgd").write_bytes(rgd(ui_ext=_t(ui_index_hint=1.0), moving_ext=_t(speed_max=0.0)))
    i2 = Index.build(resolve(g, "DawnTool_MiMod"))
    s = TreeEditSession(i2, T.build(i2))
    [motivo] = s.playability_warnings("attrib/sbps/races/orden/orden_squad_decorado.rgd")
    assert "no se mueve" in motivo and "combat_ext" in motivo
    assert s.playability_warnings("attrib/sbps/races/orden/orden_squad_tanque.rgd") == []   # tiene armas
    assert s.playability_warnings("attrib/research/orden_secreto.rgd") == []                # no es un squad
    idx.close()
    i2.close()
