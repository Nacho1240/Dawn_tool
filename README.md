# Dawn Tool

Herramienta con interfaz para hacer mods de **Warhammer 40,000: Dawn of War – Dark Crusade**: editar el daño de las unidades, revisar texturas con un visor 3D, interpretar los errores del log, clonar unidades, gestionar los textos `.ucs`, empaquetar el mod y más.

En desarrollo. Ya están las etapas 1 a 4, casi toda la 5 y la 6: mod de parches con recetas, edición masiva, diccionario que aprende, color de equipo, búsqueda en todo el mod, editor de daño, visor de herencia, revisor de texturas, visor 3D, intérprete de `warnings.log` y lanzador de pruebas. Los detalles están en [`CHANGELOG.md`](CHANGELOG.md) y el plan en [`docs/PLAN.md`](docs/PLAN.md).

Este repositorio no incluye archivos del juego. Para usar la herramienta necesitas tener Dark Crusade instalado.

## Desarrollo

Requiere Python 3.12 en Windows.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"     # ".[dev,gui]" para la interfaz
.\.venv\Scripts\dawn-tool.exe config --juego "C:\ruta\a\Dawn of War Dark Crusade" --mod NombreDelModule
.\.venv\Scripts\python.exe -m pytest
```

Uso:

```powershell
.\.venv\Scripts\dawn-tool-gui.exe                       # interfaz: resumen del mod, archivos y búsqueda
.\.venv\Scripts\dawn-tool.exe indexar                   # orígenes del mod y problemas encontrados
.\.venv\Scripts\dawn-tool.exe buscar "weapon\chaos_bolter" --carpeta attrib/ebps
.\.venv\Scripts\dawn-tool.exe buscar 0.45 --numero --carpeta attrib/weapon
.\.venv\Scripts\dawn-tool.exe versiones attrib/weapon/chaos_bolter.rgd
.\.venv\Scripts\dawn-tool.exe diccionario               # cuántos campos de los RGD tienen nombre; aprende nombres
.\.venv\Scripts\dawn-tool.exe errores                   # interpreta el último warnings.log (causa y qué hacer)
.\.venv\Scripts\dawn-tool.exe lanzar                    # abre el juego con el mod y analiza el log al cerrarlo
```

La configuración se guarda en `%APPDATA%\DawnTool\config.toml`, y la caché, los respaldos y las copias de `warnings.log` en `%LOCALAPPDATA%\DawnTool`, fuera del repositorio. Las variables de entorno `DAWN_GAME_DIR` y `DAWN_MOD` tienen prioridad sobre el archivo.

Los tests marcados `real` leen archivos del juego instalado y solo corren si `DAWN_GAME_DIR` está definida. El resto usa archivos sintéticos (`tests/synth.py`).

Licencia: GPL-3.0-or-later.
