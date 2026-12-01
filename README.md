# Dawn Tool

Herramienta con interfaz para hacer mods de **Warhammer 40,000: Dawn of War – Dark Crusade**: editar el daño de las unidades, revisar texturas con un visor 3D, interpretar los errores del log, clonar unidades, gestionar los textos `.ucs`, empaquetar el mod y más.

Están hechas las 9 etapas del plan: mod de parches con recetas, editor de daño y edición masiva, visor de herencia (también de los `.lua`), revisor de texturas y visor 3D, intérprete de `warnings.log` con lanzador de pruebas e historial, gestor de textos, asistente de traducción, comparación de versiones, detector de conflictos, empaquetador con SGA, árbol tecnológico con editor (requisitos y exclusiones), clonado y trasplante entre mods, y revisión de archivos dañados. Los detalles están en [`CHANGELOG.md`](CHANGELOG.md) y el plan en [`docs/PLAN.md`](docs/PLAN.md).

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

## Ejecutable portable

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\pyinstaller.exe packaging\dawn_tool.spec --noconfirm
```

Deja en `dist\DawnTool\` la interfaz (`DawnTool.exe`) y la consola (`dawn-tool.exe`), que comparten las bibliotecas (unos 165 MB). La carpeta se copia o se comprime tal cual; no hace falta Python.

Los tests marcados `real` leen archivos del juego instalado y solo corren si `DAWN_GAME_DIR` está definida. El resto usa archivos sintéticos (`tests/synth.py`).

Licencia: GPL-3.0-or-later.
