import json
import os
import stat
from pathlib import Path

import pytest

from dawn_tool import config
from dawn_tool.safety import transaction as tx
from dawn_tool.safety.transaction import (
    ChangeKind,
    ChangePlan,
    ConflictError,
    TransactionError,
    list_transactions,
    load_transaction,
)


def foto(root: Path) -> dict[str, bytes]:
    """Contenido de todos los archivos bajo root (para comparar antes/después)."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def carpetas(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()}


@pytest.fixture
def mod(tmp_path) -> Path:
    root = tmp_path / "MiMod"
    (root / "Data" / "attrib" / "weapon").mkdir(parents=True)
    (root / "Data" / "attrib" / "weapon" / "bolter.rgd").write_bytes(b"\x00\x01binario\x00")
    # write_bytes y no write_text: en Windows write_text convierte \n en \r\n
    (root / "Data" / "texto.lua").write_bytes(b"GameData = Inherit('x')\ndamage = 10\n")
    (root / "Locale" / "English").mkdir(parents=True)
    (root / "Locale" / "English" / "mod.ucs").write_bytes("﻿1\tuno\r\n".encode("utf-16-le"))
    (root / "borrar.txt").write_text("adiós", encoding="utf-8")
    return root


@pytest.fixture
def backups(tmp_path) -> Path:
    return tmp_path / "backups"


def plan_completo(mod: Path) -> ChangePlan:
    p = ChangePlan(mod, "Subir daño del bólter")
    p.write("Data/texto.lua", b"GameData = Inherit('x')\ndamage = 15\n")
    p.write("Data/attrib/weapon/bolter.rgd", b"\x00\x02binario\x00")
    p.write(mod / "Data" / "nuevo" / "sub" / "nuevo.lua", b"-- nuevo\n")
    p.write("Locale/English/mod.ucs", "﻿1\tuno\r\n2\tdos\r\n".encode("utf-16-le"))
    p.delete("borrar.txt")
    return p


# ---------------------------------------------------------------- vista previa

def test_vista_previa_no_escribe(mod, backups):
    antes, dirs = foto(mod), carpetas(mod)
    prev = plan_completo(mod).preview()
    assert foto(mod) == antes and carpetas(mod) == dirs
    assert not backups.exists() and not config.backup_dir().exists()
    tipos = {x.rel: x.kind for x in prev}
    assert tipos == {
        "Data/texto.lua": ChangeKind.MODIFY,
        "Data/attrib/weapon/bolter.rgd": ChangeKind.MODIFY,
        "Data/nuevo/sub/nuevo.lua": ChangeKind.CREATE,
        "Locale/English/mod.ucs": ChangeKind.MODIFY,
        "borrar.txt": ChangeKind.DELETE,
    }
    assert [x.rel for x in prev][0] == "Data/texto.lua"  # orden de inserción


def test_vista_previa_diffs(mod):
    prev = {x.rel: x for x in plan_completo(mod).preview()}
    lua = prev["Data/texto.lua"]
    assert "-damage = 10" in lua.diff and "+damage = 15" in lua.diff
    assert "antes/Data/texto.lua" in lua.diff and "después/Data/texto.lua" in lua.diff
    assert prev["Data/attrib/weapon/bolter.rgd"].diff is None  # binario
    assert "+2\tdos" in prev["Locale/English/mod.ucs"].diff    # UTF-16 con BOM
    assert "+-- nuevo" in prev["Data/nuevo/sub/nuevo.lua"].diff
    assert "-adiós" in prev["borrar.txt"].diff
    b = prev["borrar.txt"]
    assert b.old_size == len("adiós".encode()) and b.new_size is None
    assert prev["Data/nuevo/sub/nuevo.lua"].old_size is None


def test_sin_cambios(mod, backups):
    p = ChangePlan(mod, "nada")
    p.write("Data/texto.lua", (mod / "Data" / "texto.lua").read_bytes())
    assert p.preview()[0].kind == ChangeKind.UNCHANGED
    with pytest.raises(ValueError):
        p.apply(backup_root=backups)


# ---------------------------------------------------------------- validación

def test_rutas_fuera_del_mod(mod, tmp_path):
    p = ChangePlan(mod, "x")
    with pytest.raises(ValueError):
        p.write("../fuera.txt", b"x")
    with pytest.raises(ValueError):
        p.write(tmp_path / "otro" / "x.txt", b"x")


def test_ruta_repetida_sin_mayusculas(mod):
    p = ChangePlan(mod, "x")
    p.write("Data/texto.lua", b"a")
    with pytest.raises(ValueError):
        p.write("DATA/TEXTO.LUA", b"b")


def test_borrar_inexistente_o_carpeta(mod):
    p = ChangePlan(mod, "x")
    with pytest.raises(ValueError):
        p.delete("no_existe.txt")
    with pytest.raises(ValueError):
        p.delete("Data")


# ------------------------------------------------------------ aplicar y deshacer

def test_aplicar_y_deshacer(mod, backups):
    antes, dirs = foto(mod), carpetas(mod)
    t = plan_completo(mod).apply(backup_root=backups)
    assert t.status == "aplicada" and t.description == "Subir daño del bólter"
    assert t.backup_dir.parent == backups and (t.backup_dir / "manifest.json").is_file()
    assert (mod / "Data" / "texto.lua").read_bytes().endswith(b"damage = 15\n")
    assert (mod / "Data" / "nuevo" / "sub" / "nuevo.lua").is_file()
    assert not (mod / "borrar.txt").exists()
    assert {f.rel for f in t.files} == {
        "Data/texto.lua", "Data/attrib/weapon/bolter.rgd", "Data/nuevo/sub/nuevo.lua",
        "Locale/English/mod.ucs", "borrar.txt"}
    nuevo = next(f for f in t.files if f.rel == "Data/nuevo/sub/nuevo.lua")
    assert nuevo.existed is False and nuevo.before_sha256 is None and nuevo.after_sha256
    borrado = next(f for f in t.files if f.rel == "borrar.txt")
    assert borrado.after_sha256 is None
    # sin temporales en el mod
    assert not [p for p in mod.rglob("*") if p.name.endswith((".tmp", "~")) or ".dawntmp" in p.name]

    t.undo()
    assert foto(mod) == antes
    assert carpetas(mod) == dirs  # se borraron Data/nuevo y Data/nuevo/sub
    assert load_transaction(t.id, backup_root=backups).status == "deshecha"
    with pytest.raises(TransactionError):
        t.undo()


def test_respaldo_por_defecto_fuera_del_mod(mod):
    t = plan_completo(mod).apply()
    assert t.backup_dir.parent == config.backup_dir()
    assert mod not in t.backup_dir.parents


def test_manifiesto_y_listado(mod, backups):
    t1 = plan_completo(mod).apply(backup_root=backups)
    p = ChangePlan(mod, "segundo")
    p.write("Data/texto.lua", b"otra cosa\n")
    t2 = p.apply(backup_root=backups)
    datos = json.loads((t2.backup_dir / "manifest.json").read_text(encoding="utf-8"))
    assert datos["id"] == t2.id and datos["status"] == "aplicada" and datos["description"] == "segundo"
    assert [t.id for t in list_transactions(backup_root=backups)] == [t2.id, t1.id]
    (backups / "basura").mkdir()
    (backups / "basura" / "manifest.json").write_text("{no es json", encoding="utf-8")
    assert len(list_transactions(backup_root=backups)) == 2
    with pytest.raises(TransactionError):
        load_transaction("basura", backup_root=backups)
    cargada = load_transaction(t1.id, backup_root=backups)
    assert cargada.root == mod and len(cargada.files) == 5


def test_listado_ordenado_en_el_mismo_segundo(mod, backups):
    # Los ids solo tienen resolución de segundos: el orden no puede depender del sufijo al azar.
    ids = []
    for n in range(8):
        p = ChangePlan(mod, f"cambio {n}")
        p.write("Data/texto.lua", f"version {n}\n".encode())
        ids.append(p.apply(backup_root=backups).id)
    assert [t.id for t in list_transactions(backup_root=backups)] == ids[::-1]


def test_conflicto_al_deshacer(mod, backups):
    t = plan_completo(mod).apply(backup_root=backups)
    (mod / "Data" / "texto.lua").write_bytes(b"lo cambio el usuario a mano\n")
    despues = foto(mod)
    with pytest.raises(ConflictError) as e:
        t.undo()
    assert e.value.files == ["Data/texto.lua"]
    assert foto(mod) == despues  # no tocó nada
    t.undo(force=True)
    assert (mod / "Data" / "texto.lua").read_bytes().endswith(b"damage = 10\n")


def test_conflicto_si_reaparece_un_borrado(mod, backups):
    t = plan_completo(mod).apply(backup_root=backups)
    (mod / "borrar.txt").write_text("volvió", encoding="utf-8")
    with pytest.raises(ConflictError):
        t.undo()


# --------------------------------------------------------- fallos a mitad

def test_fallo_a_mitad_revierte_todo(mod, backups, monkeypatch):
    antes, dirs = foto(mod), carpetas(mod)
    real = tx._replace
    llamadas = {"n": 0}

    def falla_en_la_tercera(src, dst):
        llamadas["n"] += 1
        if llamadas["n"] == 3:
            raise OSError("disco lleno (simulado)")
        return real(src, dst)

    monkeypatch.setattr(tx, "_replace", falla_en_la_tercera)
    with pytest.raises(TransactionError) as e:
        plan_completo(mod).apply(backup_root=backups)
    assert isinstance(e.value.__cause__, OSError)
    monkeypatch.setattr(tx, "_replace", real)
    assert foto(mod) == antes
    assert carpetas(mod) == dirs
    [t] = list_transactions(backup_root=backups)
    assert t.status == "revertida"


def test_fallo_al_borrar_revierte(mod, backups, monkeypatch):
    antes = foto(mod)

    def falla(path):
        raise PermissionError("en uso (simulado)")

    monkeypatch.setattr(tx, "_remove", falla)
    with pytest.raises(TransactionError):
        plan_completo(mod).apply(backup_root=backups)
    monkeypatch.undo()
    assert foto(mod) == antes


def test_archivo_de_solo_lectura(mod, backups):
    destino = mod / "Data" / "texto.lua"
    antes = foto(mod)
    os.chmod(destino, stat.S_IREAD)
    try:
        p = ChangePlan(mod, "x")
        p.write("Data/nuevo.lua", b"a")
        p.write("Data/texto.lua", b"b")
        with pytest.raises(TransactionError, match="solo lectura"):
            p.apply(backup_root=backups)
        assert foto(mod) == antes
    finally:
        os.chmod(destino, stat.S_IREAD | stat.S_IWRITE)
