import pytest

from dawn_tool.vfs import paths
from dawn_tool.vfs.paths import normalize


@pytest.mark.parametrize(
    "raw, esperado",
    [
        ("attrib/weapon/chaos_bolter.rgd", "attrib/weapon/chaos_bolter.rgd"),
        ("Attrib\\Weapon\\Chaos_Bolter.RGD", "attrib/weapon/chaos_bolter.rgd"),
        ("Data:Art/Events/x.events", "art/events/x.events"),
        ("DATA:art\\fx\\dehamr.rsh", "art/fx/dehamr.rsh"),
        ("/art//ebps\\\\races/", "art/ebps/races"),
        ("./art/./fx", "art/fx"),
        ("  art/fx  ", "art/fx"),
        ("art/[Red II] Kaladar_icon.tga", "art/[red ii] kaladar_icon.tga"),
        ("art/snow&Ice_01.dds", "art/snow&ice_01.dds"),
        ("", ""),
    ],
)
def test_normalize(raw, esperado):
    assert normalize(raw) == esperado


def test_normalize_no_quita_letra_de_unidad_windows():
    # Una letra sola no es un prefijo del motor.
    assert normalize("C:\\juego\\x.txt") == "c:/juego/x.txt"


def test_normalize_rechaza_subir_de_carpeta():
    with pytest.raises(ValueError):
        normalize("art/../../secreto.txt")


def test_normalize_es_idempotente():
    p = normalize("Data:Art\\EBPS\\Races\\Chaos_Lieutenant.whm")
    assert normalize(p) == p


def test_ayudantes():
    p = "art/ebps/races/chaos/troops/chaos_lieutenant.whm"
    assert paths.parent(p) == "art/ebps/races/chaos/troops"
    assert paths.name(p) == "chaos_lieutenant.whm"
    assert paths.suffix(p) == ".whm"
    assert paths.suffix("art/sin_extension") == ""
    assert paths.suffix(".ds_store") == ""
    assert paths.parent("raiz.txt") == ""
    assert paths.join("Art", "FX\\", "Dehamr.RSH") == "art/fx/dehamr.rsh"
