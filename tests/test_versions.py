"""Comparar versiones de un mod (herramienta 13)."""

import synth
from dawn_tool.diff import versions as v
from dawn_tool.formats.rgd import RgdFile, RgdTable
from dawn_tool.patch.recipes import Operation, RecipeBook, new_recipe

NOMBRES = {}


def _arma(mn, mx):
    r = RgdFile()
    ae, wd, ad = RgdTable(), RgdTable(), RgdTable()
    ad["min_damage"] = float(mn)
    ad["max_damage"] = float(mx)
    wd["armour_damage"] = ad
    ae["weapon_damage"] = wd
    r.root["area_effect"] = ae
    return r.to_bytes()


def _escribir(root, files):
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def _label(h):
    from dawn_tool.formats.rgd_hash import name_hash
    if not NOMBRES:
        for n in ("area_effect", "weapon_damage", "armour_damage", "min_damage", "max_damage"):
            NOMBRES[name_hash(n)] = n
    return NOMBRES.get(h, f"0x{h:08x}")


def test_comparar_dos_versiones(tmp_path):
    viejo, nuevo = tmp_path / "3.2.4", tmp_path / "3.2.5"
    _escribir(viejo, {
        "Data/attrib/weapon/bolter.rgd": _arma(10, 20),
        "Data/attrib/weapon/igual.rgd": _arma(1, 2),
        "Data/attrib/weapon/quitada.rgd": _arma(1, 1),
        "Data/art/grande.whm": b"x" * 100,
        "Locale/English/Mod.ucs": synth.make_ucs([(1, "Marine"), (2, "Bolter"), (3, "Old")]),
    })
    _escribir(nuevo, {
        "Data/attrib/weapon/bolter.rgd": _arma(12, 20),
        "Data/attrib/weapon/igual.rgd": _arma(1, 2),
        "Data/attrib/weapon/nueva.rgd": _arma(5, 5),
        "Data/art/grande.whm": b"y" * 150,
        "Locale/English/Mod.ucs": synth.make_ucs([(1, "Marine"), (2, "Heavy bolter"), (4, "New")]),
    })
    d = v.compare(viejo, nuevo, label=_label)
    kinds = {f.rel: f.kind for f in d.files}
    assert kinds == {"data/attrib/weapon/bolter.rgd": v.CAMBIADO, "data/attrib/weapon/quitada.rgd": v.BORRADO,
                     "data/attrib/weapon/nueva.rgd": v.NUEVO, "data/art/grande.whm": v.CAMBIADO,
                     "locale/english/mod.ucs": v.CAMBIADO}
    assert next(f for f in d.files if f.rel.endswith(".whm")).by_size_only
    [c] = d.fields["data/attrib/weapon/bolter.rgd"]
    assert (c.field, c.old, c.new) == ("area_effect/weapon_damage/armour_damage/min_damage", 10.0, 12.0)
    assert len(d.fields["data/attrib/weapon/nueva.rgd"]) == 2 and d.fields["data/attrib/weapon/quitada.rgd"]
    assert {(t.id, t.old, t.new) for t in d.texts} == {(2, "Bolter", "Heavy bolter"), (3, "Old", None),
                                                       (4, None, "New")}
    assert "1 archivos nuevos, 1 borrados y 3 cambiados" in d.summary()

    users = {"attrib/weapon/bolter.rgd": ["attrib/ebps/marine.rgd", "attrib/ebps/sargento.rgd"]}
    afectadas = {a.unit: a.reasons for a in v.affected_units(d, users)}
    assert afectadas == {"attrib/ebps/marine.rgd": ["arma bolter.rgd: cambiado, 1 campos"],
                         "attrib/ebps/sargento.rgd": ["arma bolter.rgd: cambiado, 1 campos"]}

    campo = "area_effect/weapon_damage/armour_damage/min_damage"
    book = RecipeBook("Mod").with_recipe(new_recipe("Daño +50 %", "editor de daño", [
        Operation("attrib/weapon/bolter.rgd", "multiplicar", campo, 1.5, 10.0, 15.0),
        Operation("attrib/weapon/igual.rgd", "multiplicar", campo, 1.5, 1.0, 1.5)]))
    [op] = v.affected_recipes(d, book)
    assert (op.archivo, op.old, op.new) == ("attrib/weapon/bolter.rgd", 10.0, 12.0)


def test_rgd_danado_no_corta(tmp_path):
    viejo, nuevo = tmp_path / "a", tmp_path / "b"
    _escribir(viejo, {"Data/attrib/x.rgd": b"basura"})
    _escribir(nuevo, {"Data/attrib/x.rgd": b"otra basura"})
    d = v.compare(viejo, nuevo)
    assert "data/attrib/x.rgd" in d.errors and d.by_kind(v.CAMBIADO)


def test_consola_comparar(tmp_path, capsys):
    from dawn_tool import cli
    viejo, nuevo = tmp_path / "a", tmp_path / "b"
    _escribir(viejo, {"Data/attrib/weapon/bolter.rgd": _arma(10, 20)})
    _escribir(nuevo, {"Data/attrib/weapon/bolter.rgd": _arma(12, 20), "Data/attrib/weapon/nueva.rgd": _arma(1, 1)})
    assert cli.main(["comparar", str(viejo), str(nuevo), "--sin-mod"]) == 0
    out = capsys.readouterr().out
    assert "1 archivos nuevos, 0 borrados y 1 cambiados" in out and "10.0 -> 12.0" in out
