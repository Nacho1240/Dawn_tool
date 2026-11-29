import os
import struct

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
np = pytest.importorskip("numpy")

import synth  # noqa: E402
from test_whm_rsh import TRI, UV, malla_bytes, rsh_bytes  # noqa: E402

from dawn_tool.art.model import checker, load_model  # noqa: E402
from dawn_tool.index.indexer import Index  # noqa: E402
from dawn_tool.index.resolver import resolve  # noqa: E402

ROJO = struct.pack("<HHI", 0xF800, 0xF800, 0)


def modelo() -> bytes:
    txtr = synth.Fold("TXTR", [synth.Data("HEAD", b"\0" * 8), synth.Fold("IMAG", [
        synth.Data("ATTR", struct.pack("<4I", 8, 4, 4, 1), 2), synth.Data("DATA", ROJO, 2)])], name="art/tex/incrustada")
    mallas = [synth.Fold("MSLC", [synth.Data("DATA", malla_bytes(TRI, UV, mats), 2)], name=n) for n, mats in (
        ("cuerpo", [("art/tex/incrustada", [0, 1, 2])]),
        ("arma", [("art/tex/externa", [1, 3, 2]), ("art/tex/no_existe", [0, 1, 2])]),
    )]
    return synth.make_chunky([synth.Fold("RSGM", [txtr, synth.Fold("MSGR", mallas)], version=3, name="m")])


@pytest.fixture
def idx(tmp_path):
    mod = ([("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
           {"Data/art/ebps/m.whm": modelo(), "Data/art/tex/externa.rsh": rsh_bytes(8, 4, 4, ROJO)})
    g = synth.make_game(tmp_path / "j", extra_modules={"MiMod": mod})
    i = Index.build(resolve(g, "MiMod"))
    yield i
    i.close()


def test_cargar_modelo(idx):
    m = load_model(idx, "art/ebps/m.whm")
    assert [(p.mesh, p.texture_source) for p in m.parts] == [
        ("cuerpo", "incrustada"), ("arma", "art/tex/externa.rsh"), ("arma", "sin textura")]
    assert m.parts[0].image.shape == (4, 4, 4) and tuple(m.parts[0].image[0, 0]) == (255, 0, 0, 255)
    assert m.parts[1].triangles.tolist() == [[1, 3, 2]] and m.parts[1].positions.shape == (4, 3)
    assert not m.parts[2].textured and m.parts[2].image.shape == checker().shape
    assert any("no_existe.rsh" in w for w in m.warnings)
    lo, hi = m.bounds()
    assert lo.tolist() == [0, 0, 0] and hi.tolist() == [1, 1, 0]


def test_dialogo_visor(idx):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    pytest.importorskip("OpenGL")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dawn_tool.gui.viewer import ViewerDialog
    d = ViewerDialog(load_model(idx, "art/ebps/m.whm"))
    assert d.lst.count() == 3
    d.lst.setCurrentRow(1)
    assert d.uv.part is d.model.parts[1]
    from PySide6.QtCore import Qt
    d.uv.resize(500, 500)
    img = d.uv.grab().toImage()
    assert img.width() == 500  # se dibuja sin fallar
    d.lst.item(2).setCheckState(Qt.CheckState.Unchecked)
    assert d.gl.visible == [True, True, False]
    d.close()
    app.processEvents()
