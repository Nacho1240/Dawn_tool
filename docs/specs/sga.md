# Especificación: `dawn_tool.formats.sga` y `dawn_tool.vfs.sga_source`

Lector perezoso de archivos SGA v2 (Dark Crusade) y su adaptador como `Source` del indexador. Solo lectura: la escritura va en la etapa 5. Tests: `tests/test_sga.py`.

La distribución exacta del formato está en `docs/REFERENCIA.md`, sección 5, "SGA", y comprobada con `DXP2Data.sga`. `tests/synth.py::make_sga` genera archivos con esa misma distribución. Código propio: no copiar MAK-Relic-Tool ni ningún otro.

## Requisito principal

Abrir el archivo lee **solo** la cabecera y el índice. El contenido de cada archivo se lee y se descomprime cuando se pide. Abrir `DXP2Data.sga` (354 MB, 7644 archivos) tiene que tardar menos de 2 s y usar menos de 100 MB de memoria (medido con `tracemalloc`). La biblioteca de MAK usa 1,1 GB.

## Interfaz: `dawn_tool/formats/sga.py`

```python
STORE, ZLIB_BUFFER, ZLIB_STREAM = 0, 16, 32

@dataclass(frozen=True)
class SgaFile:
    path: str          # ruta dentro de la unidad, con '/', mayúsculas originales: 'art/fx/dehamr.rsh'
    drive: str         # alias de la unidad: 'data'
    storage: int       # 0, 16 o 32 (otros valores se conservan; fallan al leer)
    offset: int        # posición ABSOLUTA en el .sga donde empiezan los datos (tras el preámbulo de 264 B)
    packed_size: int
    size: int          # tamaño descomprimido

class SgaArchive:
    def __init__(self, stream: BinaryIO, *, source: str = "<flujo>", owns_stream: bool = False) -> None: ...
    @classmethod
    def open(cls, path: str | os.PathLike) -> "SgaArchive": ...     # abre el archivo y es su dueño
    def close(self) -> None: ...
    def __enter__(self) -> "SgaArchive": ...
    def __exit__(self, *exc) -> None: ...

    name: str                      # nombre interno ('DXP2Data')
    version: tuple[int, int]       # (2, 0)
    drives: list[str]              # alias en orden: ['data']

    def files(self) -> list[SgaFile]: ...                 # orden del índice
    def find(self, path: str, drive: str | None = None) -> SgaFile | None: ...
    def read(self, f: SgaFile | str, *, verify: bool = False) -> bytes: ...
    def preamble(self, f: SgaFile) -> tuple[str, int, int]: ...   # (nombre, mtime unix, crc32)
    def verify_header(self) -> bool: ...     # MD5 de la cabecera
    def verify_file(self) -> bool: ...       # MD5 del archivo completo, leído por bloques de 1 MB
```

## Comportamiento

1. **Validación al abrir** (cada error es un `FormatError` con `source` y `offset`):
   - Firma distinta de `_ARCHIVE` → "no es un archivo SGA".
   - Versión distinta de 2.0 → mensaje con la versión encontrada, que diga que Dark Crusade usa 2.0 y que la 4 es de Company of Heroes y la 5 de Dawn of War II.
   - Archivo más corto que la cabecera, posiciones del índice fuera de la cabecera, o rangos de carpetas o archivos que se salen de las tablas → error que lo diga.
   - No se valida la MD5 al abrir: es lenta. Para eso están `verify_header` y `verify_file`.
2. **Rutas:** se arman recorriendo cada unidad desde su carpeta raíz. Los nombres de carpeta son rutas completas con `\`: se pasan a `/`. La carpeta raíz se llama `''`. `path` = `carpeta/nombre`, o solo `nombre` en la raíz. Se conservan las mayúsculas originales.
3. **`find`:** compara con `dawn_tool.vfs.paths.normalize` (sin mayúsculas, `\` o `/`, acepta el prefijo `data:`). Sin `drive`, busca en todas las unidades en orden. Se construye un diccionario una sola vez, la primera vez que se usa.
4. **`read`:**
   - Acepta un `SgaFile` o una ruta (que pasa por `find`). Una ruta inexistente → `KeyError` con un mensaje en español.
   - Almacenamiento 0: devuelve los bytes tal cual.
   - Almacenamiento 16 o 32: `zlib.decompress`. Si zlib falla y `packed_size == size`, devuelve los bytes tal cual.
   - Otro almacenamiento → `FormatError`.
   - Si el resultado no mide `size` → `FormatError`.
   - Con `verify=True`, compara el CRC32 del resultado con el del preámbulo; si no coincide → `FormatError`.
5. **Hilos:** cada `seek` y lectura sobre el flujo va protegida con un `threading.Lock`, porque la interfaz va a leer desde varios hilos.
6. **Rendimiento:** el índice se lee de una sola vez (`read(tamaño de cabecera)`) y se interpreta con `struct.unpack_from` / `iter_unpack`. No se hace un `seek` por archivo al abrir.

## Interfaz: `dawn_tool/vfs/sga_source.py`

```python
class SgaSource:          # cumple el Protocol dawn_tool.vfs.source.Source
    kind = "sga"
    def __init__(self, module: str, location: Path | str) -> None: ...   # no abre nada todavía
    module: str
    location: Path
    @property
    def label(self) -> str: ...        # 'DXP2 › DXP2Data.sga'
    def exists(self) -> bool: ...
    def archive(self) -> SgaArchive: ...   # se abre al primer uso y se reutiliza
    def entries(self) -> Iterator[Entry]: ...   # Entry(path=normalize(f.path), original=f.path, size=f.size, source=self, mtime_ns=None)
    def read(self, entry: Entry) -> bytes: ...
    def open(self, entry: Entry) -> BinaryIO: ...   # io.BytesIO(read)
    def close(self) -> None: ...
```

- Si el `.sga` no existe, `entries()` no da nada y no falla, igual que `FolderSource`. Los `ArchiveFile` del `.module` pueden apuntar a archivos que no existen (`W40kDataGOTY.sga` en Steam).
- Con varias unidades, `original` lleva el alias delante solo si el alias no es `data`: `'attrib:...'`. Las unidades que no se llamen `data` todavía no se han visto en Dark Crusade **[verificar]**.
- `read` busca el `SgaFile` con un diccionario interno `original → SgaFile`, construido en `entries()`.
