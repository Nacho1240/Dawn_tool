"""Intérprete de warnings.log, copias con fecha y lanzador (etapa 4)."""

import os
import subprocess

import pytest

import synth
from dawn_tool import cli
from dawn_tool.formats.rgd import RgdFile, RgdTable, WStr
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve
from dawn_tool.logs import WarningsLog, diagnose, launcher, store

CABECERA = """18:46:04.58   DARKCRUSADE started at 2026-11-30 18:46
18:46:04.58   OS NT 6.2, 2048MB Physical Memory
18:46:04.58   RUN-OPTIONS -nomovies
18:46:04.58   WORKING-DIR C:\\Juego
18:46:04.58   USER alguien
18:46:04.58
18:46:08.22   FILESYSTEM -- filepath failure, path does not exist 'Engine\\Locale\\spanish\\Data'
18:46:08.22   GAME -- Warning: Failed to map folder 'Engine\\Locale\\spanish\\Data'.
18:46:08.25   FE -- Loading front end.
"""


def _log(cuerpo: str, cierre: bool = True) -> str:
    return CABECERA + cuerpo + ("Application closed without errors\n" if cierre else "")


# =================================================================== lector


def test_lector_categorias_continuaciones_y_bloques():
    texto = _log(
        "18:46:56.06   LOCALIZER -- Failed to load file A.ucs due to overlapping range with B.ucs\n"
        "18:46:56.06   MOD -- Initializing Mod mimod, 1.0\n"
        "18:47:06.10   SetOwnVersionAndDataChecksums modName:x\n"
        "18:47:07.01   Lobby - LOE_PlayerCompleteStats received\n"
        "18:51:32.83   RENDER ANIM -- Art/EBPs/: Unable to open file!\n"
        "18:51:52.63   Error: D3DERR_INVALIDCALL\n"
        "   Desc: Invalid call\n"
        "   Call: [m_pStdTexture->LockRect( mip_level, &lockRect, &rect, flags )]\n"
        "18:55:00.00   MOD -- Shutting down Mod 'mimod'...\n"
        "18:55:01.00   MOD -- Initializing Mod dxp2, 1.0\n")
    log = WarningsLog.parse(texto)
    assert log.game == "DARKCRUSADE" and log.started.isoformat() == "2026-11-30T18:46:04"
    assert log.run_options == "-nomovies" and log.working_dir == "C:\\Juego"
    assert log.closed_ok
    cats = {e.category for e in log.entries}
    assert {"LOCALIZER", "MOD", "Lobby", "RENDER ANIM", "FILESYSTEM", ""} <= cats
    d3d = next(e for e in log.entries if "D3DERR" in e.message)
    assert len(d3d.extra) == 2 and d3d.extra[1].strip().startswith("Call:")
    assert [b.name for b in log.blocks] == ["mimod", "dxp2"]
    b = log.blocks[0]
    # la línea de LOCALIZER con la misma hora pertenece al mod que se inicia
    assert log.entries[b.start].category == "LOCALIZER" and b.shutdown and b.version == "1.0"
    assert not log.blocks[1].shutdown


def test_lector_pasa_la_medianoche():
    log = WarningsLog.parse("23:59:59.00   GAME -- A...\n00:00:05.00   GAME -- B...\n")
    assert log.entries[1].time - log.entries[0].time == pytest.approx(6.0)
    assert not log.closed_ok


# =================================================================== copias


def test_copia_con_fecha_sin_duplicar(tmp_path):
    juego = tmp_path / "juego"
    juego.mkdir()
    (juego / "Warnings.LOG").write_text(_log(""), encoding="latin-1")
    src = store.find_log(juego)
    assert src is not None
    a = store.archive(src)
    assert a.name == "warnings_2026-11-30_184604.log"
    assert store.archive(src) == a  # mismo contenido: no se duplica
    src.write_text(_log("18:50:00.00   GAME -- otra cosa\n"), encoding="latin-1")
    b = store.archive(src)
    assert b.name == "warnings_2026-11-30_184604_2.log"
    assert store.archived() == [b, a]
    assert a.read_text(encoding="latin-1") == _log("")


# =================================================================== reglas


def _rgd_con_texto(*ids: int) -> bytes:
    f = RgdFile()
    ui = RgdTable()
    for n, i in enumerate(ids):
        ui[f"t{n}"] = WStr(f"${i}")
    f.root["ui_ext"] = ui
    return f.to_bytes()


