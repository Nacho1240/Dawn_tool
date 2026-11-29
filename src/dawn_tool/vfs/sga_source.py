"""Source basado en un archivo SGA."""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import BinaryIO, Iterator

from dawn_tool.formats.sga import SgaArchive, SgaFile
from dawn_tool.vfs.paths import normalize
from dawn_tool.vfs.source import Entry, SourceKind


def _original(f: SgaFile) -> str:
    return f.path if f.drive == "data" else f"{f.drive}:{f.path}"


class SgaSource:
    """Archivo `.sga` que pertenece a un módulo. No abre nada hasta que se usa."""

    kind: SourceKind = "sga"

    def __init__(self, module: str, location: Path | str) -> None:
        self.module = module
        self.location = Path(location)
        self._archive: SgaArchive | None = None
        self._by_original: dict[str, SgaFile] | None = None
        self._lock = threading.Lock()

    @property
    def label(self) -> str:
        return f"{self.module} › {self.location.name}"

    def __repr__(self) -> str:
        return f"SgaSource({self.module!r}, {str(self.location)!r})"

    def exists(self) -> bool:
        return self.location.is_file()

    def archive(self) -> SgaArchive:
        with self._lock:
            if self._archive is None:
                self._archive = SgaArchive.open(self.location)
            return self._archive

    def _originals(self) -> dict[str, SgaFile]:
        if self._by_original is None:
            self._by_original = {_original(f): f for f in self.archive().files()}
        return self._by_original

    def entries(self) -> Iterator[Entry]:
        if not self.exists():
            return
        mapa: dict[str, SgaFile] = {}
        for f in self.archive().files():
            orig = _original(f)
            mapa[orig] = f
            yield Entry(path=normalize(f.path), original=orig, size=f.size, source=self, mtime_ns=None)
        self._by_original = mapa

    def read(self, entry: Entry) -> bytes:
        f = self._originals().get(entry.original)
        if f is None:
            raise KeyError(f"'{entry.original}' no existe en {self.location.name}.")
        return self.archive().read(f)

    def open(self, entry: Entry) -> BinaryIO:
        return io.BytesIO(self.read(entry))

    def close(self) -> None:
        with self._lock:
            if self._archive is not None:
                self._archive.close()
                self._archive = None
