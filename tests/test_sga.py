import io
import struct
import threading
import time
import tracemalloc
import zlib

import pytest

import synth
from dawn_tool.errors import FormatError
from dawn_tool.formats.sga import STORE, ZLIB_BUFFER, ZLIB_STREAM, SgaArchive, SgaFile
from dawn_tool.vfs import Entry, Source
from dawn_tool.vfs.sga_source import SgaSource

FILES = {
    "Attrib/Weapon/Chaos_Bolter.rgd": b"\x00\x01" * 500,
    "attrib/weapon/b.rgd": b"bb" * 50,
    "art/fx/dehamr.rsh": (b"sin comprimir", synth.SGA_STORE),
    "art/ebps/races/x.whm": (b"stream" * 40, synth.SGA_ZLIB_STREAM),
    "art/ebps/races/[Red II] icon.tga": b"tga",
    "raiz.lua": b"GameData = {}",
    "vacio.txt": b"",
}


def contenido(v):
    return v[0] if isinstance(v, tuple) else v


@pytest.fixture
def arch():
    a = SgaArchive(io.BytesIO(synth.make_sga(FILES, name="TestData")), source="test.sga")
    yield a
    a.close()


def test_metadatos(arch):
    assert arch.name == "TestData"
    assert arch.version == (2, 0)
    assert arch.drives == ["data"]
    assert arch.verify_header() and arch.verify_file()


def test_lista_de_archivos(arch):
    fs = arch.files()
    assert all(isinstance(f, SgaFile) for f in fs)
    assert {f.path for f in fs} == {k.replace("\\", "/") for k in FILES}
    assert all(f.drive == "data" for f in fs)
    por_ruta = {f.path: f for f in fs}
    assert por_ruta["art/fx/dehamr.rsh"].storage == STORE
    assert por_ruta["art/ebps/races/x.whm"].storage == ZLIB_STREAM
    assert por_ruta["raiz.lua"].storage == ZLIB_BUFFER
    assert por_ruta["Attrib/Weapon/Chaos_Bolter.rgd"].size == 1000


def test_leer_todo(arch):
    for k, v in FILES.items():
        assert arch.read(k, verify=True) == contenido(v)
    for f in arch.files():
        assert len(arch.read(f)) == f.size


def test_find_sin_mayusculas(arch):
    f = arch.find("DATA:attrib\\weapon\\CHAOS_BOLTER.RGD")
    assert f is not None and f.path == "Attrib/Weapon/Chaos_Bolter.rgd"
    assert arch.find("attrib/weapon/chaos_bolter.rgd", drive="data") is f
    assert arch.find("no/existe.rgd") is None
    with pytest.raises(KeyError):
        arch.read("no/existe.rgd")


def test_preambulo(arch):
    f = arch.find("raiz.lua")
    nombre, mtime, crc = arch.preamble(f)
    assert nombre == "raiz.lua" and mtime == 1_155_606_128
    assert crc == zlib.crc32(b"GameData = {}")


def test_offset_es_absoluto():
    b = synth.make_sga({"a.txt": (b"HOLA", synth.SGA_STORE)})
    a = SgaArchive(io.BytesIO(b))
    f = a.files()[0]
    assert b[f.offset:f.offset + 4] == b"HOLA"


def test_archivo_vacio_y_sin_archivos():
    a = SgaArchive(io.BytesIO(synth.make_sga({})))
    assert a.files() == [] and a.drives == ["data"]


def test_open_desde_disco_y_contexto(tmp_path):
    p = tmp_path / "Mod Data.sga"
    p.write_bytes(synth.make_sga(FILES))
    with SgaArchive.open(p) as a:
        assert a.read("raiz.lua") == b"GameData = {}"
    p.unlink()  # el archivo quedó cerrado (en Windows fallaría si siguiera abierto)


# ---------------------------------------------------------------- errores

def _mutar(b: bytes, pos: int, nuevo: bytes) -> bytes:
    return b[:pos] + nuevo + b[pos + len(nuevo):]


def test_error_firma():
    with pytest.raises(FormatError, match="SGA"):
        SgaArchive(io.BytesIO(b"Relic Chunky\r\n\x1a\x00" + b"\x00" * 200), source="x.sga")


def test_error_version():
    b = _mutar(synth.make_sga(FILES), 8, struct.pack("<2H", 4, 0))
    with pytest.raises(FormatError) as e:
        SgaArchive(io.BytesIO(b))
    assert "4" in str(e.value) and "2.0" in str(e.value)


def test_error_truncado():
    b = synth.make_sga(FILES)
    with pytest.raises(FormatError):
        SgaArchive(io.BytesIO(b[:150]))
    with pytest.raises(FormatError):
        SgaArchive(io.BytesIO(b[:400]))  # la cabecera dice ser más larga


def test_error_indice_fuera_de_rango():
    b = synth.make_sga(FILES)
    # cantidad de archivos absurda en el índice (offset 180 + 16 = cantidad de archivos)
    b = _mutar(b, 180 + 16, struct.pack("<H", 60000))
    with pytest.raises(FormatError):
        SgaArchive(io.BytesIO(b))