MOD = (
    [("UIName", "Mi Mod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
     ("ArchiveFile.1", ""), ("RequiredMod.1", "DXP2")],
    {
        "Data/attrib/ebps/marine.rgd": _rgd_con_texto(5000, 5001, 7000),
        "Data/attrib/ebps/tree/arbol_01.rgd": b"x",
        "Data/attrib/ebps/tree/arbol_02.rgd": b"x",
        "Data/attrib/abilities/poder.rgd": b"x",
        "Data/ai/tactics/raza.ai": b'Ability("poder")\n',
        "Data/ai/tactics/otra.ai": b'Ability("inventada")\n',
        "Data/scar/reglas.scar": b"function f()\nend\n",
        # textos: español con hueco y un archivo cuyo rango choca; inglés con más textos
        "Locale/Spanish/MiMod.ucs": synth.make_ucs([(5000, "uno"), (5002, "tres")]),
        "Locale/Spanish/Extra.ucs": synth.make_ucs([(5001, "dos")]),
        "Locale/English/MiMod.ucs": synth.make_ucs([(5000, "one"), (5001, "two"), (5002, "three"),
                                                    (5003, "four")]),
        "Locale/English/Extra.ucs": synth.make_ucs([(5001, "two")]),
    },
)

LOG_MOD = _log(
    "18:46:56.06   LOCALIZER -- Failed to load file MiMod\\Locale\\spanish\\Extra.ucs due to overlapping range "
    "with MiMod\\Locale\\spanish\\MiMod.ucs\n"
    "18:46:56.06   MOD -- Initializing Mod mimod, 2.0\n"
    "18:46:56.06   MOD -- Warning: Failed to load archive 'MiMod\\.sga'\n"
    "18:46:56.06   MOD -- Warning: Failed to load archive 'W40k\\W40kDataGOTY.sga'\n"
    "18:46:56.06   MOD -- Warning: Failed to open folder 'DXP2\\Locale\\spanish\\Data'.\n"
    "18:46:56.06   LOCALIZER -- Requested string ID '5001' does not exist!\n"
    "18:46:56.06   LOCALIZER -- Requested string ID '5001' does not exist!\n"
    "18:46:56.06   LOCALIZER -- Requested string ID '5003' does not exist!\n"
    "18:46:56.06   LOCALIZER -- Requested string ID '7000' does not fit in a valid key range!\n"
    "18:51:30.32   GAME -- Beginning skirmish mission '2p_bosque' (1 Computers)\n"
    "18:51:32.83   SIM -- Failed to load blueprint for data:attrib\\ebps\\tree\\arbol_03.rgd!\n"
    "18:51:32.83   RENDER ANIM -- Art/EBPs/: Unable to open file!\n"
    "18:51:33.43   GAME -- Initializing Team Colour Systems...\n"
    "18:51:52.63   GAME -- Preloading all models...\n"
    "18:51:52.63   Error: D3DERR_INVALIDCALL\n"
    "   Desc: Invalid call\n"
    "   Call: [m_pStdTexture->LockRect( mip_level, &lockRect, &rect, flags )]\n"
    "18:51:52.63   Error: D3DERR_INVALIDCALL\n"
    "   Call: [m_pStdTexture->LockRect( mip_level, &lockRect, &rect, flags )]\n"
    "18:52:26.65   GAME -- Applying Team Colours...\n"
    "18:52:30.00   SCAR ERROR Callstack:\n"
    "18:52:30.00   Lua data:scar/reglas.scar Ln 2 (f)\n"
    "18:52:30.00   GameObj::OnFatalScarError: [string \"data:scar/reglas.scar\"]:2: attempt to call global "
    "'Funcion_Rara' (a nil value)\n"
    "18:52:31.00   info is null:false bad ability name: poder\n"
    "18:52:31.00   info is null:false bad ability name: inventada\n"
    "18:52:32.00   WEIRD -- Could not frobnicate widget\n",
    cierre=False)


@pytest.fixture
def mod(tmp_path):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    idx = Index.build(resolve(g, "MiMod"))
    yield g, idx
    idx.close()


def _por_regla(diag):
    out = {}
    for f in diag.findings:
        out.setdefault(f.rule, []).append(f)
    return out


def test_reglas_con_el_mod(mod):
    g, idx = mod
    diag = diagnose(WarningsLog.parse(LOG_MOD), idx)
    r = _por_regla(diag)

    cierre = r["cierre"][0]
    assert cierre.severity == "error" and "SCAR" not in cierre.title and len(cierre.lines) == 10

    assert r["sga_vacio"][0].severity == "aviso"
    assert any(f.severity == "ruido" and "W40k\\W40kDataGOTY.sga" in f.details for f in r["carpeta"])

    # .ucs que choca: Extra.ucs (5001) cae dentro del rango 5000–5002 de MiMod.ucs y su texto se pierde
    rango = r["ucs_rango"][0]
    assert rango.severity == "error" and "5001" in rango.cause

    # 5001 y 5003 existen en inglés: le faltan a la traducción; 7000 no existe en ningún idioma
    trad = r["texto_sin_traducir"][0]
    assert trad.severity == "error" and trad.count == 3
    assert any("$5001: lo usa attrib/ebps/marine.rgd" in d and "English" in d for d in trad.details)
    assert "attrib/ebps/marine.rgd" in trad.files
    fuera = r["texto_fuera_de_rango"][0]
    assert fuera.details == ["$7000: lo usa attrib/ebps/marine.rgd — se puede agregar a "
                             "MiMod\\Locale\\Spanish\\MiMod.ucs"]

    arch = r["archivo"][0]
    assert arch.count == 2  # el blueprint y su «Unable to open file»
    assert "arbol_01.rgd" in arch.cause and "2p_bosque" in arch.cause
    assert "attrib/ebps/tree/arbol_01.rgd" in arch.files

    d3d = r["d3d"][0]
    assert d3d.count == 2 and "Preloading all models" in d3d.cause

    scar = r["scar"][0]
    assert scar.severity == "error" and "Funcion_Rara" in scar.cause
    assert scar.files == ["scar/reglas.scar"] and scar.count == 3

    ia = {f.title: f for f in r["ia"]}
    poder = next(f for t, f in ia.items() if "«poder»" in t)
    assert "ninguna unidad" in poder.cause and "ai/tactics/raza.ai" in poder.files
    inventada = next(f for t, f in ia.items() if "«inventada»" in t)
    assert "No existe attrib/abilities/inventada.rgd" in inventada.cause

    sin = r["sin_regla"][0]
    assert sin.lines == [LOG_MOD.splitlines().index("18:52:32.00   WEIRD -- Could not frobnicate widget") + 1]

    tiempos = r["tiempos"][0]
    assert any("Preloading all models" in d and "34.0 s" in d for d in tiempos.details)
    assert [f.severity for f in diag.findings] == sorted(
        (f.severity for f in diag.findings), key=["error", "aviso", "info", "ruido"].index)


def test_reglas_sin_indice_no_fallan():
    diag = diagnose(WarningsLog.parse(LOG_MOD))
    reglas = {f.rule for f in diag.findings}
    assert {"cierre", "archivo", "d3d", "scar", "ia", "sin_regla"} <= reglas


def test_cierre_normal_y_ucs_copia_del_juego(tmp_path):
    juego = tmp_path / "juego"
    synth.make_game(juego, extra_modules={"MiMod": (
        [("ModFolder", "MiMod"), ("Playable", "1"), ("DataFolder.1", "Data"), ("RequiredMod.1", "DXP2")],
        {"Locale/Spanish/W40k.ucs": synth.make_ucs([(1, "Marine")]), "Data/x.txt": b""})})
    idx = Index.build(resolve(juego, "MiMod"))
    diag = diagnose(WarningsLog.parse(_log(
        "18:46:56.06   LOCALIZER -- Failed to load file W40k\\Locale\\spanish\\W40k.ucs due to overlapping range "
        "with MiMod\\Locale\\spanish\\W40k.ucs\n"
        "18:46:56.06   MOD -- Initializing Mod mimod, 1.0\n")), idx)
    idx.close()
    r = _por_regla(diag)
    assert r["cierre"][0].severity == "info"
    rango = r["ucs_rango"][0]
    assert rango.severity == "info" and "Nada que hacer" in rango.action
    assert "sin_regla" not in r


def test_log_de_otro_mod(mod):
    _g, idx = mod
    diag = diagnose(WarningsLog.parse(_log("18:46:56.06   MOD -- Initializing Mod otro, 1.0\n")), idx)
    m = _por_regla(diag)["mod"][0]
    assert m.severity == "aviso" and "MiMod" in m.cause


# ================================================================= lanzador


class _Proc:
    def __init__(self, juego, escribir):
        self.juego, self.escribir = juego, escribir

    def wait(self):
        if self.escribir:
            (self.juego / "warnings.log").write_text(_log("18:50:00.00   GAME -- nuevo\n"), encoding="latin-1")
            t = os.path.getmtime(self.juego / "warnings.log") + 5
            os.utime(self.juego / "warnings.log", (t, t))
        return 0


def test_lanzador_guarda_el_log_anterior_y_el_nuevo(tmp_path):
    juego = synth.make_game(tmp_path / "juego")
    (juego / "warnings.log").write_text(_log("", cierre=True).replace("18:46", "10:00"), encoding="latin-1")
    llamadas = []

    def popen(cmd, cwd):
        llamadas.append((cmd, cwd))
        return _Proc(juego, True)

    estados = iter([False, True, False])  # antes de abrir: cerrado; después: aún abierto y luego cerrado
    ruta = launcher.run_and_collect(juego, "MiMod", popen=popen, running=lambda: next(estados), poll=0)
    cmd, cwd = llamadas[0]
    assert cmd[1:] == ["-modname", "MiMod", "-dev", "-nomovies"] and cwd == str(juego)
    assert cmd[0].lower().endswith("darkcrusade.exe")
    assert ruta is not None and "nuevo" in ruta.read_text(encoding="latin-1")
    assert len(store.archived()) == 2  # el anterior también quedó guardado


def test_lanzador_no_abre_dos_veces(tmp_path):
    juego = synth.make_game(tmp_path / "juego")
    from dawn_tool.errors import ConfigError
    with pytest.raises(ConfigError, match="ya está abierto"):
        launcher.run_and_collect(juego, "MiMod", popen=lambda *a, **k: None, running=lambda: True)


def test_lanzador_sin_log_nuevo(tmp_path):
    juego = synth.make_game(tmp_path / "juego")
    (juego / "warnings.log").write_text(_log(""), encoding="latin-1")
    assert launcher.run_and_collect(juego, "MiMod", popen=lambda *a, **k: _Proc(juego, False),
                                    running=lambda: False, grace=0, sleep=lambda _s: None) is None


def test_lanzador_espera_a_que_steam_relance_el_juego(tmp_path):
    # Con Steam abierto, darkcrusade.exe termina en el acto y Steam abre el juego unos segundos después.
    # Antes, el lanzador creía que el juego ya se había cerrado (y la prueba del paquete se desinstalaba).
    juego = synth.make_game(tmp_path / "juego")
    (juego / "warnings.log").write_text(_log("").replace("18:46", "10:00"), encoding="latin-1")
    t = [0.0]
    pasos = []

    def running():
        # cerrado al principio y durante 3 consultas; luego abierto 2; luego cerrado (el jugador salió)
        pasos.append(t[0])
        n = len(pasos)
        if n == 6:   # el juego relanzado escribe su log mientras está abierto
            (juego / "warnings.log").write_text(_log("") + "nuevo\n", encoding="latin-1")
            os.utime(juego / "warnings.log", (2e9, 2e9))
        return 5 <= n <= 6

    def sleep(s):
        t[0] += 5

    ruta = launcher.run_and_collect(juego, "MiMod", popen=lambda *a, **k: _Proc(juego, False), running=running,
                                    poll=5, grace=60, clock=lambda: t[0], sleep=sleep)
    assert ruta is not None and "nuevo" in ruta.read_text(encoding="latin-1")
    assert t[0] >= 15          # esperó a que apareciera el juego en vez de terminar enseguida


def test_game_running_no_falla(monkeypatch):
    def roto(*a, **k):
        raise OSError("sin tasklist")
    monkeypatch.setattr(subprocess, "run", roto)
    assert launcher.game_running() is False


# ================================================================== consola


def test_consola_errores(tmp_path, monkeypatch, capsys):
    g = synth.make_game(tmp_path / "juego", extra_modules={"MiMod": MOD})
    (g / "warnings.log").write_text(LOG_MOD, encoding="latin-1")
    monkeypatch.setenv("DAWN_GAME_DIR", str(g))
    monkeypatch.setenv("DAWN_MOD", "MiMod")
    assert cli.main(["errores"]) == 1  # hay errores
    out = capsys.readouterr().out
    assert "Copia guardada" in out and "[error] El juego no se cerró normalmente" in out
    assert "W40kDataGOTY" not in out  # el ruido se oculta por defecto
    assert cli.main(["errores", "--ruido", "--sin-mod", str(store.archived()[0])]) == 1
    assert "W40kDataGOTY" in capsys.readouterr().out


# ====================================================================== real


@pytest.mark.real
def test_log_real(game_dir):
    actual = store.find_log(game_dir)
    if actual is None:
        pytest.skip("no hay warnings.log en la carpeta del juego")
    log = WarningsLog.read(actual)
    assert log.entries and log.blocks
    diag = diagnose(log, find_refs=False)
    assert diag.findings
    # todas las líneas con hora quedan en alguna entrada
    con_hora = sum(1 for ln in actual.read_bytes().decode("latin-1").splitlines() if ln[:2].isdigit()
                   and ln[2:3] == ":")
    assert sum(1 for e in log.entries if e.stamp) == con_hora


def test_modulo_rechazado_por_el_juego(tmp_path):
    # líneas del log real del 2026-12-01: el UIName del parche tenía 39 caracteres
    (tmp_path / "DawnTool_DOW3G_Data_DC.module").write_bytes(
        b"[global]\r\nUIName = Dawn of War: 3rd Generation (Dawn Tool)\r\nModFolder = DawnTool_DOW3G_Data_DC\r\n")
    log = WarningsLog.parse(_log(
        "11:46:29.93   MOD -- (mod manager) Failed to read field from MOD definition file "
        "'DawnTool_DOW3G_Data_DC.module'\n"
        "11:46:29.93   GAME -- Unable to load MOD 'DawnTool_DOW3G_Data_DC' -- trying to use default MOD!\n"
        "11:46:29.93   MOD -- Initializing Mod dxp2, 1.0\n"))
    d = diagnose(log, game_dir=tmp_path)
    f = next(x for x in d.findings if x.rule == "mod_rechazado")
    assert "UIName tiene 39 caracteres (máximo 31)" in f.cause
    assert f.severity == "error" and "DawnTool_DOW3G_Data_DC.module" in f.title
    assert "Reparar el parche" in f.action and len(f.lines) == 2
    assert not any(x.rule == "sin_regla" for x in d.findings)


RUTA_VENERABLE = 'data:attrib\\sbps\\races\\inq\\venerable.rgd'


def test_requisito_a_algo_que_no_existe():
    lineas = [
        "16:51:03.74   MOD -- Fatal Data Error loading ResearchPrerequisite - research item 'inq_branch' does not exist!",
        "16:51:03.74   MOD -- Fatal Data Error loading RatioPrerequisite - entity 'inq_astra' does not exist!",
        f"16:51:03.74   MOD -- Fatal Data Error for squad '{RUTA_VENERABLE}' 'squad_requirement_ext' extension!",
        "16:51:03.74   WXP Mod Init -- Failed load for step: 'MOD Data Validation'",
        "16:51:03.74   GAME -- Failed to initialize MOD 'MiMod'!",
    ]
    d = diagnose(WarningsLog.parse(_log("".join(x + chr(10) for x in lineas), cierre=False)))
    f = next(x for x in d.findings if x.rule == "datos_fatales")
    assert f.severity == "error" and len(f.lines) == 5
    assert "venerable.rgd pide inq_branch (research item), inq_astra (entity)" in f.cause
    assert f.files == ["attrib/sbps/races/inq/venerable.rgd"] and "Quitar requisito" in f.action
    assert not any(x.rule == "sin_regla" for x in d.findings)


def test_cuelgue_al_salir():
    cuerpo = "".join(x + chr(10) for x in [
        "17:08:34.00   GAME -- Starting mission...",
        "17:20:57.42   GAME -- Ending mission (?)",
        "17:20:57.42   GAME -- Resetting SIM...",
        "17:20:57.42   MOD -- Shutting down Mod 'mimod'...",
    ])
    d = diagnose(WarningsLog.parse(_log(cuerpo, cierre=False)))
    f = next(x for x in d.findings if x.rule == "cierre")
    assert f.severity == "aviso" and f.title == "El juego se colgó al cerrarse"
    assert f.cause.startswith("La partida se jugó") and "menú principal" in f.action



def test_carpeta_de_sonido_sin_default(tmp_path):
    (tmp_path / "MiMod" / "Data" / "sound").mkdir(parents=True)
    (tmp_path / "Otro" / "Data" / "sound").mkdir(parents=True)
    (tmp_path / "Otro" / "Data" / "sound" / "_default.rat").write_bytes(b"rat")
    cuerpo = "".join(x + chr(10) for x in [
        "20:18:19.71   SOUND -- missing root default files for file Data:Sound",
        "20:18:21.46   SOUND -- missing root default files for file Data:Sound",
    ])
    d = diagnose(WarningsLog.parse(_log(cuerpo)), game_dir=tmp_path)
    f = next(x for x in d.findings if x.rule == "sonido_raiz")
    assert f.severity == "error" and f.count == 2 and "pitido" in f.cause and "Reparar el parche" in f.action
    assert f.details == ["MiMod\Data\sound no tiene _default.rat"]
    assert not any(x.rule == "sin_regla" for x in d.findings)
