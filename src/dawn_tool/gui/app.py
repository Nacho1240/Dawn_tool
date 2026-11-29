"""Punto de entrada de la interfaz: `dawn-tool-gui` o `python -m dawn_tool.gui.app`."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> int:
    multiprocessing.freeze_support()  # necesario con PyInstaller: la búsqueda usa procesos
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("Falta PySide6. Instálalo con: pip install -e \".[gui]\"", file=sys.stderr)
        return 1
    from dawn_tool.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Dawn Tool")
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
