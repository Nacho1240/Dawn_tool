"""Escritor de SGA y empaquetador (herramienta 8)."""

import os
import shutil
from pathlib import Path

import pytest

import synth
from dawn_tool.errors import DawnToolError
from dawn_tool.formats.module import ModuleFile
from dawn_tool.formats.sga import STORE, SgaArchive
from dawn_tool.formats.sga_writer import SgaInput, write_sga
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.pack import packager as pk


def _inputs(files):
    return [SgaInput(p, (lambda d=d: d), 1700000000) for p, d in files.items()]


def test_escribir_y_leer_sga(tmp_path):
    files = {
        "attrib/weapon/Bolter.rgd": b"x" * 5000,           # grande: zlib 16
        "attrib/weapon/plasma.rgd": b"plasma" * 100,       # chico: zlib 32
        "attrib/ebps/races/chaos/marine.rgd": os.urandom(64),   # no se comprime: 0
        "raiz.txt": b"",
        "art/ebps/x.whm": b"modelo",
    }
    dest = tmp_path / "Prueba.sga"
    res = write_sga(dest, _inputs(files), name="Prueba")
    assert res["archivos"] == 5
    a = SgaArchive.open(dest)
    assert a.verify_header() and a.verify_file() and a.name == "Prueba" and a.drives == ["data"]
    for p, d in files.items():
        assert a.read(p, verify=True) == d
    st = {f.path: f.storage for f in a.files()}
    assert st["attrib/weapon/Bolter.rgd"] == 16 and st["attrib/weapon/plasma.rgd"] == 32
    assert st["attrib/ebps/races/chaos/marine.rgd"] == STORE
    assert a.preamble(a.find("attrib/weapon/plasma.rgd"))[:2] == ("plasma.rgd", 1700000000)
    a.close()
    with pytest.raises(ValueError, match="dos archivos"):
        write_sga(tmp_path / "x.sga", _inputs({"a/B.rgd": b"1", "A/b.rgd": b"2"}), name="x")
    with pytest.raises(ValueError, match="ASCII"):
        write_sga(tmp_path / "x.sga", _inputs({"a/ñ.rgd": b"1"}), name="x")
    assert not (tmp_path / "x.sga").exists() and not list(tmp_path.glob("*.dawntmp"))


@pytest.mark.real
def test_rehacer_un_sga_del_juego_da_el_mismo_indice(tmp_path):
    from dawn_tool.formats.sga import _TOC
    src = Path(os.environ["DAWN_GAME_DIR"]) / "W40k" / "W40kData.sga"
    a = SgaArchive.open(src)
    write_sga(tmp_path / "W40kData.sga", [SgaInput(f.path, (lambda f=f: a.read(f)), a.preamble(f)[1])
                                          for f in a.files()], name=a.name)
    b = SgaArchive.open(tmp_path / "W40kData.sga")
    assert b.verify_header() and b.verify_file()
    # carpetas, archivos y nombres: el mismo índice que el del juego, salvo el tipo de compresión
    h1, h2 = a._hdr, b._hdr
    t = _TOC.unpack_from(h1, 0)
    assert _TOC.unpack_from(h2, 0) == t
    assert h1[t[2]:t[4]] == h2[t[2]:t[4]]                 # tabla de carpetas idéntica
    assert h1[t[6]:] == h2[t[6]:]                         # tabla de nombres idéntica
    assert [(f.path, f.size) for f in a.files()] == [(f.path, f.size) for f in b.files()]
    a.close()
    b.close()


MOD = (
    [("UIName", "Mi Mod"), ("Description", "Prueba"), ("DllName", "WXPMod"), ("Playable", "1"),
     ("ModFolder", "MiMod"), ("ModVersion", "1.0"), ("DataFolder.1", "Data"),
     ("DataFolder.2", "Data_Whm\\%MODEL-LEVEL%"), ("ArchiveFile.1", ""), ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/weapon/propia.rgd": b"propia",
        "Data/attrib/weapon/solo_dxp2.rgd": b"dxp2",          # igual a la del juego: sobra
        "Data/attrib/weapon/vieja.rgd.bak": b"basura",
        "Data/.svn/entries": b"svn",
        "Data/sin_extension": b"?",
        "Data_Whm/High/art/x.whm": b"alto",
        "Locale/Spanish/MiMod.ucs": synth.make_ucs([(5000, "Hola")]),
    },
)


