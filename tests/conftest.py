"""Configuración común de los tests.

- Los tests marcados `real` usan archivos del juego instalado. Se saltan si la
  variable DAWN_GAME_DIR no está definida o no apunta a una carpeta. Nunca
  copian archivos del juego al repositorio: leen en su lugar o escriben en
  tmp_path.
- Todos los tests corren con APPDATA y LOCALAPPDATA apuntando a carpetas
  temporales, para no tocar la configuración ni los respaldos reales.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # para `import synth`

_GAME = os.environ.get("DAWN_GAME_DIR")
_GAME_OK = bool(_GAME) and Path(_GAME).is_dir()


def pytest_collection_modifyitems(config, items):
    if _GAME_OK:
        return
    skip = pytest.mark.skip(reason="DAWN_GAME_DIR no está definida o no existe")
    for item in items:
        if "real" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _aislar_appdata(tmp_path_factory, monkeypatch):
    base = tmp_path_factory.mktemp("appdata")
    monkeypatch.setenv("APPDATA", str(base / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(base / "Local"))


@pytest.fixture
def game_dir() -> Path:
    """Carpeta real de Dark Crusade (solo en tests marcados `real`)."""
    if not _GAME_OK:
        pytest.skip("DAWN_GAME_DIR no está definida o no existe")
    return Path(_GAME)


@pytest.fixture
def mak_sga():
    """Lector SGA v2 de MAK-Relic-Tool, solo como referencia para comparar."""
    mod = pytest.importorskip("relic.sga.v2", reason="relic-tool-sga-v2 no instalado (extra dev)")
    return mod.EssenceFSHandler


@pytest.fixture
def mak_chunky():
    """Lector chunky v1.1 de MAK-Relic-Tool, solo como referencia para comparar."""
    mod = pytest.importorskip("relic.chunky.v1.serialization", reason="relic-tool-chunky no instalado (extra dev)")
    return mod.chunky_fs_serializer
