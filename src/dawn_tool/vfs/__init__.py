"""Sistema de archivos virtual: rutas normalizadas y orígenes de archivos."""

from dawn_tool.vfs.paths import normalize
from dawn_tool.vfs.source import Entry, FolderSource, Source

__all__ = ["Entry", "FolderSource", "Source", "normalize"]
