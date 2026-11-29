"""Orígenes de archivos.

Un Source es una carpeta de datos suelta o un archivo SGA que pertenece a un
módulo. El indexador solo ve Sources: no abre formatos por su cuenta. El orden
de prioridad entre Sources lo decide el indexador, no el Source.

Regla: `entries()` solo da metadatos y debe ser barato; el contenido se lee
con `read()` cuando se pide.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Iterator, Literal, Protocol, runtime_checkable

from dawn_tool.vfs.paths import normalize

SourceKind = Literal["folder", "sga"]


@dataclass(frozen=True, eq=False)
class Entry:
    """Un archivo visto desde un Source.

    path: ruta normalizada relativa a la raíz de datos ('attrib/weapon/x.rgd').
    original: la misma ruta con las mayúsculas y separadores originales, con '/'.
    size: tamaño en bytes del contenido (descomprimido, en un SGA).
    mtime_ns: fecha de modificación si el origen la da barata; None si no.
    """

    path: str
    original: str
    size: int
    source: "Source" = field(repr=False)
    mtime_ns: int | None = None

    def read(self) -> bytes:
        return self.source.read(self)


@runtime_checkable
class Source(Protocol):
    module: str
    """Nombre del módulo al que pertenece (como en el .module: 'DOW3G_Assets')."""

    kind: SourceKind

    location: Path
    """Carpeta o archivo .sga en disco."""

    @property
    def label(self) -> str:
        """Texto corto para la interfaz: 'DOW3G_Assets › Data' o 'DXP2 › DXP2Data.sga'."""
        ...

    def entries(self) -> Iterator[Entry]: ...

    def read(self, entry: Entry) -> bytes: ...

    def open(self, entry: Entry) -> BinaryIO: ...


class FolderSource:
    """Carpeta de datos suelta (por ejemplo `DOW3G_Assets\\Data`)."""

    kind: SourceKind = "folder"

    def __init__(self, module: str, location: Path | str) -> None:
        self.module = module
        self.location = Path(location)

    @property
    def label(self) -> str:
        return f"{self.module} › {self.location.name}"

    def __repr__(self) -> str:
        return f"FolderSource({self.module!r}, {str(self.location)!r})"

    def exists(self) -> bool:
        return self.location.is_dir()

    def entries(self) -> Iterator[Entry]:
        """Recorre la carpeta con os.scandir. Si no existe, no da nada."""
        if not self.exists():
            return
        stack: list[tuple[str, str]] = [(str(self.location), "")]
        while stack:
            folder, rel = stack.pop()
            try:
                it = os.scandir(folder)
            except OSError:
                continue
            with it:
                for de in it:
                    orig = f"{rel}/{de.name}" if rel else de.name
                    try:
                        if de.is_dir(follow_symlinks=False):
                            stack.append((de.path, orig))
                        elif de.is_file(follow_symlinks=False):
                            st = de.stat(follow_symlinks=False)
                            yield Entry(
                                path=normalize(orig),
                                original=orig,
                                size=st.st_size,
                                source=self,
                                mtime_ns=st.st_mtime_ns,
                            )
                    except OSError:
                        continue

    def disk_path(self, entry: Entry) -> Path:
        return self.location.joinpath(*entry.original.split("/"))

    def read(self, entry: Entry) -> bytes:
        return self.disk_path(entry).read_bytes()

    def open(self, entry: Entry) -> BinaryIO:
        return open(self.disk_path(entry), "rb")
