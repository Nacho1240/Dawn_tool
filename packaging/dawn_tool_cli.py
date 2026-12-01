"""Entrada del ejecutable de consola (PyInstaller)."""

import multiprocessing

from dawn_tool.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
