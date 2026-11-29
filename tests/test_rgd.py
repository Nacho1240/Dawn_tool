import math
import random
import struct
import zlib

import pytest

import synth
from dawn_tool.errors import FormatError
from dawn_tool.formats.chunky import ChunkyFile, DataChunk
from dawn_tool.formats.rgd import RawValue, RgdFile, RgdTable, RgdType, WStr, key_hash
from dawn_tool.formats.rgd_dict import RgdDictionary, names_in_lua
from dawn_tool.formats.rgd_hash import lookup2, name_hash

# Hashes observados en RGD reales de Dark Crusade (chaos_bolter.rgd y otros).
# Cubren largos de 4 a 44 bytes: todas las ramas de lookup2.
VECTORES = {
    "$REF": 0x49D60FAE,
    "power": 0x150FB7E0,
    "radius": 0x8A6CE071,
    "ui_info": 0x092474F8,
    "dirtsand": 0xF42298A3,
    "icon_name": 0x931D540E,
    "fire_cost": 0x1BE89E61,
    "population": 0xA7269BCD,
    "reload_time": 0x09CEA8A9,
    "area_effect": 0x53DAF16E,
    "help_text_id": 0x050315BB,
    "target_filter": 0x19412888,
    "help_text_list": 0x4E5C158E,
    "fire_cone_angle": 0x2E53FE0D,
    "min_damage_value": 0x44E670BC,
    "show_in_reinforce": 0x1FD35F63,
    "area_effect_events": 0x14BAD254,
    "modifier_class_name": 0xA265C746,
    "sweeping_information": 0xAFB5CAD6,
    "armour_piercing_types": 0xBA331AF5,
    "direction_angle_random": 0xF0EDF7D8,
    "override_help_text_list": 0xB0ED92C6,
    "horizontal_traverse_speed": 0x6C473C18,
    "obey_terrain_line_of_sight": 0xC8DC311B,
    "move_to_home_position_delay": 0xE6045440,
    "damage_reduction_when_moving": 0x9DBFA914,
    "accuracy_reduction_when_moving": 0x05AD37CA,
    "linger_on_target_after_fire_time": 0x16D5F358,
    "remove_modifiers_with_source_entity": 0x1A01EBE4,
    "use_override_table_for_non_requisition_races": 0x0E71C79F,
}


# ------------------------------------------------------------------- hash

@pytest.mark.parametrize("nombre, esperado", sorted(VECTORES.items()))
def test_hash_vectores_reales(nombre, esperado):
    assert name_hash(nombre) == esperado


def test_hash_distingue_mayusculas():
    # $REF se guarda con mayúsculas: el hash NO pasa el nombre a minúsculas.
    assert name_hash("$REF") != name_hash("$ref")


def test_lookup2_initval():
    assert lookup2(b"abc", 0) != lookup2(b"abc", 1)
    assert 0 <= lookup2(b"") <= 0xFFFFFFFF


# --------------------------------------------------------- tabla y archivo

def _ejemplo() -> RgdFile:
    f = RgdFile()
    r = f.root
    r["accuracy_reduction_when_moving"] = 0.45
    r["show_in_reinforce"] = True
    r["$REF"] = "tables\\weapon.lua"
    ui = RgdTable()
    ui["help_text_id"] = WStr("$98021")
    ui["icon_name"] = "space_marine_icons/upgrade"
    ui["$REF"] = "tables\\ui_info_table.lua"
    r["ui_info"] = ui
    return f


def test_construir_y_leer():
    f = _ejemplo()
    b = f.to_bytes()
    g = RgdFile.parse(b)
    r = g.root
    assert math.isclose(r["accuracy_reduction_when_moving"], 0.45, rel_tol=1e-6)
    assert r.type_of("accuracy_reduction_when_moving") == RgdType.FLOAT
    assert r["show_in_reinforce"] is True and r.type_of("show_in_reinforce") == RgdType.BOOL
    ui = r["ui_info"]
    assert isinstance(ui, RgdTable) and r.type_of("ui_info") == RgdType.TABLE
    assert ui["help_text_id"] == "$98021" and isinstance(ui["help_text_id"], WStr)
    assert ui.type_of("help_text_id") == RgdType.WSTRING
    assert ui["icon_name"] == "space_marine_icons/upgrade" and ui.type_of("icon_name") == RgdType.STRING
    assert ui.ref == "tables\\ui_info_table.lua"
    assert g.to_bytes() == b


def test_formato_binario():
    b = _ejemplo().to_bytes()
    c = ChunkyFile.parse(b)
    assert [(x.id, x.version, x.name_raw) for x in c.chunks] == [("AEGD", 1, b"")]
    d = c.chunks[0].data
    crc, largo = struct.unpack_from("<2I", d, 0)
    cuerpo = d[8:]
    assert largo == len(cuerpo) and crc == zlib.crc32(cuerpo)
    n = struct.unpack_from("<I", cuerpo, 0)[0]
    descs = [struct.unpack_from("<3I", cuerpo, 4 + 12 * i) for i in range(n)]
    assert [h for h, _, _ in descs] == sorted(h for h, _, _ in descs)  # ordenadas por hash
    offs = [o for _, _, o in descs]
    assert offs == sorted(offs)  # datos en el mismo orden
    for h, t, o in descs:
        if t in (RgdType.FLOAT, RgdType.TABLE):
            assert o % 4 == 0


