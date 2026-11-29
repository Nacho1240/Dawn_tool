import pytest

from dawn_tool.formats.module import ModuleFile, ModuleIssue

DXP2_LIKE = (
    "[global]\r\n"
    "\r\n"
    "UIName = $550000\r\n"
    "Description = 2nd DoW Expansion Pack Project.\r\n"
    "DllName = WXPMod\r\n"
    "Playable = 1\r\n"
    "ModFolder = DXP2\r\n"
    "ModVersion = 1.0\r\n"
    "TextureFE = Art/UI/Textures/Title_winter_assault.tga\r\n"
    "TextureIcon =\r\n"
    "\r\n"
    ";; //////////////////////////////////////////////////////////////////\r\n"
    ";; order is important - the first Archives registered will be scanned for files first\r\n"
    "DataFolder.2 = Data\r\n"
    "DataFolder.1 = %LOCALE%\\Data\r\n"
    "DataFolder.3 = Data_Shared_Textures\\%TEXTURE-LEVEL%\r\n"
    "\r\n"
    "ArchiveFile.1 = %LOCALE%\\DXP2DataLoc\r\n"
    "ArchiveFile.2 = DXP2Data\r\n"
    "\r\n"
    ";;RequiredMod.2 = Comentado\r\n"
    "RequiredMod.1 = W40k\r\n"
)


def parse(text: str, **kw) -> ModuleFile:
    b = text.encode("cp1252")
    m = ModuleFile.parse(b, **kw)
    assert m.to_bytes() == b
    return m


def mensajes(m: ModuleFile) -> str:
    return "\n".join(i.message for i in m.issues)


def test_claves_basicas():
    m = parse(DXP2_LIKE, name="DXP2")
    assert m.name == "DXP2"
    assert m.ui_name == "$550000"
    assert m.description == "2nd DoW Expansion Pack Project."
    assert m.dll_name == "WXPMod"
    assert m.mod_folder == "DXP2" and m.mod_version == "1.0"
    assert m.playable is True
    assert m.get("texturefe") == "Art/UI/Textures/Title_winter_assault.tga"
    assert m.get("TEXTUREICON") == ""
    assert m.get("NoExiste") is None and m.get("NoExiste", "x") == "x"
    assert m.keys()[:3] == ["UIName", "Description", "DllName"]


def test_listas_numeradas_ordenadas_por_indice():
    m = parse(DXP2_LIKE)
    assert m.numbered("DataFolder") == [
        (1, "%LOCALE%\\Data"), (2, "Data"), (3, "Data_Shared_Textures\\%TEXTURE-LEVEL%")]
    assert m.data_folders == ["%LOCALE%\\Data", "Data", "Data_Shared_Textures\\%TEXTURE-LEVEL%"]
    assert m.archive_files == ["%LOCALE%\\DXP2DataLoc", "DXP2Data"]
    assert m.required_mods == ["W40k"]  # la comentada no cuenta
    assert m.numbered("datafolder") == m.numbered("DataFolder")


def test_mod_real_con_archivo_vacio():
    m = parse(
        "[global]\r\nUIName = Dawn of War: 3rd Generation\r\nPlayable = 1\r\nModFolder = DOW3G_Data_DC\r\n"
        "DataFolder.1 = Data\r\nArchiveFile.1 =\r\n"
        "RequiredMod.1 = DOW3G_Assets\r\nRequiredMod.2 = DXP2\r\nRequiredMod.3 = W40K\r\n"
    )
    assert m.numbered("ArchiveFile") == [(1, "")]
    assert m.archive_files == []
    assert m.required_mods == ["DOW3G_Assets", "DXP2", "W40K"]
    avisos = [i for i in m.issues if "ArchiveFile.1" in i.message]
    assert avisos and avisos[0].line == 6 and avisos[0].severity == "aviso"
    assert "vacío" in avisos[0].message


def test_playable_cero_y_raro():
    assert parse("[global]\nPlayable = 0\n").playable is False
    m = parse("[global]\nPlayable = si\n")
    assert m.playable is None and "Playable" in mensajes(m)
    assert parse("[global]\n").playable is None


@pytest.mark.parametrize("raw", [
    b"[global]\nA = 1\n",
    b"[global]\r\nA = 1",
    b"\xef\xbb\xbf[global]\r\nA = 1\r\n",
    "[global]\r\nUIName = Mod de prueba ñandú\r\n".encode("cp1252"),
    "[global]\r\nUIName = Mod de prueba ñandú\r\n".encode("utf-8"),
    b"[global]\r\n  DataFolder.1   =   Data  \r\n\t;; comentario con tab\r\n",
])
def test_ida_y_vuelta_exacta(raw):
    assert ModuleFile.parse(raw).to_bytes() == raw


