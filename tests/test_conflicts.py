"""Detector de conflictos entre mods (herramienta 10)."""

import synth
from dawn_tool.diff import conflicts as c
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from test_versions import _arma, _label


def _mod(name, files, req=("DXP2",)):
    keys = [("UIName", name), ("Playable", "1"), ("ModFolder", name), ("DataFolder.1", "Data")]
    keys += [(f"RequiredMod.{i}", r) for i, r in enumerate(req, 1)]
    return keys, {f"Data/{k}": v for k, v in files.items()}


def test_conflictos_entre_dos_mods(tmp_path):
    comun = _mod("Recursos", {"art/compartido.whm": b"whm"})
    a = _mod("ModA", {
        "attrib/weapon/bolter.rgd": _arma(12, 20),      # cambia el mínimo
        "attrib/weapon/plasma.rgd": _arma(50, 60),      # los dos cambian el mínimo, distinto
        "attrib/weapon/igual.rgd": _arma(1, 1),
        "art/modelo.whm": b"A",
        "attrib/weapon/solo_a.rgd": _arma(1, 1),
    }, req=("Recursos", "DXP2"))
    b = _mod("ModB", {
        "attrib/weapon/bolter.rgd": _arma(10, 25),      # cambia el máximo: se pueden juntar
        "attrib/weapon/plasma.rgd": _arma(40, 30),
        "attrib/weapon/igual.rgd": _arma(1, 1),
        "art/modelo.whm": b"B",
    }, req=("Recursos", "DXP2"))
    g = synth.make_game(tmp_path / "juego", extra_modules={"Recursos": comun, "ModA": a, "ModB": b})
    # versión del juego base de bolter y plasma, como DATA suelta de DXP2
    (g / "DXP2" / "Data" / "attrib" / "weapon").mkdir(parents=True, exist_ok=True)
    (g / "DXP2" / "Data" / "attrib" / "weapon" / "bolter.rgd").write_bytes(_arma(10, 20))
    (g / "DXP2" / "Data" / "attrib" / "weapon" / "plasma.rgd").write_bytes(_arma(30, 30))
    ia, ib = Index.build(resolve(g, "ModA")), Index.build(resolve(g, "ModB"))
    rep = c.detect(ia, ib, label=_label)
    kinds = {f.path: f.kind for f in rep.files}
    assert kinds == {"attrib/weapon/bolter.rgd": c.RGD, "attrib/weapon/plasma.rgd": c.RGD,
                     "art/modelo.whm": c.OTRO}
    assert rep.identical == 2          # igual.rgd y el modelo del módulo compartido
    assert rep.only_a == 1 and rep.only_b == 0
    bolter = next(f for f in rep.files if f.path.endswith("bolter.rgd"))
    assert {(x.field.split("/")[-1], x.kind) for x in bolter.fields} == {("min_damage", "solo A"),
                                                                        ("max_damage", "solo B")}
    assert bolter.conflicts == []
    plasma = next(f for f in rep.files if f.path.endswith("plasma.rgd"))
    [x] = plasma.conflicts
    assert (x.field.split("/")[-1], x.base, x.a, x.b) == ("min_damage", 30.0, 50.0, 40.0)
    assert {f.path for f in rep.real_conflicts} == {"attrib/weapon/plasma.rgd", "art/modelo.whm"}
    assert "2 iguales" in rep.summary() and "1 se pueden juntar" in rep.summary()
    ia.close()
    ib.close()


def test_ancestro_comun_es_el_modulo_compartido(tmp_path):
    # A requiere a B (como el mod de parches): lo que A cambia es «solo A», no un conflicto
    b = _mod("ModB", {"attrib/weapon/propia.rgd": _arma(10, 20)})
    a = _mod("ModA", {"attrib/weapon/propia.rgd": _arma(15, 20)}, req=("ModB", "DXP2"))
    g = synth.make_game(tmp_path / "juego", extra_modules={"ModB": b, "ModA": a})
    rep = c.detect(Index.build(resolve(g, "ModA")), Index.build(resolve(g, "ModB")), label=_label)
    [f] = rep.files
    [x] = f.fields
    assert (x.kind, x.base, x.a, x.b) == ("solo A", 10.0, 15.0, 10.0) and rep.real_conflicts == []


def test_consola_conflictos(tmp_path, monkeypatch, capsys):
    from dawn_tool import cli, config
    b = _mod("ModB", {"attrib/weapon/w.rgd": _arma(10, 20)})
    a = _mod("ModA", {"attrib/weapon/w.rgd": _arma(15, 20)})
    g = synth.make_game(tmp_path / "juego", extra_modules={"ModB": b, "ModA": a})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "ModA")
    assert cli.main(["conflictos", "ModB"]) == 1      # sin ancestro común: los dos cambian el mínimo
    out = capsys.readouterr().out
    assert "1 tienen 1 campos en conflicto" in out and "A 15.0, B 10.0" in out
