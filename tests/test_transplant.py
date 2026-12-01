"""Clonado y trasplante (etapa 9): árbol de dependencias y comparación con el destino."""

import synth
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.texts.catalog import TextCatalog
from dawn_tool.transplant import analysis as A
from dawn_tool.transplant import deps as D


def _t(**kw) -> RgdTable:
    t = RgdTable()
    for k, v in kw.items():
        t[k] = v
    return t


def rgd(**ext) -> bytes:
    f = RgdFile()
    for k, v in ext.items():
        f.root[k] = v
    return f.to_bytes()


def _mod(name, files, req=("DXP2",)):
    keys = [("UIName", name), ("Playable", "1"), ("ModFolder", name), ("DataFolder.1", "Data")]
    keys += [(f"RequiredMod.{i}", r) for i, r in enumerate(req, 1)]
    return keys, {(k if k.startswith("Locale/") else f"Data/{k}"): v for k, v in files.items()}


SQUAD = "attrib/sbps/races/orden/orden_squad_x.rgd"
HQ = "attrib/ebps/races/orden/structures/orden_hq.rgd"
MODELO = synth.make_chunky([synth.Fold("RSGM", [synth.Data("SSHR", b"x", 2, name="Art/EBPs/Races/Orden/Tex/x_tex")],
                                       version=3, name="modelo")])

ORIGEN = {
    SQUAD: rgd(
        squad_loadout_ext=_t(trooper_base=_t(type="ebps\\races\\orden\\troops\\orden_x.lua")),
        squad_ui_ext=_t(ui_info=_t(screen_name_id="$100", help_text_id="$0", icon_name="orden_icons/x_icon")),
        squad_formation_ext=_t(idle_formation="formations\\block.lua"),
        squad_requirement_ext=_t(requirements=_t(required_1=_t(**{
            "$REF": "requirements\\required_structure.lua",
            "structure_name": "ebps\\races\\orden\\structures\\orden_hq.lua"})))),
    "attrib/ebps/races/orden/troops/orden_x.rgd": rgd(
        entity_blueprint_ext=_t(**{"$REF": "ebpextensions\\entity_blueprint_ext.lua",
                                   "animator": "Races/Orden/Troops/x"}),
        combat_ext=_t(hardpoints=_t(hardpoint_01=_t(weapon_table=_t(weapon_01=_t(
            weapon="weapon\\orden_rifle.lua"))))),
        ability_ext=_t(abilities=_t(ability_01="abilities\\orden_grito.lua")),
        event_manager_ext=_t(event_01=_t(event_name="unit_impact_events\\orden_hit")),
        ui_ext=_t(screen_name_id="$100")),
    "attrib/weapon/orden_rifle.rgd": rgd(fired_projectile="orden_bala", ui_info=_t(screen_name_id="$101")),
    "attrib/ebps/races/orden/projectiles/orden_bala.rgd": rgd(),
    "attrib/abilities/orden_grito.rgd": rgd(speech_directory="Speech/Races/Orden/Grito",
                                            child_ability_name="no_existe", ui_info=_t(screen_name_id="$102")),
    "art/ebps/races/orden/troops/x.whm": MODELO,
    "art/ebps/races/orden/troops/x.whe": b"Relic Chunky....orden_fx\\muzzleDATAEVNT....",
    "art/ebps/races/orden/tex/x_tex.rsh": b"rsh",
    "art/ebps/races/orden/tex/x_tex.wtp": b"wtp",
    "art/fx/orden_fx/muzzle.lua": b"Texture = 'Data:Art/FX/orden_fx/humo.dds'",
    "art/fx/orden_fx/humo.dds": b"dds",
    "art/events/unit_impact_events/orden_hit.events": b"Relic Chunky..races\\orden\\hit..",
    "sound/races/orden/hit.rat": b"rat",
    "art/ui/ingame/orden_icons/x_icon.tga": b"tga",
    "art/ui/ingame/orden_icons/x_icon__orden_rifle.tga": b"tga",
    "art/ui/ingame/orden_icons/otro_icon.tga": b"tga",
    "art/ui/ingame_disabled/orden_icons/x_icon.tga": b"tga-gris",
    "sound/speech/races/orden/grito/a.fda": b"fda",
    "sound/speech/races/orden/grito/a.con": b"con",
    "sound/_default.rat": b"rat-origen",
    "sound/speech/_default.rat": b"rat-speech-origen",
    HQ: rgd(spawner_ext=_t(squad_table=_t(squad_01="sbps\\races\\orden\\orden_squad_x.lua",
                                         squad_02="sbps\\races\\orden\\no_existe.lua"))),
    "Locale/Spanish/Origen.ucs": synth.make_ucs([(100, "Escuadra X"), (101, "Rifle"), (102, "Grito")]),
}
DESTINO = {
    "attrib/weapon/orden_rifle.rgd": rgd(ui_info=_t(screen_name_id="$7")),            # otro rifle: choca
    "art/events/unit_impact_events/orden_hit.events": ORIGEN["art/events/unit_impact_events/orden_hit.events"],
    "Locale/Spanish/Destino.ucs": synth.make_ucs([(100, "Otra cosa"), (102, "Grito")]),
    "sound/_default.rat": b"rat-destino",
    "sound/_default.fda": b"fda-destino",
}


