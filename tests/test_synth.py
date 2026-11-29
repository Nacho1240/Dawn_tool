"""Comprueba que los generadores sintéticos producen archivos como los reales.

Si estos tests fallan, los tests de los formatos no valen: se apoyan en synth.
Se compara contra MAK-Relic-Tool cuando está instalado (extra dev) y contra
la distribución documentada en docs/REFERENCIA.md.
"""

import hashlib
import io
import struct
import zlib

import pytest

import synth


def test_ucs_basico():
    b = synth.make_ucs([(1, "hola"), (2, " con espacio\tytab"), (3, "")])
    assert b[:2] == b"\xff\xfe"
    assert b.decode("utf-16") == "1\thola\r\n2\t con espacio\tytab\r\n3\t\r\n"
    assert synth.make_ucs([(1, "x")], bom=False, newline="\n", final_newline=False) == "1\tx".encode("utf-16-le")


def test_chunky_encabezados():
    b = synth.make_chunky([
        synth.Fold("SHRF", [synth.Data("HEAD", b"12345678"), synth.Data("CHAN", b"a", 3),
                            synth.Data("CHAN", b"b", 3)], name="Art/FX/x"),
    ])
    assert b[:24] == synth.CHUNKY_MAGIC + struct.pack("<2I", 1, 1)
    typ, cc, ver, size, nlen = struct.unpack_from("<4s4s3I", b, 24)
    assert (typ, cc, ver, nlen) == (b"FOLD", b"SHRF", 1, len("Art/FX/x") + 1)
    assert b[44:44 + nlen] == b"Art/FX/x\0"
    assert 44 + nlen + size == len(b)
    # hijo sin nombre: largo 0 y sin \0
    typ, cc, ver, size, nlen = struct.unpack_from("<4s4s3I", b, 44 + 9)
    assert (typ, cc, size, nlen) == (b"DATA", b"HEAD", 8, 0)


def test_chunky_lo_lee_mak(mak_chunky):
    b = synth.make_chunky([synth.Data("FBIF", b"info", name="FileBurnInfo"),
                           synth.Fold("RSGM", [synth.Data("SSHR", b"x", 2, name="art/a")], version=3, name="m")])
    fs = mak_chunky.read(io.BytesIO(b))
    assert sorted(fs.listdir("/")) == ["FileBurnInfo.FBIF", "m.RSGM"]


FILES = {
    "Attrib/Weapon/Chaos_Bolter.rgd": b"\x00" * 100,
    "attrib/weapon/b.rgd": b"bb" * 50,
    "art/fx/dehamr.rsh": (b"sin comprimir", synth.SGA_STORE),
    "art/ebps/races/x.whm": (b"stream" * 40, synth.SGA_ZLIB_STREAM),
    "raiz.lua": b"GameData = {}",
}


def _toc(b):
    hsize, dpos = struct.unpack_from("<2I", b, 172)
    hdr = b[180:180 + hsize]
    return hdr, dpos, struct.unpack_from("<IHIHIHIH", hdr, 0)


def test_sga_cabecera_y_md5():
    b = synth.make_sga(FILES, name="TestData")
    assert b[:12] == b"_ARCHIVE" + struct.pack("<2H", 2, 0)
    hdr, dpos, toc = _toc(b)
    assert dpos == 180 + len(hdr)
    assert b[156:172] == hashlib.md5(synth.SGA_HEADER_EIGEN + hdr).digest()
    assert b[12:28] == hashlib.md5(synth.SGA_FILE_EIGEN + b[180:]).digest()
    assert toc[0] == 24 and toc[2] == 24 + 138
    assert toc[7] == toc[3] + toc[5]  # nombres = carpetas + archivos


def test_sga_preambulo_de_archivo():
    b = synth.make_sga(FILES)
    hdr, dpos, toc = _toc(b)
    for i in range(toc[5]):
        name_o, st, off, packed, size = struct.unpack_from("<5I", hdr, toc[4] + i * 20)
        nombre = hdr[toc[6] + name_o: hdr.index(b"\0", toc[6] + name_o)]
        pre = b[dpos + off - 264: dpos + off]
        assert pre[:256].rstrip(b"\0") == nombre
        datos = b[dpos + off: dpos + off + packed]
        datos = zlib.decompress(datos) if st else datos
        assert len(datos) == size
        assert struct.unpack_from("<I", pre, 260)[0] == zlib.crc32(datos)


def test_sga_lo_lee_mak(mak_sga):
    b = synth.make_sga(FILES)
    fs = mak_sga.read(io.BytesIO(b))
    leido = {p.lstrip("/"): fs.readbytes(p) for p in fs.walk.files()}
    esperado = {k.lower(): (v[0] if isinstance(v, tuple) else v) for k, v in FILES.items()}
    assert {k.lower(): v for k, v in leido.items()} == esperado


def test_sga_vacio(mak_sga):
    fs = mak_sga.read(io.BytesIO(synth.make_sga({})))
    assert list(fs.walk.files()) == []


def test_module():
    b = synth.make_module([("UIName", "Mi Mod"), ("RequiredMod.1", "DXP2")])
    assert b == b"[global]\r\nUIName = Mi Mod\r\nRequiredMod.1 = DXP2\r\n"
