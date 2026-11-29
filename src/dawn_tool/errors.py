"""Errores comunes de Dawn Tool.

Todos los mensajes van en español y deben decir la causa y, cuando se pueda,
qué hacer. Los módulos de formatos lanzan FormatError con la ruta y la
posición donde falló la lectura.
"""

from __future__ import annotations


class DawnToolError(Exception):
    """Base de todos los errores propios."""


class ConfigError(DawnToolError):
    """Falta configuración o la configuración no es válida."""


class FormatError(DawnToolError):
    """Un archivo no tiene el formato esperado.

    `source` es la ruta o nombre del archivo y `offset` la posición en bytes
    (o `line` el número de línea, desde 1, en formatos de texto).
    """

    def __init__(
        self,
        message: str,
        *,
        source: str | None = None,
        offset: int | None = None,
        line: int | None = None,
    ) -> None:
        self.message = message
        self.source = source
        self.offset = offset
        self.line = line
        super().__init__(str(self))

    def __str__(self) -> str:
        where = []
        if self.source:
            where.append(self.source)
        if self.line is not None:
            where.append(f"línea {self.line}")
        if self.offset is not None:
            where.append(f"byte {self.offset}")
        return f"{self.message} ({', '.join(where)})" if where else self.message