def test_empaquetar_un_mod(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    idx = Index.build(resolve(g, "MiMod"))
    pp = pk.plan_pack(idx, "MiMod")
    assert sorted(r for r, _p in pp.files) == ["attrib/weapon/propia.rgd", "attrib/weapon/solo_dxp2.rgd"]
    assert sorted(pp.junk) == [".svn/", "attrib/weapon/vieja.rgd.bak", "sin_extension"]
    assert pp.redundant == ["attrib/weapon/solo_dxp2.rgd"]
    assert pp.loose_folders == ["Data_Whm\\%MODEL-LEVEL%"] and not pp.errors
    assert [r for r, _p in pk.plan_pack(idx, "MiMod", skip_redundant=True).files] == ["attrib/weapon/propia.rgd"]
    m = ModuleFile.parse(pp.module_text.encode("utf-8"))
    assert m.archive_files == ["MiModData"] and m.data_folders == ["Data_Whm\\%MODEL-LEVEL%"]
    assert m.ui_name == "Mi Mod" and m.required_mods == ["DXP2"]

    with pytest.raises(DawnToolError, match="fuera de la carpeta del juego"):
        pk.pack(idx, pp, g / "salida")
    out = tmp_path / "paquete"
    res = pk.pack(idx, pp, out)
    assert res["archivos"] == 2 and res["textos"] == 1
    assert (out / "MiMod" / "MiModData.sga").is_file() and (out / "MiMod" / "Locale" / "Spanish" / "MiMod.ucs").is_file()
    with pytest.raises(DawnToolError, match="no está vacía"):
        pk.pack(idx, pp, out)
    idx.close()

    # el paquete instalado en otro juego: el índice lo lee desde el SGA
    g2 = synth.make_game(tmp_path / "juego2")
    shutil.copytree(out / "MiMod", g2 / "MiMod")
    shutil.copy2(out / "MiMod.module", g2 / "MiMod.module")
    i2 = Index.build(resolve(g2, "MiMod"))
    e = i2.winner("attrib/weapon/propia.rgd")
    assert e.read() == b"propia" and e.source.module == "MiMod" and "MiModData" in e.source.label
    i2.close()


def test_validar_modulo(tmp_path):
    malo = ([("UIName", "Un nombre demasiado largo para el juego, de verdad"), ("ModFolder", "Malo"),
             ("DataFolder.1", "Data"), ("RequiredMod.1", "NoExiste")], {"Data/x.rgd": b"1"})
    g = synth.make_game(tmp_path / "juego", extra_modules={"Malo": malo})
    idx = Index.build(resolve(g, "Malo"))
    textos = [i.text for i in pk.validate_module(idx, "Malo")]
    assert any("UIName" in t for t in textos) and any("NoExiste" in t for t in textos)
    pp = pk.plan_pack(idx, "Malo")
    with pytest.raises(DawnToolError, match="No se puede empaquetar"):
        pk.pack(idx, pp, tmp_path / "out")
    idx.close()


def test_consola_empaquetar(tmp_path, monkeypatch, capsys):
    from dawn_tool import cli, config
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    monkeypatch.setenv(config.ENV_GAME_DIR, str(g))
    monkeypatch.setenv(config.ENV_MOD, "MiMod")
    assert cli.main(["empaquetar", "MiMod", str(tmp_path / "out"), "--revisar"]) == 0
    assert not (tmp_path / "out").exists()
    assert cli.main(["empaquetar", "MiMod", str(tmp_path / "out"), "--sin-copias"]) == 0
    assert "1 archivos al SGA" in capsys.readouterr().out
    assert (tmp_path / "out" / "MiMod" / "MiModData.sga").is_file()


def test_instalar_y_quitar_el_modulo_de_prueba(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    idx = Index.build(resolve(g, "MiMod"))
    pp = pk.plan_pack(idx, "MiMod")
    tv = pk.test_variant(idx, pp)
    m = ModuleFile.parse(tv.module_text.encode("utf-8"))
    assert tv.module == "DTprueba_MiMod" and m.mod_folder == "DTprueba_MiMod"
    assert m.ui_name == "SGA Mi Mod" and m.archive_files == ["DTprueba_MiModData"] and m.too_long() == []
    plan, nombre = pk.plan_test_install(idx, pp, tmp_path / "trabajo")
    assert nombre == "DTprueba_MiMod"
    assert {p.rel for p in plan.preview()} == {"DTprueba_MiMod.module", "DTprueba_MiMod/DTprueba_MiModData.sga",
                                              "DTprueba_MiMod/Locale/Spanish/MiMod.ucs"}
    antes = sorted(str(p) for p in (g / "MiMod").rglob("*"))
    tx = plan.apply(backup_root=tmp_path / "resp")
    i2 = Index.build(resolve(g, "DTprueba_MiMod"))
    assert i2.winner("attrib/weapon/propia.rgd").source.label.startswith("DTprueba_MiMod")
    i2.close()
    with pytest.raises(DawnToolError, match="Ya existe"):
        pk.plan_test_install(idx, pp, tmp_path / "trabajo2")
    tx.undo()
    assert not (g / "DTprueba_MiMod.module").exists() and not (g / "DTprueba_MiMod").exists()
    assert sorted(str(p) for p in (g / "MiMod").rglob("*")) == antes      # el mod no se tocó
    idx.close()
