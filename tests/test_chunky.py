import random
import struct

import pytest

import synth
from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, DataChunk, FolderChunk

RSH = [
    synth.Fold("SHRF", [
        synth.Fold("TXTR", [
            synth.Data("HEAD", b"\x00" * 8),
            synth.Fold("IMAG", [synth.Data("ATTR", b"a" * 16, 2), synth.Data("DATA", b"img" * 30, 2)]),
        ], name="Art/FX/dehamr"),
        synth.Fold("SHDR", [synth.Data("INFO", b"i" * 17)] + [synth.Data("CHAN", bytes([n]) * 156, 3) for n in range(6)],
                   name="Art/FX/dehamr"),
    ], name="Art/FX/dehamr"),
]


def test_ida_y_vuelta_y_estructura():
    b = synth.make_chunky(RSH)
    c = ChunkyFile.parse(b)
    assert c.to_bytes() == b
    assert c.version == (1, 1)
    shrf = c.find("SHRF")
    assert isinstance(shrf, FolderChunk) and shrf.name == "Art/FX/dehamr"
    assert shrf.name_raw == b"Art/FX/dehamr\0"
    shdr = shrf.find("SHDR")
    chans = shdr.find_all("CHAN")
    assert len(chans) == 6 and [ch.data[0] for ch in chans] == list(range(6))  # no se pierden repetidos
    assert all(ch.version == 3 and ch.name_raw == b"" for ch in chans)
    assert c.get("SHRF/TXTR/IMAG/DATA").data == b"img" * 30
    assert c.get("SHRF/NOPE") is None
    rutas = [p for p, _ in c.walk()]
    assert rutas[:4] == ["SHRF", "SHRF/TXTR", "SHRF/TXTR/HEAD", "SHRF/TXTR/IMAG"]


def test_find_por_nombre_sin_mayusculas():
    c = ChunkyFile.parse(synth.make_chunky([
        synth.Fold("RSGM", [synth.Data("SSHR", b"1", 2, name="art/a"), synth.Data("SSHR", b"2", 2, name="art/B")],
                   version=3, name="m"),
    ]))
    rsgm = c.find("RSGM")
    assert rsgm.find("SSHR", "ART/b").data == b"2"
    assert len(rsgm.find_all("SSHR")) == 2


def test_editar_recalcula_tamanos():
    c = ChunkyFile.parse(synth.make_chunky(RSH))
    img = c.get("SHRF/TXTR/IMAG/DATA")
    img.data = b"otra imagen mas larga" * 10
    c.find("SHRF").children.append(DataChunk.make("NEW!", b"xyz", 7, name="nuevo"))
    b2 = c.to_bytes()
    c2 = ChunkyFile.parse(b2)
    assert c2.get("SHRF/TXTR/IMAG/DATA").data == img.data
    nuevo = c2.find("SHRF").find("NEW!")
    assert (nuevo.data, nuevo.version, nuevo.name) == (b"xyz", 7, "nuevo")
    assert c2.to_bytes() == b2


def test_nombre_crudo_raro_se_conserva():
    # largo de nombre con relleno extra después del \0
    raw = synth.CHUNKY_MAGIC + struct.pack("<2I", 1, 1)
    raw += b"DATA" + b"AEGD" + struct.pack("<3I", 1, 3, 6) + b"ab\0\0\0\0" + b"xyz"
    c = ChunkyFile.parse(raw)
    assert c.chunks[0].name == "ab" and c.to_bytes() == raw


def test_construir_desde_cero():
    c = ChunkyFile([FolderChunk.make("FOLD", [DataChunk.make("DATA", b"1")], name="raiz")])
    assert c.to_bytes() == synth.make_chunky([synth.Fold("FOLD", [synth.Data("DATA", b"1")], name="raiz")])
    with pytest.raises(ValueError):
        ChunkyFile([DataChunk.make("LARGO", b"")]).to_bytes()


def test_vacio():
    b = synth.make_chunky([])
    c = ChunkyFile.parse(b)
    assert c.chunks == [] and c.to_bytes() == b


# ---------------------------------------------------------------- errores

def test_error_firma():
    with pytest.raises(FormatError, match="Relic Chunky"):
        ChunkyFile.parse(b"_ARCHIVE" + b"\0" * 40, source="x.rgd")


def test_error_version():
    with pytest.raises(FormatError, match="3.1"):
        ChunkyFile.parse(synth.make_chunky([], version=(3, 1)))


def test_error_tamano_fuera_de_rango():
    b = bytearray(synth.make_chunky(RSH))
    struct.pack_into("<I", b, 24 + 12, 10**6)
    with pytest.raises(FormatError) as e:
        ChunkyFile.parse(bytes(b), source="x.rsh")
    assert e.value.offset == 24 and e.value.source == "x.rsh"


def test_error_tipo_desconocido():
    b = bytearray(synth.make_chunky(RSH))
    b[24:28] = b"XXXX"
    with pytest.raises(FormatError, match="FOLD o DATA"):
        ChunkyFile.parse(bytes(b))


def test_bytes_sueltos_al_final_se_conservan():
    # Caso real: tau_wg_build_02.rsh (3rd Generation) termina con un byte 0x74 de más.
    b = synth.make_chunky(RSH) + b"\x74"
    c = ChunkyFile.parse(b)
    assert c.trailer == b"\x74" and c.to_bytes() == b
    assert c.issues and "sueltos" in c.issues[0]
    assert ChunkyFile.parse(synth.make_chunky(RSH)).issues == []


def test_error_bytes_sueltos_dentro_de_un_fold():
    hijo = synth.Data("HEAD", b"x")
    b = bytearray(synth.make_chunky([synth.Fold("SHRF", [hijo])]))
    b += b"\0\0\0"
    struct.pack_into("<I", b, 24 + 12, struct.unpack_from("<I", b, 24 + 12)[0] + 3)
    with pytest.raises(FormatError, match="sueltos"):
        ChunkyFile.parse(bytes(b))


def test_basura_larga_al_final_es_error():
    with pytest.raises(FormatError):
        ChunkyFile.parse(synth.make_chunky(RSH) + b"\xff" * 40)


def test_truncado_en_cualquier_punto_no_revienta():
    b = synth.make_chunky(RSH)
    for corte in range(len(synth.CHUNKY_MAGIC), len(b) - 1, 7):
        try:
            ChunkyFile.parse(b[:corte])
        except FormatError:
            pass


def test_coincide_con_mak(mak_chunky):
    import io
    b = synth.make_chunky([synth.Data("FBIF", b"info", name="FileBurnInfo"),
                           synth.Fold("RSGM", [synth.Data("SKEL", b"s", 5)], version=3, name="m")])
    ref = mak_chunky.read(io.BytesIO(b))
    nuestro = ChunkyFile.parse(b)
    assert sorted(ref.listdir("/")) == sorted(f"{c.name}.{c.id}" for c in nuestro.chunks)


# ---------------------------------------------------------- archivos reales

@pytest.mark.real
@pytest.mark.parametrize("ext, cuantos", [(".rgd", 400), (".rsh", 60), (".whm", 60), (".wtp", 30), (".rtx", 30)])
def test_real_ida_y_vuelta(game_dir, ext, cuantos):
    archivos = sorted((game_dir / "DOW3G_Assets" / "Data").rglob(f"*{ext}"))
    if not archivos:
        pytest.skip(f"no hay {ext} sueltos")
    random.Random(1234).shuffle(archivos)
    for p in archivos[:cuantos]:
        data = p.read_bytes()
        assert ChunkyFile.parse(data, source=str(p)).to_bytes() == data, p
