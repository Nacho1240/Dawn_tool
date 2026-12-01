"""Color de equipo (.wtp, .teamcolour), texturas .rtx y miniaturas (M3)."""

import os
import struct

import pytest

np = pytest.importorskip("numpy", reason="numpy no instalado (extra gui)")

import synth  # noqa: E402
from dawn_tool.art.teamcolour import apply, parse_teamcolour, read_wtp, schemes  # noqa: E402

TC = """LocalInfo =
{
	associated_race = "chaos_marine_race",
	badge_name = "chaos_marine_race/BlackLegion",
	banner_name = "chaos_marine_race/BlackLegion",
}
UnitCustomization =
{
	pattern_name = "default",
	Eyes = { b = 30, g = 0, r = 200, },
	Primary = { b = 0, g = 0, r = 255, },
	Trim = { b = 69, g = 155, r = 208, },
}
"""


def wtp_bytes(w=4, h=2, capas=None, bgra=None, badge=True) -> bytes:
    capas = capas or {0: [255] * 4 + [0] * 4, 5: [255] * 8}
    hijos = [synth.Data("INFO", struct.pack("<2I", w, h))]
    for n, m in capas.items():
        hijos.append(synth.Data("PTLD", struct.pack("<2I", n, w * h) + bytes(m)))
    bgra = bgra if bgra is not None else bytes([100, 150, 200, 255] * (w * h))  # B, G, R, A
    hijos.append(synth.Fold("IMAG", [synth.Data("ATTR", struct.pack("<4I", 0, w, h, 1), 2),
                                     synth.Data("DATA", bgra, 2)]))
    if badge:
        hijos.append(synth.Data("PTBD", struct.pack("<4f", 1, 2, 3, 4)))
    return synth.make_chunky([synth.Fold("TPAT", hijos, version=3, name="default")])


def test_teamcolour():
    tc = parse_teamcolour(TC, "blacklegion")
    assert tc.colours == {"Primary": (255, 0, 0), "Trim": (208, 155, 69), "Eyes": (200, 0, 30)}
    assert tc.race == "chaos_marine_race" and tc.badge == "chaos_marine_race/BlackLegion"


def test_leer_wtp_y_aplicar():
    w = read_wtp(wtp_bytes())
    assert (w.width, w.height, sorted(w.masks)) == (4, 2, [0, 5])
    assert w.image.shape == (2, 4, 4) and tuple(w.image[0, 0]) == (200, 150, 100, 255)  # BGRA → RGBA
    assert w.badge == (1.0, 2.0, 3.0, 4.0) and w.banner is None
    out = apply(w, parse_teamcolour(TC))
    gris = (200 + 150 + 100) / 3 / 255
    assert tuple(out[0, 0, :3]) == (min(255, round(gris * 2 * 255)), 0, 0)   # fila 1: máscara primaria
    assert tuple(out[1, 0]) == (200, 150, 100, 255)                         # fila 2: sin máscara, igual


def test_wtp_dañado():
    from dawn_tool.errors import FormatError
    malo = synth.make_chunky([synth.Fold("TPAT", [synth.Data("INFO", struct.pack("<2I", 4, 2)),
                                                  synth.Data("PTLD", struct.pack("<2I", 0, 99) + b"x")])])  # cortada
    with pytest.raises(FormatError):
        read_wtp(malo)
    with pytest.raises(FormatError):
        read_wtp(synth.make_chunky([synth.Fold("XXXX", [])]))
    # capa cuadrada de otro tamaño (caso real): se escala y se anota
    raro = synth.make_chunky([synth.Fold("TPAT", [synth.Data("INFO", struct.pack("<2I", 2, 2)),
                                                  synth.Data("PTLD", struct.pack("<2I", 5, 16) + bytes(range(16)))])])
    w = read_wtp(raro)
    assert w.masks[5].shape == (2, 2) and w.masks[5].tolist() == [[0, 2], [8, 10]] and w.notes


