import pytest

import synth
from dawn_tool.art.textures import check_models, explain, model_textures
from dawn_tool.formats.chunky import ChunkyFile, iter_headers
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve


def whm(*externas: str, incrustada: str | None = None) -> bytes:
    hijos = [synth.Data("SSHR", b"x", 2, name=n) for n in externas]
    if incrustada:
        hijos.append(synth.Fold("TXTR", [synth.Data("HEAD", b"\0" * 8)], name=incrustada))
    hijos.append(synth.Fold("MSGR", [synth.Fold("MSLC", [synth.Data("DATA", b"malla", 2)], name="pieza")]))
    return synth.make_chunky([synth.Data("FBIF", b"info", name="FileBurnInfo"),
                              synth.Fold("RSGM", hijos, version=3, name="modelo")])


RSH = synth.make_chunky([synth.Fold("SHRF", [], name="x")])
MOD = (
    [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
    {
        "Data/art/ebps/races/chaos/troops/marine.whm": whm(
            "art/ebps/races/chaos/texture_share/Khorne",          # existe (mayúsculas distintas)
            "art/ebps/races/chaos/texture_share/khorne",          # repetida: se cuenta una vez
            "art/ebps/races/chaos/texture_share/solo_rtx",        # existe como .rtx
            "art/ebps/races/blood_angels/texture_share/ba_banner",  # falta; hay una parecida
            incrustada="art/fx/brillo"),
        "Data/art/ebps/races/chaos/texture_share/khorne.rsh": RSH,
        "Data/art/ebps/races/chaos/texture_share/solo_rtx.rtx": RSH,
        "Data/art/ebps/races/space_marines/texture_share/ba_banner.rsh": RSH,
        "Data/art/ebps/roto.whm": b"no es chunky",
    },
)


@pytest.fixture
def idx(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    i = Index.build(resolve(g, "MiMod"))
    yield i
    i.close()


def test_iter_headers_igual_que_parse():
    data = whm("a/b", "c/d", incrustada="e/f")
    hs = list(iter_headers(data))
    walk = [(p, c.name) for p, c in ChunkyFile.parse(data).walk()]
    assert [("/".join(h.path), h.name) for h in hs] == walk
    sshr = [h for h in hs if h.path == ("RSGM", "SSHR")]
    assert [h.name for h in sshr] == ["a/b", "c/d"] and data[sshr[0].offset:sshr[0].offset + 1] == b"x"


def test_texturas_de_un_modelo(idx):
    refs = model_textures(idx, "art/ebps/races/chaos/troops/marine.whm")
    por = {r.expected: r for r in refs}
    ok = por["art/ebps/races/chaos/texture_share/khorne.rsh"]
    assert ok.status == "ok" and ok.found_in == "MiMod › Data" and not ok.problem
    rtx = por["art/ebps/races/chaos/texture_share/solo_rtx.rsh"]
    assert rtx.status == "otra_extension" and rtx.alternatives == ("art/ebps/races/chaos/texture_share/solo_rtx.rtx",)
    falta = por["art/ebps/races/blood_angels/texture_share/ba_banner.rsh"]
    assert falta.status == "falta" and falta.problem
    assert "art/ebps/races/space_marines/texture_share/ba_banner.rsh" in falta.alternatives
    inc = [r for r in refs if r.kind == "incrustada"]
    assert len(inc) == 1 and inc[0].status == "incrustada"
    assert len(refs) == 4  # la repetida no se cuenta dos veces
    assert "space_marines" in explain(falta) and ".rsh" in explain(rtx)


def test_revisar_todo(idx):
    avance = []
    del_mod = ["art/ebps/races/chaos/troops/marine.whm", "art/ebps/roto.whm"]  # make_game trae modelos falsos
    assert set(del_mod) <= set(idx.under("art", ".whm"))
    rep = check_models(idx, del_mod, progress=lambda t, a, b: avance.append((a, b)))
    assert rep.models == 2 and [m for m, _ in rep.errors] == ["art/ebps/roto.whm"]
    assert {r.expected for r in rep.problems} == {"art/ebps/races/chaos/texture_share/solo_rtx.rsh",
                                                  "art/ebps/races/blood_angels/texture_share/ba_banner.rsh"}
    assert avance[-1] == (2, 2)


@pytest.mark.real
def test_real_texturas(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    i = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    refs = model_textures(i, "art/ebps/races/chaos/troops/chaos_lieutenant.whm")
    assert refs and all(r.status in ("ok", "incrustada") for r in refs)
    i.close()
