# Especificación: `dawn_tool.formats.module`

Lector y editor de archivos `.module`. Solo interpreta el texto: resolver variables (`%LOCALE%`…) y la cadena de `RequiredMod` es trabajo de `index/resolver.py`, que no entra aquí. Tests: `tests/test_module.py`.

## Datos reales (ver `docs/REFERENCIA.md`, secciones 0 y 3)

- ASCII, sin BOM, CRLF, una sección `[global]`, `Clave = valor` con espacios alrededor del `=`.
- Comentarios con `;;`. Una clave comentada (`;;RequiredMod.1 = W40k`) es un comentario, no una clave.
- Listas numeradas: `DataFolder.N`, `ArchiveFile.N`, `RequiredMod.N`. **El orden importa: el índice más bajo tiene prioridad.**
- Valores vacíos válidos: `TextureIcon =`, `ArchiveFile.1 =`.
- Claves sin distinguir mayúsculas; los valores también varían (`W40K` y `W40k`).
- Valores con `$` (`UIName = $550000`, un ID de `.ucs`), `%VARIABLE%` y `\`.

## Interfaz

```python
@dataclass(frozen=True)
class ModuleIssue:
    line: int          # desde 1 (0 si no corresponde a una línea)
    severity: str      # "aviso" o "error"
    message: str       # en español, con la causa y qué hacer

class ModuleFile:
    @classmethod
    def parse(cls, data: bytes, *, name: str = "", source: str | None = None) -> "ModuleFile": ...
    @classmethod
    def read(cls, path) -> "ModuleFile": ...          # name = nombre del archivo sin .module
    def to_bytes(self) -> bytes: ...
    def write(self, path) -> None: ...                # atómico (temporal + os.replace)

    name: str
    issues: list[ModuleIssue]

    def get(self, key: str, default: str | None = None) -> str | None: ...   # sin distinguir mayúsculas, en [global]
    def set(self, key: str, value: str) -> None: ...
    def keys(self) -> list[str]: ...                 # claves de [global] en orden, con su escritura original
    def numbered(self, base: str) -> list[tuple[int, str]]: ...   # [(N, valor)], ordenado por N, incluye vacíos

    # atajos (None si la clave no está)
    ui_name: str | None          # propiedad
    description: str | None
    dll_name: str | None
    mod_folder: str | None
    mod_version: str | None
    playable: bool | None        # "1" → True, "0" → False, otra cosa → None y un aviso
    data_folders: list[str]      # numbered("DataFolder"), sin valores vacíos
    archive_files: list[str]     # numbered("ArchiveFile"), sin vacíos
    required_mods: list[str]     # numbered("RequiredMod"), sin vacíos
```

## Reglas

1. **Texto:** UTF-8 (`utf-8-sig` si trae BOM). Si no se puede decodificar, cp1252. Se guarda la codificación para escribir igual.
2. **Ida y vuelta:** el archivo se guarda como lista de líneas crudas, con su terminador. `to_bytes()` sin cambios devuelve exactamente los bytes leídos (con o sin BOM, CRLF o LF, sin salto final).
3. **Clasificación de cada línea** (ignorando espacios al inicio):
   - vacía;
   - comentario si empieza con `;` o `#`;
   - sección `[nombre]`;
   - clave si tiene `=`: la clave es lo de antes del primer `=`, sin espacios a los lados; el valor es lo de después, sin espacios a los lados;
   - otra cosa → aviso "línea no reconocida", y la línea se conserva.
4. **Comentarios al final de la línea** (`Clave = valor ;; nota`): no se sabe si el juego los acepta **[verificar]**. El valor queda entero (`valor ;; nota`) y se agrega un aviso que diga que puede que el juego lea el comentario como parte del valor.
5. **Secciones:** las claves cuentan si están en `[global]` (sin distinguir mayúsculas). Una clave antes de cualquier sección o en otra sección → aviso, y `get` no la ve. Si no hay `[global]` → error.
6. **Claves repetidas:** gana la **primera** aparición **[verificar]**, con un aviso que nombre ambas líneas.
7. **Listas numeradas:** una clave `Base.N` con N entero. `numbered` ordena por N y, si hay N repetidos, se queda con el primero (y el aviso del punto 6). Avisos:
   - Saltos en la numeración (1, 2, 4): "falta DataFolder.3; no se sabe si el juego sigue leyendo después de un hueco" **[verificar]**.
   - Valor vacío en `ArchiveFile`/`DataFolder`/`RequiredMod`: "ArchiveFile.1 está vacío; el juego intenta cargar '<ModFolder>\.sga' y deja un aviso en warnings.log. Se puede borrar la línea." (comprobado en el log real).
   - `RequiredMod` igual a `DXP3`: el mod parece de Soulstorm y Dawn Tool está pensado para Dark Crusade.
8. **`set`:**
   - Si la clave existe, reemplaza solo el valor de la primera aparición y conserva el resto de la línea: la escritura de la clave, los espacios alrededor del `=` y el terminador.
   - Si no existe, agrega `Clave = valor` al final de `[global]`, después de su última línea de clave, con el terminador más común del archivo.
   - El valor no puede tener saltos de línea (`ValueError`).
9. Los mensajes de los avisos van en español y nombran la clave y la línea.

## Fuera de alcance

Resolver `%LOCALE%` y las otras variables, buscar los mods requeridos y decidir la prioridad entre carpetas y archivos: eso es del resolver.