def test_error_datos_corruptos_y_crc():
    b = bytearray(synth.make_sga({"a.lua": b"x" * 1000}))
    a = SgaArchive(io.BytesIO(bytes(b)))
    f = a.files()[0]
    b[f.offset + 2] ^= 0xFF  # rompe el zlib
    with pytest.raises(FormatError):
        SgaArchive(io.BytesIO(bytes(b))).read("a.lua")

    b = bytearray(synth.make_sga({"a.txt": (b"datos", synth.SGA_STORE)}))
    f = SgaArchive(io.BytesIO(bytes(b))).files()[0]
    b[f.offset] = ord("D")
    a = SgaArchive(io.BytesIO(bytes(b)))
    assert a.read("a.txt") == b"Datos"           # sin verificar no se nota
    with pytest.raises(FormatError, match="CRC"):
        a.read("a.txt", verify=True)
    assert not a.verify_file()


def test_almacenamiento_desconocido_falla_solo_al_leer():
    b = synth.make_sga({"a.txt": (b"x", synth.SGA_STORE)})
    hdr_files_off = struct.unpack_from("<IHIHIHIH", b, 180)[4]
    b = _mutar(b, 180 + hdr_files_off + 4, struct.pack("<I", 99))
    a = SgaArchive(io.BytesIO(b))
    assert a.files()[0].storage == 99
    with pytest.raises(FormatError):
        a.read("a.txt")


def test_lectura_desde_varios_hilos():
    files = {f"f{i}.bin": bytes([i]) * (1000 + i) for i in range(64)}
    a = SgaArchive(io.BytesIO(synth.make_sga(files)))
    errores = []

    def trabajo():
        try:
            for _ in range(5):
                for k, v in files.items():
                    assert a.read(k) == v
        except Exception as e:  # noqa: BLE001
            errores.append(e)

    hilos = [threading.Thread(target=trabajo) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert errores == []


# ---------------------------------------------------------------- SgaSource

def test_sga_source(tmp_path):
    p = tmp_path / "DXP2Data.sga"
    p.write_bytes(synth.make_sga(FILES))
    src = SgaSource("DXP2", p)
    assert isinstance(src, Source)
    assert src.kind == "sga" and src.label == "DXP2 › DXP2Data.sga" and src.exists()
    entradas = {e.path: e for e in src.entries()}
    e = entradas["attrib/weapon/chaos_bolter.rgd"]
    assert isinstance(e, Entry)
    assert e.original == "Attrib/Weapon/Chaos_Bolter.rgd" and e.size == 1000 and e.mtime_ns is None
    assert e.read() == b"\x00\x01" * 500
    with src.open(entradas["raiz.lua"]) as fh:
        assert fh.read() == b"GameData = {}"
    src.close()
    p.unlink()


def test_sga_source_inexistente(tmp_path):
    src = SgaSource("W40k", tmp_path / "W40kDataGOTY.sga")
    assert not src.exists()
    assert list(src.entries()) == []


# ---------------------------------------------------------- archivos reales

@pytest.mark.real
def test_real_dxp2data_perezoso(game_dir):
    tracemalloc.start()
    t = time.perf_counter()
    with SgaArchive.open(game_dir / "DXP2" / "DXP2Data.sga") as a:
        fs = a.files()
        dt = time.perf_counter() - t
        _, pico = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert a.name == "DXP2Data" and a.version == (2, 0) and a.drives == ["data"]
        assert len(fs) == 7644
        assert sum(f.size for f in fs) > 1_000_000_000
        assert dt < 2.0, f"abrir tardó {dt:.2f} s"
        assert pico < 100 * 2**20, f"pico de memoria {pico / 2**20:.0f} MB"
        assert a.verify_header()
        # una muestra repartida, verificando CRC
        for f in fs[:: len(fs) // 300]:
            assert len(a.read(f, verify=True)) == f.size
        assert a.find("attrib/abilities/chaos_chains_of_torment.rgd") is not None


@pytest.mark.real
def test_real_igual_que_mak(game_dir, mak_sga):
    ruta = game_dir / "W40k" / "W40kData.sga"
    with open(ruta, "rb") as fh:
        ref = mak_sga.read(fh)
        ref_files = {p.lstrip("/").lower(): p for p in ref.walk.files()}
        with SgaArchive.open(ruta) as a:
            nuestros = {f.path.lower(): f for f in a.files()}
            assert set(nuestros) == set(ref_files)
            for k, f in nuestros.items():
                assert a.read(f) == ref.readbytes(ref_files[k]), k


@pytest.mark.real
def test_real_todos_los_sga_abren(game_dir):
    archivos = list(game_dir.rglob("*.sga"))
    assert len(archivos) >= 20
    for p in archivos:
        with SgaArchive.open(p) as a:
            assert a.version == (2, 0), p
            assert a.verify_header(), p
            fs = a.files()
            if fs:
                assert len(a.read(fs[0], verify=True)) == fs[0].size
