import struct

import pytest

import synth
from dawn_tool.errors import FormatError
from dawn_tool.formats.rsh import read_texture
from dawn_tool.formats.whm import parse_mesh, read_meshes


def malla_bytes(pos, uvs, mats, *, skin=False, bones=("hueso",)) -> bytes:
    nv = len(pos)
    npoly = sum(len(i) for _, i in mats) // 3
    d = struct.pack("<iBiii", 0, 1, npoly, 0, len(bones))
    for b in bones:
        d += struct.pack("<i", len(b)) + b.encode() + struct.pack("<i", 0)
    d += struct.pack("<ii", nv, 39 if skin else 37)
    d += b"".join(struct.pack("<3f", *p) for p in pos)
    if skin:
        d += b"\0" * 16 * nv
    d += b"".join(struct.pack("<3f", 0, 0, 1) for _ in pos)
    d += b"".join(struct.pack("<2f", *u) for u in uvs)
    d += struct.pack("<ii", 0, len(mats))
    for tex, idx in mats:
        d += struct.pack("<i", len(tex)) + tex.encode() + struct.pack("<i", len(idx))
        d += struct.pack(f"<{len(idx)}H", *idx) + b"\0" * 8
    return d + b"\0" * 12


TRI = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
UV = [(0, 0), (1, 0), (0, 1), (1, 1)]


@pytest.mark.parametrize("skin", [False, True])
def test_malla(skin):
    d = malla_bytes(TRI, UV, [("art/tex/a", [0, 1, 2]), ("art/tex/b", [1, 3, 2])], skin=skin)
    m = parse_mesh("pieza", d)
    assert m.vertex_count == 4 and m.triangle_count == 2 and m.skinned is skin
    assert list(m.positions[3:6]) == [1.0, 0.0, 0.0] and list(m.uvs[4:6]) == [0.0, 1.0]
    assert [(x.texture, list(x.indices)) for x in m.materials] == [("art/tex/a", [0, 1, 2]), ("art/tex/b", [1, 3, 2])]
    assert m.bones == ["hueso"]


def test_malla_errores():
    d = malla_bytes(TRI, UV, [("t", [0, 1, 9])])
    with pytest.raises(FormatError, match="fuera"):
        parse_mesh("x", d)
    with pytest.raises(FormatError):
        parse_mesh("x", d[:40])
    mal = bytearray(malla_bytes(TRI, UV, [("t", [0, 1, 2])]))
    struct.pack_into("<i", mal, 17 + 4 + 5 + 4 + 4, 99)  # tipo de vértice
    with pytest.raises(FormatError, match="99"):
        parse_mesh("x", bytes(mal))


def test_read_meshes():
    whm = synth.make_chunky([synth.Fold("RSGM", [
        synth.Data("SSHR", b"", 2, name="art/tex/a"),
        synth.Fold("MSGR", [synth.Fold("MSLC", [synth.Data("DATA", malla_bytes(TRI, UV, [("art/tex/a", [0, 1, 2])]), 2),
                                                synth.Data("BVOL", b"\0" * 61, 2)], name="torso"),
                            synth.Data("DATA", b"\0" * 24)]),
    ], version=3, name="modelo")])
    [m] = read_meshes(whm)
    assert m.name == "torso" and m.triangle_count == 1


def rsh_bytes(code: int, w: int, h: int, data: bytes, mips: int = 1) -> bytes:
    return synth.make_chunky([synth.Fold("SHRF", [synth.Fold("TXTR", [
        synth.Data("HEAD", b"\0" * 8),
        synth.Fold("IMAG", [synth.Data("ATTR", struct.pack("<4I", code, w, h, mips), 2), synth.Data("DATA", data, 2)]),
    ], name="art/x")], name="art/x")])


def test_rsh_formatos():
    t = read_texture(rsh_bytes(11, 4, 4, b"\0" * 16))
    assert (t.format, t.width, t.height, len(t.data)) == ("DXT5", 4, 4, 16)
    t = read_texture(rsh_bytes(8, 8, 8, b"\0" * (32 + 8 + 8), mips=3))  # 8x8, 4x4, 2x2
    assert t.format == "DXT1" and len(t.data) == 32
    t = read_texture(rsh_bytes(0, 2, 2, b"\0" * 16))
    assert t.format == "RGBA"
    with pytest.raises(FormatError, match="desconocido"):
        read_texture(rsh_bytes(99, 4, 4, b"\0" * 7))
    with pytest.raises(FormatError, match="TXTR"):
        read_texture(synth.make_chunky([synth.Data("FBIF", b"")]))


def test_dxt_decodificacion():
    np = pytest.importorskip("numpy")
    from dawn_tool.art.dxt import decode
    rojo, azul = 0xF800, 0x001F
    dxt1 = struct.pack("<HHI", rojo, azul, 0) + struct.pack("<HHI", rojo, azul, 0x55555555)
    img = decode(read_texture(rsh_bytes(8, 8, 4, dxt1)))
    assert img.shape == (4, 8, 4)
    assert tuple(img[0, 0]) == (255, 0, 0, 255) and tuple(img[3, 7]) == (0, 0, 255, 255)
    # DXT5: alfa 255 en el primer pixel (índice 0) y 0 en el segundo (índice 1)
    alfa = bytes([255, 0]) + (1 << 3).to_bytes(6, "little")
    dxt5 = alfa + struct.pack("<HHI", rojo, azul, 0)
    img = decode(read_texture(rsh_bytes(11, 4, 4, dxt5)))
    assert img[0, 0, 3] == 255 and img[0, 1, 3] == 0 and tuple(img[0, 0, :3]) == (255, 0, 0)
    # DXT3: alfa explícito de 4 bits
    dxt3 = bytes([0xF0] + [0] * 7) + struct.pack("<HHI", azul, rojo, 0)
    img = decode(read_texture(rsh_bytes(10, 4, 4, dxt3)))
    assert img[0, 0, 3] == 0 and img[0, 1, 3] == 255 and tuple(img[0, 0, :3]) == (0, 0, 255)
    assert np.all(img[1:, :, 3] == 0)


@pytest.mark.real
def test_real_modelo_y_textura(game_dir):
    p = game_dir / "DOW3G_Assets" / "Data" / "art" / "ebps" / "races" / "chaos" / "troops" / "chaos_Lieutenant.whm"
    ms = read_meshes(p.read_bytes(), str(p))
    assert len(ms) >= 5 and all(m.triangle_count > 0 for m in ms)
    np = pytest.importorskip("numpy")
    from dawn_tool.art.dxt import decode
    t = read_texture((game_dir / "DOW3G_Assets/Data/art/ebps/races/tau_mod/texture_share/firewarrior02.rsh").read_bytes())
    img = decode(t)
    assert img.shape == (512, 512, 4) and img[..., :3].mean() > 20
