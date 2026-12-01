# Ejecutable portable de Dawn Tool (PyInstaller, modo carpeta).
#
#   .venv\Scripts\pyinstaller packaging\dawn_tool.spec --noconfirm
#
# Deja en dist\DawnTool\ los dos programas, que comparten las bibliotecas:
#   DawnTool.exe          la interfaz (sin ventana de consola)
#   dawn-tool.exe         la consola (los mismos comandos que `dawn-tool`)
# La carpeta se puede copiar o comprimir tal cual; no hace falta Python.
# El modo carpeta arranca mucho más rápido que un solo .exe, que se descomprime cada vez.

import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SRC = os.path.join(ROOT, "src")

# Módulos de Qt que Dawn Tool no usa: fuera para que pese menos.
EXCLUDES = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DExtras", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQml", "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtNfc", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech", "PySide6.QtWebSockets", "PySide6.QtHttpServer", "PySide6.QtGraphs",
    "tkinter", "unittest", "pytest", "relic", "fs", "setuptools", "pkg_resources",
]


def analysis(script):
    return Analysis(
        [os.path.join(SPECPATH, script)],
        pathex=[SRC],
        hiddenimports=["OpenGL.platform.win32", "OpenGL.arrays.numpymodule", "OpenGL.arrays.ctypesarrays",
                       "OpenGL.arrays.numbers", "OpenGL.arrays.strings", "OpenGL.arrays.lists"],
        excludes=EXCLUDES,
        noarchive=False,
    )


a_gui = analysis("dawn_tool_gui.py")
a_cli = analysis("dawn_tool_cli.py")

exe_gui = EXE(PYZ(a_gui.pure), a_gui.scripts, [], exclude_binaries=True, name="DawnTool", console=False,
              upx=False)
exe_cli = EXE(PYZ(a_cli.pure), a_cli.scripts, [], exclude_binaries=True, name="dawn-tool", console=True,
              upx=False)

coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas, exe_cli, a_cli.binaries, a_cli.datas,
               upx=False, name="DawnTool")