def _juego(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"Origen": _mod("Origen", ORIGEN),
                                                           "Destino": _mod("Destino", DESTINO)})
    # la formación viene del juego base
    f = g / "DXP2" / "Data" / "attrib" / "formations"
    f.mkdir(parents=True)
    (f / "block.rgd").write_bytes(rgd())
    return g


def test_arbol_de_dependencias_de_un_squad(tmp_path):
    g = _juego(tmp_path)
    idx = Index.build(resolve(g, "Origen"))
    tree = D.build(idx, [SQUAD])
    assert set(tree.files) == {
        SQUAD, "attrib/ebps/races/orden/troops/orden_x.rgd", "attrib/formations/block.rgd",
        "attrib/weapon/orden_rifle.rgd", "attrib/ebps/races/orden/projectiles/orden_bala.rgd",
        "attrib/abilities/orden_grito.rgd",
        "art/ebps/races/orden/troops/x.whm", "art/ebps/races/orden/troops/x.whe",
        "art/ebps/races/orden/tex/x_tex.rsh", "art/ebps/races/orden/tex/x_tex.wtp",
        "art/fx/orden_fx/muzzle.lua", "art/fx/orden_fx/humo.dds",
        "art/events/unit_impact_events/orden_hit.events", "sound/races/orden/hit.rat",
        "art/ui/ingame/orden_icons/x_icon.tga", "art/ui/ingame/orden_icons/x_icon__orden_rifle.tga",
        "art/ui/ingame_disabled/orden_icons/x_icon.tga",
        "sound/speech/races/orden/grito/a.fda", "sound/speech/races/orden/grito/a.con",
    }
    # el $REF de la plantilla del motor no es una dependencia; el requisito no se copia
    assert HQ not in tree.files
    assert [(r.value, r.target) for r in tree.requirements] == [
        ("ebps\\races\\orden\\structures\\orden_hq.lua", HQ)]
    assert dict(tree.texts) == {100: [SQUAD, "attrib/ebps/races/orden/troops/orden_x.rgd"],
                                101: ["attrib/weapon/orden_rifle.rgd"], 102: ["attrib/abilities/orden_grito.rgd"]}
    assert [r.value for r in tree.missing] == ["no_existe"]
    assert tree.files["art/fx/orden_fx/humo.dds"].kind == D.EFECTO
    assert tree.files["art/ebps/races/orden/tex/x_tex.rsh"].kind == D.TEXTURA
    assert tree.chain("art/fx/orden_fx/humo.dds") == [
        SQUAD, "attrib/ebps/races/orden/troops/orden_x.rgd", "art/ebps/races/orden/troops/x.whe",
        "art/fx/orden_fx/muzzle.lua", "art/fx/orden_fx/humo.dds"]
    idx.close()


def test_un_edificio_arrastra_lo_que_produce(tmp_path):
    g = _juego(tmp_path)
    idx = Index.build(resolve(g, "Origen"))
    tree = D.build(idx, [HQ])
    assert SQUAD in tree.files and "attrib/weapon/orden_rifle.rgd" in tree.files
    assert "sbps\\races\\orden\\no_existe.lua" in [r.value for r in tree.missing]
    idx.close()


def test_comparacion_con_el_destino(tmp_path):
    g = _juego(tmp_path)
    rs, rd = resolve(g, "Origen"), resolve(g, "Destino")
    src, dst = Index.build(rs), Index.build(rd)
    an = A.analyze(D.build(src, [SQUAD]), src, dst, TextCatalog.load(rs), TextCatalog.load(rd))
    st = {f.dep.path: f.status for f in an.files}
    assert st["attrib/weapon/orden_rifle.rgd"] == A.CHOCA
    assert st["art/events/unit_impact_events/orden_hit.events"] == A.IGUAL
    assert st["attrib/formations/block.rgd"] == A.DEL_JUEGO
    assert st[SQUAD] == A.FALTA
    assert len(an.to_copy) == len(an.files) - 2
    assert {x.id: x.status for x in an.texts} == {100: A.TEXTO_CHOCA, 101: A.TEXTO_FALTA, 102: A.TEXTO_IGUAL}
    [r] = an.broken_requirements
    assert r.ref.target == HQ
    s = an.summary()
    assert "1 chocan" in s and "1 son del juego" in s and "1 no existen en el destino" in s
    src.close()
    dst.close()