def _txtr(nombre: str) -> bytes:
    # 4×4 DXT1 (8 bytes): color0 = rojo puro, todos los índices a color0
    bloque = struct.pack("<2HI", 0xF800, 0x0000, 0)
    return synth.make_chunky([synth.Fold("TXTR", [
        synth.Data("HEAD", b"\0" * 8),
        synth.Fold("IMAG", [synth.Data("ATTR", struct.pack("<4I", 8, 4, 4, 1), 2), synth.Data("DATA", bloque, 2)])],
        name=nombre)])


def test_rtx_y_color_en_el_modelo(tmp_path):
    from dawn_tool.art.model import Model, Part, apply_team_colour
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    mod = ([("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
           {"Data/art/ebps/races/chaos/texture_share/marine_default_0.rtx": _txtr("marine"),
            "Data/art/ebps/races/chaos/texture_share/marine_default.wtp": wtp_bytes(4, 4, {0: [255] * 16},
                                                                                     badge=False),
            "Data/art/team_colours/chaos_marine_race/negro.teamcolour": TC.encode()})
    g = synth.make_game(tmp_path / "j", extra_modules={"MiMod": mod})
    idx = Index.build(resolve(g, "MiMod"))
    from dawn_tool.art.dxt import decode
    from dawn_tool.formats.rsh import read_texture
    img = decode(read_texture(idx.read("art/ebps/races/chaos/texture_share/marine_default_0.rtx")))
    assert tuple(img[0, 0]) == (255, 0, 0, 255)
    assert schemes(idx, "chaos_marine_race") == ["art/team_colours/chaos_marine_race/negro.teamcolour"]
    base = np.zeros((4, 4, 4), np.uint8)
    p = Part("pieza", "x", np.zeros((3, 3), np.float32), np.zeros((3, 2), np.float32),
             np.array([[0, 1, 2]], np.uint32), base, "x.rsh",
             "art/ebps/races/chaos/texture_share/marine_default.wtp", base)
    m = Model("m.whm", [p])
    assert apply_team_colour(m, idx, parse_teamcolour(TC)) == 1 and p.image[0, 0, 0] > 0
    assert apply_team_colour(m, idx, None) == 1 and p.image is base
    idx.close()


def test_miniaturas():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dawn_tool.art.model import Model, Part
    from dawn_tool.gui.thumbnail import render_image, render_model
    img = np.full((8, 8, 4), (255, 0, 0, 255), np.uint8)
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32)
    p = Part("p", "t", pos, np.array([[0, 0], [1, 0], [0, 1]], np.float32), np.array([[0, 1, 2]], np.uint32),
             img, "t.rsh")
    q = render_model(Model("m", [p]), 64)
    assert q.width() == 64
    colores = {q.pixelColor(x, y).red() for x in range(64) for y in range(64)}
    assert max(colores) > 100  # el triángulo rojo se dibujó
    assert render_image(img, 32).width() == 32


@pytest.mark.real
def test_real_color_de_equipo(game_dir):
    if not (game_dir / "DOW3G_Data_DC.module").is_file():
        pytest.skip("no está instalado 3rd Generation")
    from dawn_tool.art.model import apply_team_colour, load_model
    from dawn_tool.index.indexer import Index
    from dawn_tool.index.resolver import resolve
    idx = Index.build(resolve(game_dir, "DOW3G_Data_DC"))
    m = load_model(idx, "art/ebps/races/chaos/troops/hh_chaos_space_marine.whm")
    assert any(p.wtp for p in m.parts) and not m.warnings
    tc = parse_teamcolour(idx.read("art/team_colours/chaos_marine_race/blacklegion.teamcolour").decode("latin-1"))
    assert apply_team_colour(m, idx, tc) > 0 and not m.warnings
    w = read_wtp(idx.read("art/ebps/races/chaos/texture_share/chaos_marine_unit_default.wtp"))
    assert sorted(w.masks) == [0, 1, 2, 3, 4, 5] and w.image is not None
    idx.close()