def test_claves_por_nombre_o_hash():
    r = _ejemplo().root
    assert r[0x092474F8] is r["ui_info"]
    assert "ui_info" in r and 0x092474F8 in r and "nope" not in r
    assert key_hash("ui_info") == 0x092474F8
    with pytest.raises(KeyError):
        r["no_existe"]
    assert r.get("no_existe") is None
    with pytest.raises(TypeError):
        key_hash(1.5)  # type: ignore[arg-type]


def test_edicion_conserva_tipos():
    f = RgdFile.parse(_ejemplo().to_bytes())
    r = f.root
    r["accuracy_reduction_when_moving"] = 1  # int a un campo float: sigue siendo float
    assert r.type_of("accuracy_reduction_when_moving") == RgdType.FLOAT
    r["ui_info"]["help_text_id"] = "$1234"  # str a un campo WSTRING: sigue siendo WSTRING
    assert r["ui_info"].type_of("help_text_id") == RgdType.WSTRING
    del r["show_in_reinforce"]
    g = RgdFile.parse(f.to_bytes())
    assert g.root["accuracy_reduction_when_moving"] == 1.0
    assert g.root["ui_info"]["help_text_id"] == "$1234"
    assert "show_in_reinforce" not in g.root


def test_texto_no_ascii_en_string_falla():
    f = RgdFile()
    f.root["icon_name"] = "ñandú"
    with pytest.raises(ValueError, match="WStr"):
        f.to_bytes()
    f.root["icon_name"] = WStr("ñandú")
    assert RgdFile.parse(f.to_bytes()).root["icon_name"] == "ñandú"


def test_walk_y_diccionario():
    r = _ejemplo().root
    d = RgdDictionary(["ui_info", "help_text_id", "icon_name", "accuracy_reduction_when_moving"])
    rutas = {d.path_label(p) for p, _, _ in r.walk()}
    assert "ui_info/help_text_id" in rutas and "ui_info/$REF" in rutas
    assert f"0x{name_hash('show_in_reinforce'):08x}" in rutas  # sin nombre: hexadecimal


# ------------------------------------------- distribución irregular (casos reales)

def _cuerpo_crudo(entradas: list[tuple[int, int, int]], datos: bytes) -> bytes:
    cuerpo = struct.pack("<I", len(entradas)) + b"".join(struct.pack("<3I", *e) for e in entradas) + datos
    aegd = struct.pack("<2I", zlib.crc32(cuerpo), len(cuerpo)) + cuerpo
    return ChunkyFile([DataChunk.make("AEGD", aegd, 1)]).to_bytes()


def test_huecos_y_alineacion_rara_se_conservan():
    # float sin alinear en la posición 1, hueco de 10 bytes antes de un texto,
    # hueco al inicio y relleno al final: todo tiene que volver igual.
    a, b, c = sorted([name_hash("x"), name_hash("y"), name_hash("z")])
    datos = b"\xaa" + struct.pack("<f", 2.5) + b"\0" * 10 + b"hola\0" + b"\x01" + b"\xee\xee"
    raw = _cuerpo_crudo([(a, 0, 1), (b, 3, 15), (c, 2, 20)], datos)
    f = RgdFile.parse(raw)
    assert f.root[a] == 2.5 and f.root[b] == "hola" and f.root[c] is True
    assert f.to_bytes() == raw
    # al modificar, se reescribe limpio y sigue siendo legible
    f.root[a] = 3.0
    g = RgdFile.parse(f.to_bytes())
    assert (g.root[a], g.root[b], g.root[c]) == (3.0, "hola", True)


def test_tipo_desconocido_se_conserva():
    h1, h2 = sorted([name_hash("raro"), name_hash("normal")])
    raw = _cuerpo_crudo([(h1, 77, 0), (h2, 0, 8)], b"ABCDEFGH" + struct.pack("<f", 1.0))
    f = RgdFile.parse(raw)
    assert f.root[h1] == RawValue(77, b"ABCDEFGH")
    assert f.to_bytes() == raw
    f.root[h2] = 9.0  # editar otra clave conserva el valor crudo
    assert RgdFile.parse(f.to_bytes()).root[h1] == RawValue(77, b"ABCDEFGH")


def test_crc_danado_se_avisa_y_se_conserva():
    raw = bytearray(_ejemplo().to_bytes())
    pos = 24 + 20  # inicio de los datos del chunk AEGD: el CRC
    raw[pos] ^= 0xFF
    f = RgdFile.parse(bytes(raw))
    assert any("CRC32" in i for i in f.issues)
    assert f.to_bytes() == bytes(raw)  # sin cambios no se "arregla" en silencio


