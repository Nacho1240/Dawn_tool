# Especificación: `dawn_tool.formats.ucs`

Lector y escritor de archivos de texto `.ucs`. Tests: `tests/test_ucs.py` (no se borran ni se debilitan; se pueden agregar más).

## Datos reales que hay que respetar (ver `docs/REFERENCIA.md`)

- UTF-16 LE con BOM `FF FE`, líneas `ID<TAB>texto` terminadas en CRLF.
- Hay textos que empiezan o terminan con espacios, textos con tabuladores **dentro** y textos vacíos (`16025011<TAB>`). Se separa solo en el **primer** separador y **no se recorta nada**.
- Leer y volver a escribir sin cambios da un archivo **idéntico byte por byte**, también con LF, sin BOM, sin salto final, líneas en blanco o saltos mezclados.

## Interfaz

```python
@dataclass
class UcsLine:
    id: int | None        # None = línea en blanco
    text: str             # lo que sigue al separador ('' si no hay)
    newline: str          # "\r\n", "\n", "\r" o "" (última línea sin salto)
    sep: str = "\t"       # separador original: "\t", " " o "" (línea con solo el ID)
    id_raw: str | None = None   # dígitos originales si difieren de str(id) (ceros a la izquierda)

@dataclass
class UcsFile:
    lines: list[UcsLine]
    bom: bool = True

    @classmethod
    def parse(cls, data: bytes, source: str | None = None) -> "UcsFile": ...
    @classmethod
    def read(cls, path: str | os.PathLike) -> "UcsFile": ...
    @classmethod
    def new(cls, entries: Iterable[tuple[int, str]] = ()) -> "UcsFile": ...  # BOM y CRLF

    def to_bytes(self) -> bytes: ...
    def write(self, path) -> None: ...   # atómico: archivo temporal en la misma carpeta + os.replace

    def __len__(self) -> int: ...        # cantidad de líneas con ID (duplicados incluidos)
    def __contains__(self, id: int) -> bool: ...
    def get(self, id: int, default: str | None = None) -> str | None: ...   # primera aparición
    def to_dict(self) -> dict[int, str]: ...       # primera aparición gana
    def ids(self) -> set[int]: ...
    def duplicates(self) -> dict[int, list[int]]: ...   # id -> números de línea (desde 1), solo los repetidos
    def set_text(self, id: int, text: str) -> None: ...
    def remove(self, id: int) -> int: ...           # borra todas las apariciones; devuelve cuántas
```

## Reglas de lectura

1. BOM: `FF FE` → `bom=True`. Sin BOM se asume UTF-16 LE (`bom=False`). `FE FF` (big endian) → `FormatError` que diga que el juego usa UTF-16 LE.
2. Si el largo en bytes es impar o la decodificación falla → `FormatError` con `source` y `offset`. Si el archivo no tiene BOM y parece ASCII/UTF-8 (ningún byte `00` en los primeros 200 bytes), el mensaje dice que el archivo parece guardado en UTF-8/ANSI y que hay que guardarlo en UTF-16 LE.
3. Las líneas se separan conservando su terminador (`\r\n`, `\n` o `\r`). Una línea vacía es `UcsLine(id=None, text="", newline=...)`.
4. Una línea no vacía tiene que empezar con dígitos ASCII. Si no, `FormatError` con `line` (desde 1) y un mensaje que muestre el inicio de la línea. **No** hay líneas de continuación.
5. Tras los dígitos: si sigue `\t` o `" "`, ese único carácter es `sep` y el resto es `text`, sin tocar. Si no sigue nada, `sep=""` y `text=""`. Si sigue otro carácter → `FormatError`.
6. `id_raw` solo se llena si `str(int(digitos)) != digitos`.
7. `parse` de `b""` da un archivo sin líneas con `bom=False`; `parse(b"\xff\xfe")` da uno sin líneas con `bom=True`.

## Reglas de escritura y edición

- `to_bytes` concatena `id_raw or str(id)`, `sep`, `text` y `newline` de cada línea (las líneas en blanco son solo `newline`), codifica en UTF-16 LE y antepone el BOM si `bom`.
- `set_text`: el texto no puede contener `\r` ni `\n` (`ValueError`). Si el ID existe, cambia la **primera** aparición. Si no existe, agrega una línea al final con `sep="\t"` y el salto de línea más común del archivo (CRLF si no hay ninguno); si la última línea no tenía salto, primero se le pone ese salto.
- `new(entries)`: `bom=True`, cada línea con `\r\n`.
- Cuál de dos IDs repetidos usa el juego no está comprobado **[verificar]**: por ahora gana la primera aparición y `duplicates()` permite avisar.

## Rendimiento

`DOW3G.ucs` (4480 líneas) se lee y se escribe en menos de 0,5 s.

## Fuera de alcance

Buscar IDs libres, cruzar con el juego o con otros mods: eso es del gestor de `.ucs`, más adelante.
