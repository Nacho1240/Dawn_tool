from pathlib import Path

import pytest

from dawn_tool import cli, config
from dawn_tool.errors import ConfigError


@pytest.fixture
def sin_env(monkeypatch):
    monkeypatch.delenv(config.ENV_GAME_DIR, raising=False)
    monkeypatch.delenv(config.ENV_MOD, raising=False)


def _juego_falso(base: Path) -> Path:
    base.mkdir(parents=True)
    (base / config.GAME_EXE).write_bytes(b"")
    (base / "DXP2.module").write_text("[global]\n")
    return base


def test_rutas_fuera_del_repositorio(tmp_path):
    # conftest redirige APPDATA y LOCALAPPDATA a carpetas temporales
    assert "Roaming" in str(config.config_path())
    assert config.backup_dir().parent == config.data_dir()
    assert config.cache_dir().parent == config.data_dir()


def test_sin_configuracion(sin_env):
    cfg = config.load()
    assert cfg.game_dir is None and cfg.mod is None
    with pytest.raises(ConfigError, match="No está configurada"):
        cfg.require_game_dir()


def test_guardar_y_cargar(sin_env, tmp_path):
    juego = _juego_falso(tmp_path / "Program Files (x86)" / "Dawn of War Dark Crusade ñ")
    p = config.save(config.Config(game_dir=juego, mod="DOW3G_Data_DC"))
    assert p == config.config_path() and p.is_file()
    cfg = config.load()
    assert cfg.game_dir == juego
    assert cfg.mod == "DOW3G_Data_DC"
    assert cfg.require_game_dir() == juego


def test_entorno_tiene_prioridad(sin_env, tmp_path, monkeypatch):
    config.save(config.Config(game_dir=tmp_path / "a", mod="ModA"))
    monkeypatch.setenv(config.ENV_GAME_DIR, str(tmp_path / "b"))
    monkeypatch.setenv(config.ENV_MOD, "ModB")
    cfg = config.load()
    assert cfg.game_dir == tmp_path / "b" and cfg.mod == "ModB"


def test_toml_invalido(sin_env):
    p = config.config_path()
    p.parent.mkdir(parents=True)
    p.write_text("game_dir = [sin cerrar", encoding="utf-8")
    with pytest.raises(ConfigError, match="no es TOML válido"):
        config.load()


def test_carpeta_que_no_es_el_juego(sin_env, tmp_path):
    with pytest.raises(ConfigError, match="no parece una instalación"):
        config.Config(game_dir=tmp_path).require_game_dir()


def test_bibliotecas_de_steam(tmp_path):
    steam = tmp_path / "Steam"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n\t}\n'
        '\t"1"\n\t{\n\t\t"path"\t\t"D:\\\\Juegos\\\\SteamLibrary"\n\t}\n}\n',
        encoding="utf-8",
    )
    libs = config.steam_libraries(steam)
    assert libs == [steam, Path("C:\\Program Files (x86)\\Steam"), Path("D:\\Juegos\\SteamLibrary")]


def test_cli_config(sin_env, tmp_path, capsys):
    juego = _juego_falso(tmp_path / "juego")
    assert cli.main(["config", "--juego", str(juego), "--mod", "MiMod.module"]) == 0
    out = capsys.readouterr().out
    assert "Configuración guardada" in out
    assert "Aviso: no existe MiMod.module" in out
    assert config.load().mod == "MiMod"


@pytest.mark.real
def test_juego_real_es_valido(game_dir):
    assert config.is_game_dir(game_dir)
