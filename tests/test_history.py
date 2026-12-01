"""Historial de errores ligado a cambios (herramienta 14)."""

from pathlib import Path

from dawn_tool.logs import WarningsLog, diagnose, history
from dawn_tool.safety.transaction import Transaction, TransactionFile


def _texto(inicio: str, cuerpo: str, cierre: bool = True) -> str:
    h = inicio[11:16]
    return (f"{h}:04.58   DARKCRUSADE started at {inicio}\n"
            f"{h}:05.00   MOD -- Initializing Mod MiMod, 1.0\n"
            + cuerpo
            + ("Application closed without errors\n" if cierre else ""))


def _guardar(d: Path, nombre: str, texto: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / nombre
    p.write_text(texto, encoding="latin-1")
    return p


def _tx(game: Path, id_: str, cuando: str, rels: list[str], estado: str = "aplicada",
        carpeta: str = "DawnTool_MiMod") -> Transaction:
    return Transaction(id=id_, description=f"cambio {id_}", root=game / carpeta, created=cuando, status=estado,
                       backup_dir=game / "resp" / id_,
                       files=[TransactionFile(r, True, "a", "b") for r in rels])


BLUEPRINT = "{h}:10.00   SIM -- Failed to load blueprint for data:attrib\\ebps\\races\\x\\marine.rgd!\n"
VIEJO = "{h}:09.00   SIM -- Failed to load blueprint for data:attrib\\ebps\\races\\x\\viejo.rgd!\n"


def _fixture(tmp_path, *, cierre_nuevo=True):
    game = tmp_path / "juego"
    game.mkdir()
    logs = tmp_path / "logs"
    p1 = _guardar(logs, "warnings_2026-12-01_100004.log",
                  _texto("2026-12-01 10:00", VIEJO.format(h="10:00")))
    p2 = _guardar(logs, "warnings_2026-12-01_120004.log",
                  _texto("2026-12-01 12:00", BLUEPRINT.format(h="12:00") + VIEJO.format(h="12:00").replace(
                      "viejo", "otro"), cierre=cierre_nuevo))
    txs = [
        _tx(game, "antes", "2026-12-01T09:00:00", ["Data/attrib/ebps/races/x/marine.rgd"]),
        _tx(game, "culpable", "2026-12-01T11:00:00", ["Data/attrib/ebps/races/x/marine.rgd", "recetas.json"]),
        _tx(game, "otro_mod", "2026-12-01T11:10:00", ["Data/attrib/ebps/races/x/marine.rgd"],
            carpeta="OtroMod"),
        _tx(game, "inocente", "2026-12-01T11:30:00", ["Data/attrib/weapon/bolter.rgd"], estado="deshecha"),
        _tx(game, "despues", "2026-12-01T13:00:00", ["Data/attrib/ebps/races/x/marine.rgd"]),
    ]
    return game, logs, p1, p2, txs


def test_problema_nuevo_con_el_cambio_que_toco_su_archivo(tmp_path):
    game, logs, p1, p2, txs = _fixture(tmp_path)
    diag = diagnose(WarningsLog.read(p2))
    h = history.build(diag, archived=sorted(logs.glob("*.log"), reverse=True), transactions=txs,
                      game_dir=game, folders={"dawntool_mimod", "mimod"})
    assert h.baseline and h.previous.path == p1
    # solo las transacciones entre las dos ejecuciones y de las carpetas del mod
    assert [t.id for t in h.changes] == ["culpable", "inocente"]
    marine = next(p for p in h.new if "marine.rgd" in p.finding.title)
    assert marine.by_file
    assert [s.tx.id for s in marine.suspects] == ["culpable"]
    assert marine.suspects[0].files == ["attrib/ebps/races/x/marine.rgd"]
    # el que salía en el log anterior ya no está, y no es "nuevo"
    assert any("viejo.rgd" in r for r in h.resolved)
    assert not any("viejo.rgd" in p.finding.title for p in h.new)
    assert not h.newly_crashed
    assert "1 de esos cambios" in h.summary()


def test_sin_archivo_en_comun_muestra_todos_los_cambios_del_intervalo(tmp_path):
    game, logs, p1, p2, txs = _fixture(tmp_path)
    diag = diagnose(WarningsLog.read(p2))
    h = history.build(diag, archived=[p2, p1], transactions=txs, game_dir=game, folders={"dawntool_mimod"})
    otro = next(p for p in h.new if "otro.rgd" in p.finding.title)
    assert not otro.by_file
    assert {s.tx.id for s in otro.suspects} == {"culpable", "inocente"}
    assert not next(s for s in otro.suspects if s.tx.id == "inocente").applied


def test_cierre_nuevo_y_sin_log_anterior(tmp_path):
    game, logs, p1, p2, txs = _fixture(tmp_path, cierre_nuevo=False)
    h = history.build(diagnose(WarningsLog.read(p2)), archived=[p2, p1], transactions=txs)
    assert h.newly_crashed
    assert any(p.finding.rule == "cierre" for p in h.new)
    assert "Antes el juego se cerraba normalmente" in h.summary()
    # el primer log no tiene con qué compararse
    h1 = history.build(diagnose(WarningsLog.read(p1)), archived=[p2, p1], transactions=txs)
    assert not h1.baseline and h1.new == [] and "No hay una ejecución anterior" in h1.summary()


def test_anterior_de_otro_mod_no_cuenta(tmp_path):
    logs = tmp_path / "logs"
    p1 = _guardar(logs, "warnings_2026-12-01_100004.log",
                  _texto("2026-12-01 10:00", "").replace("MiMod", "OtroMod"))
    p2 = _guardar(logs, "warnings_2026-12-01_120004.log", _texto("2026-12-01 12:00", ""))
    assert history.previous_log(WarningsLog.read(p2), [p2, p1]) is None


def test_firma_ignora_hora_y_espacios():
    a = WarningsLog.parse("10:00:00.00   SIM --  Failed   to load x 0xDEADBEEF\n").entries[0]
    b = WarningsLog.parse("23:59:59.99   SIM -- Failed to load x 0x12345678\n").entries[0]
    assert history.signature(a) == history.signature(b)


def test_ruta_de_transaccion_con_o_sin_data():
    assert history.touches(["data/attrib/weapon/a.rgd"], "attrib/weapon/a.rgd")
    assert history.touches(["attrib/weapon/a.rgd"], "attrib/weapon/a.rgd")
    assert not history.touches(["data/attrib/weapon/aa.rgd"], "attrib/weapon/a.rgd")