def test_el_requisito_que_viene_en_el_trasplante_no_esta_roto(tmp_path):
    g = _juego(tmp_path)
    src, dst = Index.build(resolve(g, "Origen")), Index.build(resolve(g, "Destino"))
    an = A.analyze(D.build(src, [SQUAD, HQ]), src, dst)
    assert an.broken_requirements == [] and an.texts == []
    src.close()
    dst.close()


# ===================================================================== fase (b) y (c): copia e integración

CUARTEL = "attrib/ebps/races/orden/structures/orden_cuartel.rgd"


def _con_parche(tmp_path, mod):
    from dawn_tool.patch import PatchMod
    destino = dict(DESTINO)
    destino[CUARTEL] = rgd(spawner_ext=_t(squad_table=_t(squad_01="sbps\\races\\orden\\otro.lua", squad_02="")))
    g = synth.make_game(tmp_path / "juego", extra_modules={"Origen": _mod("Origen", ORIGEN),
                                                           "Destino": _mod("Destino", destino)})
    f = g / "DXP2" / "Data" / "attrib" / "formations"
    f.mkdir(parents=True)
    (f / "block.rgd").write_bytes(rgd())
    PatchMod(g, mod).plan_create().apply(backup_root=tmp_path / "resp")
    return g


def test_trasplante_renombra_lo_que_choca_y_renumera_textos(tmp_path):
    from dawn_tool.patch import PatchMod
    from dawn_tool.transplant import copier as C
    g = _con_parche(tmp_path, "Destino")
    rs, rd = resolve(g, "Origen"), resolve(g, "DawnTool_Destino")
    src, dst = Index.build(rs), Index.build(rd)
    cat_d = TextCatalog.load(rd)
    an = A.analyze(D.build(src, [SQUAD]), src, dst, TextCatalog.load(rs), cat_d)
    cp = C.plan_transplant(an, src, dst, cat_d, prefix=C.default_prefix("Origen"))
    assert cp.renames == {"attrib/weapon/orden_rifle.rgd": "attrib/weapon/origen_orden_rifle.rgd"}
    assert cp.text_ids == {100: 103}
    assert {i: t for v in cp.new_texts.values() for i, t in v.items()} == {101: "Rifle", 103: "Escuadra X"}
    assert any("requisitos" in w for w in cp.warnings)
    plan = C.build_plan(cp, PatchMod.for_index(dst), cat_d, production=[(CUARTEL, SQUAD)])
    rels = {p.rel for p in plan.preview()}
    assert "Data/attrib/weapon/origen_orden_rifle.rgd" in rels and "Data/attrib/weapon/orden_rifle.rgd" not in rels
    assert "Locale/Spanish/Destino.ucs" in rels and "recetas.json" in rels and f"Data/{CUARTEL}" in rels
    plan.apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(g, "DawnTool_Destino"))
    ent = RgdFile.parse(i2.read("attrib/ebps/races/orden/troops/orden_x.rgd")).root
    assert ent["combat_ext"]["hardpoints"]["hardpoint_01"]["weapon_table"]["weapon_01"]["weapon"] == \
        "weapon\\origen_orden_rifle.lua"
    assert ent["ui_ext"]["screen_name_id"] == "$103"
    assert RgdFile.parse(i2.read("attrib/weapon/orden_rifle.rgd")).root["ui_info"]["screen_name_id"] == "$7"
    # el requisito del HQ, que el destino no tiene, se vació: sin él el juego no arrancaría
    ranura = RgdFile.parse(i2.read(SQUAD)).root["squad_requirement_ext"]["requirements"]["required_1"]
    assert ranura["$REF"] == "requirements\\required_none.lua" and "structure_name" not in ranura
    assert [x.split(": ")[0] for x in cp.dropped] == [SQUAD]
    assert RgdFile.parse(i2.read(CUARTEL)).root["spawner_ext"]["squad_table"]["squad_02"] == \
        "sbps\\races\\orden\\orden_squad_x.lua"
    # cada carpeta de sonido del parche lleva sus _default (sin ellos suena un pitido en vez de cada sonido):
    # la versión del destino y, si el destino no la tiene, la del origen
    snd = g / "DawnTool_Destino" / "Data" / "sound"
    assert (snd / "_default.rat").read_bytes() == b"rat-destino"
    assert (snd / "_default.fda").read_bytes() == b"fda-destino"
    assert (snd / "speech" / "_default.rat").read_bytes() == b"rat-speech-origen"
    assert not PatchMod.for_index(i2).needs_repair(i2)
    # el ícono gris (el botón cuando no se puede pulsar) va con el normal; sin él, un cuadro morado
    gris = g / "DawnTool_Destino" / "Data" / "art" / "ui" / "ingame_disabled" / "orden_icons" / "x_icon.tga"
    assert gris.read_bytes() == b"tga-gris"
    # un parche anterior sin el ícono gris: «Reparar el parche» lo trae del mod de origen (recetas «traer»)
    gris.unlink()
    i2.close()
    i2 = Index.build(resolve(g, "DawnTool_Destino"))
    patch = PatchMod.for_index(i2)
    assert [r for r, _d in patch.missing_disabled_icons(i2)] == ["art/ui/ingame_disabled/orden_icons/x_icon.tga"]
    patch.plan_repair(i2).apply(backup_root=tmp_path / "resp")
    assert gris.read_bytes() == b"tga-gris"
    cat2 = TextCatalog.load(resolve(g, "DawnTool_Destino"))
    assert cat2.text(103)[0] == "Escuadra X" and cat2.text(101)[0] == "Rifle" and cat2.text(100)[0] == "Otra cosa"
    for i in (src, dst, i2):
        i.close()