def test_codificaciones():
    assert ModuleFile.parse("[global]\nUIName = ñandú\n".encode("cp1252")).ui_name == "ñandú"
    assert ModuleFile.parse("[global]\nUIName = ñandú\n".encode("utf-8")).ui_name == "ñandú"
    assert ModuleFile.parse(b"\xef\xbb\xbf[global]\nUIName = x\n").ui_name == "x"


def test_espacios_y_mayusculas():
    m = parse("[GLOBAL]\r\n  datafolder.1   =   Data  \r\nmodfolder=MiMod\r\n")
    assert m.data_folders == ["Data"] and m.mod_folder == "MiMod"


def test_claves_repetidas_gana_la_primera():
    m = parse("[global]\nModFolder = A\nModFolder = B\n")
    assert m.mod_folder == "A"
    assert any(i.line == 3 and "ModFolder" in i.message for i in m.issues)


def test_hueco_en_numeracion():
    m = parse("[global]\nDataFolder.1 = A\nDataFolder.2 = B\nDataFolder.4 = D\n")
    assert m.data_folders == ["A", "B", "D"]
    assert "DataFolder.3" in mensajes(m)


def test_comentario_al_final_se_conserva_con_aviso():
    m = parse("[global]\nModFolder = MiMod ;; nota\n")
    assert m.mod_folder == "MiMod ;; nota"
    assert any(i.line == 2 for i in m.issues)


def test_clave_fuera_de_global_y_sin_global():
    m = parse("Suelta = 1\n[global]\nModFolder = X\n[otra]\nDataFolder.1 = Y\n")
    assert m.get("Suelta") is None and m.data_folders == []
    assert {i.line for i in m.issues} >= {1, 5}
    m = parse("ModFolder = X\n")
    assert any(i.severity == "error" for i in m.issues)


def test_linea_no_reconocida():
    m = parse("[global]\nesto no es nada\nModFolder = X\n")
    assert m.mod_folder == "X"
    assert any(i.line == 2 for i in m.issues)


def test_soulstorm():
    m = parse("[global]\nRequiredMod.1 = DXP3\n")
    assert "Soulstorm" in mensajes(m)


def test_issue_es_dataclass():
    i = ModuleIssue(line=1, severity="aviso", message="x")
    assert i.line == 1


# ------------------------------------------------------------------ edición

def test_set_conserva_formato():
    m = ModuleFile.parse(b"[global]\r\n  modfolder   =  Viejo\r\nPlayable = 1\r\n")
    m.set("ModFolder", "Nuevo")
    assert m.to_bytes() == b"[global]\r\n  modfolder   =  Nuevo\r\nPlayable = 1\r\n"


def test_set_agrega_al_final_de_global():
    m = ModuleFile.parse(b"[global]\r\nModFolder = X\r\n\r\n;; fin\r\n[otra]\r\nA = 1\r\n")
    m.set("RequiredMod.1", "DXP2")
    assert m.to_bytes() == (b"[global]\r\nModFolder = X\r\nRequiredMod.1 = DXP2\r\n"
                            b"\r\n;; fin\r\n[otra]\r\nA = 1\r\n")
    assert m.required_mods == ["DXP2"]


def test_set_rechaza_saltos():
    m = ModuleFile.parse(b"[global]\n")
    with pytest.raises(ValueError):
        m.set("UIName", "a\nb")


def test_read_write(tmp_path):
    p = tmp_path / "MiMod.module"
    p.write_bytes(DXP2_LIKE.encode("cp1252"))
    m = ModuleFile.read(p)
    assert m.name == "MiMod"
    m.set("ModVersion", "2.0")
    m.write(p)
    assert ModuleFile.read(p).mod_version == "2.0"
    assert [x.name for x in tmp_path.iterdir()] == ["MiMod.module"]


# ---------------------------------------------------------- archivos reales

@pytest.mark.real
def test_real_modules(game_dir):
    mods = {p.stem: p for p in game_dir.glob("*.module")}
    for nombre, p in mods.items():
        crudo = p.read_bytes()
        assert ModuleFile.parse(crudo).to_bytes() == crudo, nombre

    dxp2 = ModuleFile.read(mods["DXP2"])
    assert dxp2.dll_name == "WXPMod" and dxp2.playable is True
    assert len(dxp2.data_folders) == 6 and len(dxp2.archive_files) == 8
    assert dxp2.required_mods == ["W40k"]

    w40k = ModuleFile.read(mods["W40k"])
    assert w40k.playable is False and w40k.required_mods == []

    if "DOW3G_Data_DC" in mods:
        d = ModuleFile.read(mods["DOW3G_Data_DC"])
        assert d.required_mods == ["DOW3G_Assets", "DXP2", "W40K"]
        assert d.archive_files == [] and d.numbered("ArchiveFile") == [(1, "")]