# ---------------------------------------------------------------- errores

def test_errores():
    with pytest.raises(FormatError, match="AEGD"):
        RgdFile.parse(synth.make_chunky([synth.Data("FBIF", b"x")]))
    cuerpo = struct.pack("<I", 1000)  # dice tener 1000 claves
    aegd = struct.pack("<2I", zlib.crc32(cuerpo), len(cuerpo)) + cuerpo
    with pytest.raises(FormatError, match="claves"):
        RgdFile.parse(ChunkyFile([DataChunk.make("AEGD", aegd, 1)]).to_bytes())
    aegd = struct.pack("<2I", 0, 99) + cuerpo
    with pytest.raises(FormatError, match="largo"):
        RgdFile.parse(ChunkyFile([DataChunk.make("AEGD", aegd, 1)]).to_bytes())
    h = name_hash("x")
    with pytest.raises(FormatError):
        RgdFile.parse(_cuerpo_crudo([(h, 0, 50)], b"\0" * 4))  # posición fuera de la tabla


# ------------------------------------------------------------ diccionario

def test_nombres_en_lua():
    lua = ('GameData = Inherit([[ebps\\x.nil]])\n'
           'GameData["entity_blueprint_ext"]["scale_x"] = 0.21\n'
           "GameData['projectile_ext'][\"explode_on_miss\"] = true\n")
    n = names_in_lua(lua)
    assert {"entity_blueprint_ext", "scale_x", "projectile_ext", "explode_on_miss", "GameData"} <= n


def test_diccionario_rgd_dic_ida_y_vuelta(tmp_path):
    d = RgdDictionary(["ui_info", "icon_name"])
    assert d.name_of(0x092474F8) == "ui_info" and d.label(0x12345678) == "0x12345678"
    assert "$REF" in [n for _, n in d.items()]
    p = tmp_path / "dic" / "dawn.rgd_dic"
    d.save(p)
    texto = p.read_text(encoding="utf-8")
    assert texto.startswith("#RGD_DIC\n") and "0x092474F8=ui_info" in texto
    e = RgdDictionary.load(p)
    assert e.items() == d.items()


def test_diccionario_formato_comunidad():
    d = RgdDictionary.parse_dic("#RGD_DIC\n# comentario\n0x092474F8=ui_info\n  0xabc = corto \nbasura\n0x1=\n")
    assert d.name_of(0x092474F8) == "ui_info" and d.name_of(0xABC) == "corto"
    assert d.name_of(1) is None


def test_diccionario_binario_y_colisiones():
    d = RgdDictionary()
    assert d.add_from_binary(b"\x00\x01reload_time\x00\xffui_info\x00x\x00") >= 2
    assert d.name_of(0x09CEA8A9) == "reload_time"
    d.add("ui_info")
    assert d.collisions == {}


# ---------------------------------------------------------- archivos reales

@pytest.mark.real
def test_real_rgd_del_mod_ida_y_vuelta(game_dir):
    archivos = sorted((game_dir / "DOW3G_Assets" / "Data" / "attrib").rglob("*.rgd"))
    random.Random(7).shuffle(archivos)
    for p in archivos[:500]:
        data = p.read_bytes()
        assert RgdFile.parse(data, source=str(p)).to_bytes() == data, p


@pytest.mark.real
def test_real_chaos_bolter(game_dir):
    f = RgdFile.read(game_dir / "DOW3G_Assets" / "Data" / "attrib" / "weapon" / "chaos_bolter.rgd")
    r = f.root
    assert math.isclose(r["accuracy_reduction_when_moving"], 0.45, rel_tol=1e-6)
    assert r["ui_info"]["help_text_id"] == "$98021"
    assert r["ui_info"].ref == "tables\\ui_info_table.lua"
    assert r["area_effect"].ref == "tables\\area_effect_table.lua"
    # editar el daño y comprobar que lo demás queda igual
    antes = [(p, t, v) for p, t, v in r.walk() if not isinstance(v, RgdTable)]
    r["reload_time"] = r["reload_time"] * 1.5
    g = RgdFile.parse(f.to_bytes())
    despues = [(p, t, v) for p, t, v in g.root.walk() if not isinstance(v, RgdTable)]
    assert len(antes) == len(despues)
    cambios = [(a, b) for a, b in zip(antes, despues) if a != b]
    assert len(cambios) == 1 and cambios[0][0][0] == (name_hash("reload_time"),)


@pytest.mark.real
def test_real_rgd_dentro_del_sga(game_dir):
    from dawn_tool.formats.sga import SgaArchive
    with SgaArchive.open(game_dir / "W40k" / "W40kData.sga") as a:
        rgds = [f for f in a.files() if f.path.lower().endswith(".rgd")]
        assert rgds
        for f in rgds[:300]:
            data = a.read(f)
            assert RgdFile.parse(data, source=f.path).to_bytes() == data, f.path