def test_trasplante_con_los_textos_del_destino(tmp_path):
    from dawn_tool.transplant import copier as C
    g = _con_parche(tmp_path, "Destino")
    rs, rd = resolve(g, "Origen"), resolve(g, "DawnTool_Destino")
    src, dst = Index.build(rs), Index.build(rd)
    cat_d = TextCatalog.load(rd)
    an = A.analyze(D.build(src, [SQUAD]), src, dst, TextCatalog.load(rs), cat_d)
    cp = C.plan_transplant(an, src, dst, cat_d, prefix="x", texts="destino")
    assert cp.text_ids == {} and {i for v in cp.new_texts.values() for i in v} == {101}
    src.close()
    dst.close()


def test_clonar_un_squad_con_sus_entidades_y_nombre_nuevo(tmp_path):
    from dawn_tool.patch import PatchMod, RecipeBook, plan_reapply
    from dawn_tool.transplant import copier as C
    g = _con_parche(tmp_path, "Origen")
    r = resolve(g, "DawnTool_Origen")
    idx, cat = Index.build(r), TextCatalog.load(r)
    cp = C.plan_clone(idx, SQUAD, "orden_squad_x_elite", display="Escuadra Élite", cat=cat)
    nueva_ent = "attrib/ebps/races/orden/troops/orden_x_elite.rgd"
    assert cp.renames == {SQUAD: "attrib/sbps/races/orden/orden_squad_x_elite.rgd",
                          "attrib/ebps/races/orden/troops/orden_x.rgd": nueva_ent}
    patch = PatchMod.for_index(idx)
    C.build_plan(cp, patch, cat, production=[(HQ, cp.renames[SQUAD])]).apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(g, "DawnTool_Origen"))
    sq = RgdFile.parse(i2.read("attrib/sbps/races/orden/orden_squad_x_elite.rgd")).root
    assert sq["squad_loadout_ext"]["trooper_base"]["type"] == "ebps\\races\\orden\\troops\\orden_x_elite.lua"
    assert sq["squad_ui_ext"]["ui_info"]["screen_name_id"] == "$103"
    assert RgdFile.parse(i2.read(nueva_ent)).root["ui_ext"]["screen_name_id"] == "$103"
    # el original no cambia; el HQ produce el clon en la ranura libre
    assert RgdFile.parse(i2.read(SQUAD)).root["squad_ui_ext"]["ui_info"]["screen_name_id"] == "$100"
    assert RgdFile.parse(i2.read(HQ)).root["spawner_ext"]["squad_table"]["squad_03"] == \
        "sbps\\races\\orden\\orden_squad_x_elite.lua"
    assert TextCatalog.load(resolve(g, "DawnTool_Origen")).text(103)[0] == "Escuadra Élite"
    # las recetas copiar + fijar rehacen lo mismo
    p2 = PatchMod.for_index(i2)
    rp = plan_reapply(i2, p2, RecipeBook.load(p2.recipes_path, p2.base))
    assert all(row.applied for row in rp.rows), [row.note for row in rp.rows if not row.applied]
    for i in (idx, i2):
        i.close()
