from dawn_tool.vfs import Entry, FolderSource, Source


def _crear(base, archivos):
    for rel, data in archivos.items():
        p = base.joinpath(*rel.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def test_folder_source_lista_y_lee(tmp_path):
    data = tmp_path / "MiMod" / "Data"
    _crear(data, {
        "Attrib/Weapon/Chaos_Bolter.rgd": b"rgd",
        "art/ebps/races/chaos/troops/chaos_Lieutenant.whm": b"whm",
        "art/[Red II] Kaladar_icon.tga": b"tga",
        "raiz.txt": b"",
    })
    src = FolderSource("MiMod", data)
    assert isinstance(src, Source)
    entradas = {e.path: e for e in src.entries()}
    assert set(entradas) == {
        "attrib/weapon/chaos_bolter.rgd",
        "art/ebps/races/chaos/troops/chaos_lieutenant.whm",
        "art/[red ii] kaladar_icon.tga",
        "raiz.txt",
    }
    e = entradas["attrib/weapon/chaos_bolter.rgd"]
    assert isinstance(e, Entry)
    assert e.original == "Attrib/Weapon/Chaos_Bolter.rgd"
    assert e.size == 3 and e.mtime_ns is not None
    assert e.read() == b"rgd"
    with src.open(entradas["art/[red ii] kaladar_icon.tga"]) as fh:
        assert fh.read() == b"tga"
    assert entradas["raiz.txt"].size == 0
    assert src.label == "MiMod › Data"


def test_folder_source_carpeta_inexistente_no_falla(tmp_path):
    src = FolderSource("X", tmp_path / "no_existe")
    assert not src.exists()
    assert list(src.entries()) == []


def test_folder_source_ignora_carpetas_vacias(tmp_path):
    (tmp_path / "Data" / "vacia" / "mas").mkdir(parents=True)
    assert list(FolderSource("X", tmp_path / "Data").entries()) == []


def test_entry_identidad_por_objeto(tmp_path):
    # Dos versiones de la misma ruta en orígenes distintos no son iguales.
    for m in ("A", "B"):
        _crear(tmp_path / m, {"x.lua": m.encode()})
    a = next(FolderSource("A", tmp_path / "A").entries())
    b = next(FolderSource("B", tmp_path / "B").entries())
    assert a.path == b.path and a != b
    assert (a.read(), b.read()) == (b"A", b"B")
