import time

import pytest

import synth
from dawn_tool.errors import FormatError
from dawn_tool.formats.ucs import UcsFile, UcsLine


def ida_y_vuelta(b: bytes) -> UcsFile:
    u = UcsFile.parse(b)
    assert u.to_bytes() == b
    return u


# ----------------------------------------------------------- lectura básica

def test_lectura_basica():
    u = ida_y_vuelta(synth.make_ucs([(100, "Marine"), (101, "Bólter"), (5, "")]))
    assert u.bom is True
    assert len(u) == 3
    assert u.get(100) == "Marine" and u.get(101) == "Bólter" and u.get(5) == ""
    assert u.get(999) is None and u.get(999, "x") == "x"
    assert 100 in u and 999 not in u
    assert u.ids() == {100, 101, 5}
    assert u.to_dict() == {100: "Marine", 101: "Bólter", 5: ""}
    assert all(l.newline == "\r\n" and l.sep == "\t" for l in u.lines)


def test_no_recorta_espacios_ni_tabuladores():
    textos = [
        (4100128, " - Enemy units within the cloud "),
        (9000991, " Very effective at breaking enemy morale"),
        (16025005, "        BUILDINGS ****\t our range 16025000 - 16029999 "),
        (16025010, " Hive Spire "),
        (16025011, ""),
        (7, "\t empieza con tab"),
    ]
    u = ida_y_vuelta(synth.make_ucs(textos))
    for i, t in textos:
        assert u.get(i) == t


@pytest.mark.parametrize("kw", [
    dict(newline="\n"),
    dict(newline="\r"),
    dict(bom=False),
    dict(final_newline=False),
    dict(bom=False, newline="\n", final_newline=False),
])
def test_variantes_de_formato_ida_y_vuelta(kw):
    ida_y_vuelta(synth.make_ucs([(1, "a"), (2, " b "), (3, "")], **kw))


def test_saltos_mezclados_y_lineas_en_blanco():
    raw = "﻿1\tuno\r\n\r\n2\tdos\n\n3 tres con espacio\r\n4\r\n0012\tceros\r\n".encode("utf-16-le")
    u = ida_y_vuelta(raw)
    assert [l.id for l in u.lines] == [1, None, 2, None, 3, 4, 12]
    assert u.get(3) == "tres con espacio" and u.lines[4].sep == " "
    assert u.lines[5].sep == "" and u.get(4) == ""
    assert u.lines[6].id_raw == "0012" and u.get(12) == "ceros"
    assert len(u) == 5


def test_vacios():
    u = UcsFile.parse(b"")
    assert u.lines == [] and u.bom is False and u.to_bytes() == b""
    u = UcsFile.parse(b"\xff\xfe")
    assert u.lines == [] and u.bom is True and u.to_bytes() == b"\xff\xfe"


# ---------------------------------------------------------------- errores

def test_error_linea_sin_id():
    b = synth.make_ucs(lines=["1\tbien", "texto suelto", "3\tbien"])
    with pytest.raises(FormatError) as e:
        UcsFile.parse(b, source="x.ucs")
    assert e.value.line == 2 and e.value.source == "x.ucs"
    assert "texto suelto" in str(e.value)


def test_error_caracter_raro_tras_id():
    with pytest.raises(FormatError) as e:
        UcsFile.parse(synth.make_ucs(lines=["1\tok", "2x\tmal"]))
    assert e.value.line == 2


def test_error_big_endian():
    with pytest.raises(FormatError, match="UTF-16 LE"):
        UcsFile.parse(b"\xfe\xff" + "1\ta\r\n".encode("utf-16-be"))


def test_error_archivo_en_utf8():
    with pytest.raises(FormatError, match="UTF-8|ANSI"):
        UcsFile.parse("1\thola\r\n2\tchao\r\n".encode("utf-8"))


def test_error_largo_impar():
    with pytest.raises(FormatError) as e:
        UcsFile.parse(synth.make_ucs([(1, "a")]) + b"\x00")
    assert e.value.offset is not None


# ---------------------------------------------------------------- edición

def test_duplicados_gana_el_primero():
    u = UcsFile.parse(synth.make_ucs([(1, "primero"), (2, "x"), (1, "segundo"), (1, "tercero")]))
    assert u.get(1) == "primero" and u.to_dict()[1] == "primero"
    assert u.duplicates() == {1: [1, 3, 4]}
    assert len(u) == 4


def test_set_text_existente_y_nuevo():
    u = UcsFile.parse(synth.make_ucs([(1, "a"), (2, "b")], newline="\n", final_newline=False))
    u.set_text(1, " nuevo ")
    u.set_text(50, "agregado")
    assert u.get(1) == " nuevo " and u.get(50) == "agregado"
    assert u.to_bytes() == b"\xff\xfe" + "1\t nuevo \n2\tb\n50\tagregado\n".encode("utf-16-le")


def test_set_text_rechaza_saltos():
    u = UcsFile.new([(1, "a")])
    with pytest.raises(ValueError):
        u.set_text(1, "dos\nlíneas")
    with pytest.raises(ValueError):
        u.set_text(2, "con\rretorno")


def test_remove():
    u = UcsFile.parse(synth.make_ucs([(1, "a"), (2, "b"), (1, "c")]))
    assert u.remove(1) == 2 and u.remove(1) == 0
    assert u.to_dict() == {2: "b"}


def test_new_y_write(tmp_path):
    u = UcsFile.new([(10, "diez"), (20, " veinte")])
    assert u.to_bytes() == synth.make_ucs([(10, "diez"), (20, " veinte")])
    p = tmp_path / "Locale" / "Spanish" / "mio.ucs"
    p.parent.mkdir(parents=True)
    u.write(p)
    assert p.read_bytes() == u.to_bytes()
    assert UcsFile.read(p).to_dict() == {10: "diez", 20: " veinte"}
    assert [x.name for x in p.parent.iterdir()] == ["mio.ucs"]  # sin temporales


def test_ucsline_es_dataclass_editable():
    l = UcsLine(id=1, text="a", newline="\r\n")
    assert l.sep == "\t" and l.id_raw is None


# ------------------------------------------------------------ archivos reales

@pytest.mark.real
def test_real_todos_los_ucs_ida_y_vuelta(game_dir):
    archivos = [p for p in game_dir.rglob("*.ucs") if "locale" in str(p).lower()]
    assert archivos, "no se encontraron .ucs"
    for p in archivos:
        crudo = p.read_bytes()
        assert UcsFile.parse(crudo, source=str(p)).to_bytes() == crudo, p


@pytest.mark.real
def test_real_dow3g(game_dir):
    p = game_dir / "DOW3G_Assets" / "Locale" / "English" / "DOW3G.ucs"
    t = time.perf_counter()
    u = UcsFile.read(p)
    u.to_bytes()
    assert time.perf_counter() - t < 0.5
    assert len(u) == 4480 and u.duplicates() == {}
    assert min(u.ids()) == 3900080 and max(u.ids()) == 19003304
    assert u.get(9000991) == " Very effective at breaking enemy morale"
    assert u.get(16025011) == ""
    assert "\t" in u.get(16025005)
