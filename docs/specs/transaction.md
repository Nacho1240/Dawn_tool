# Especificación: `dawn_tool.safety.transaction`

Toda herramienta que escriba en el mod lo hace con un `ChangePlan`: primero vista previa, después aplicar con respaldo automático, y opción de deshacer. Es la regla 3 de `CLAUDE.md`. Tests: `tests/test_transaction.py`.

## Interfaz

```python
class ChangeKind(StrEnum):
    CREATE = "crear"
    MODIFY = "modificar"
    DELETE = "borrar"
    UNCHANGED = "sin cambios"

@dataclass(frozen=True)
class ChangePreview:
    path: Path              # absoluta
    rel: str                # relativa a root, con '/'
    kind: ChangeKind
    old_size: int | None    # None si no existía
    new_size: int | None    # None si se borra
    diff: str | None        # diff unificado si ambos lados son texto; None si es binario o muy grande

class ChangePlan:
    def __init__(self, root: Path | str, description: str) -> None: ...
    root: Path
    description: str
    def write(self, path: Path | str, data: bytes) -> None: ...   # path relativo a root o absoluto dentro de root
    def delete(self, path: Path | str) -> None: ...
    def preview(self) -> list[ChangePreview]: ...                # NO escribe nada en ningún lado
    def apply(self, *, backup_root: Path | None = None) -> "Transaction": ...

@dataclass
class TransactionFile:
    rel: str
    existed: bool
    before_sha256: str | None
    after_sha256: str | None      # None si se borró

class Transaction:
    id: str                 # 'AAAAMMDD-HHMMSS-xxxx' (hora local + 4 hex al azar); ordenable
    description: str
    root: Path
    created: str            # ISO 8601
    status: str             # "aplicada", "revertida" (falló y se revirtió) o "deshecha"
    backup_dir: Path
    files: list[TransactionFile]
    def undo(self, *, force: bool = False) -> None: ...

def list_transactions(backup_root: Path | None = None) -> list[Transaction]: ...   # más reciente primero
def load_transaction(id: str, backup_root: Path | None = None) -> Transaction: ...

class TransactionError(DawnToolError): ...
class ConflictError(TransactionError):
    files: list[str]        # rutas relativas cambiadas desde que se aplicó
```

`backup_root` por defecto: `dawn_tool.config.backup_dir()`, que está en `%LOCALAPPDATA%\DawnTool\backups`, **nunca** dentro del mod.

## Reglas del plan

1. Las rutas relativas se resuelven contra `root`. Una ruta que, ya resuelta, queda fuera de `root` → `ValueError`. Las mayúsculas se comparan con `os.path.normcase`.
2. La misma ruta dos veces en un plan, aunque cambien las mayúsculas → `ValueError`.
3. `delete` de un archivo que no existe → `ValueError`. `delete` de una carpeta → `ValueError`.
4. `preview()`:
   - El tipo de cambio se calcula comparando con el disco en ese momento. Contenido igual → `UNCHANGED`.
   - **Texto:** si los datos empiezan con el BOM `FF FE` se decodifican como UTF-16. Si no, si no tienen bytes `00`, como UTF-8, o como cp1252 si UTF-8 falla. Lo demás es binario.
   - El diff (`difflib.unified_diff`, con encabezados `antes/<rel>` y `después/<rel>`) solo se calcula si ambos lados son texto y miden menos de 2 MB. Al crear, el lado de antes está vacío; al borrar, el de después.
   - El orden es el mismo en que se agregaron los cambios.

## Reglas de `apply`

1. Si todos los cambios son `UNCHANGED` → `ValueError("no hay cambios que aplicar")`.
2. Crea `backup_root/<id>/` con:
   - `manifest.json`: `id`, `description`, `root`, `created`, `status`, `files` y `created_dirs`.
   - `files/<rel>`: copia de cada original que se modifica o se borra.
   Primero se escribe el manifiesto con el estado `"en curso"`.
3. Cada escritura va primero a un temporal en la misma carpeta de destino y después se mueve con la función de módulo **`_replace(src, dst)`** (envuelve `os.replace`). **Todas** las sustituciones y los borrados de la fase de aplicar pasan por `_replace` o `_remove(path)` (envuelve `os.remove`), para que los tests puedan provocar fallos. La reversión automática y `undo` **no** usan `_replace` ni `_remove`, sino `os.replace` y `os.remove` directamente, para que un fallo provocado en la escritura no impida revertir.
4. Las carpetas que no existían se crean y se anotan en `created_dirs`.
5. **Si algo falla a mitad de camino:** se restauran los originales ya cambiados, se borran los archivos creados y las carpetas creadas vacías, se borran los temporales, el manifiesto pasa a `"revertida"` y se lanza `TransactionError` con la causa encadenada. Si el error es `PermissionError` y el archivo tiene el atributo de solo lectura, el mensaje lo dice.
6. Al terminar bien, el estado es `"aplicada"` y se anotan los SHA-256 de antes y después.
7. Los cambios `UNCHANGED` no se respaldan ni se escriben, y no aparecen en `files`.

## Reglas de `undo`

1. Solo si el estado es `"aplicada"`; si no → `TransactionError`.
2. Antes de tocar nada, compara el estado actual de cada archivo con `after_sha256`: si existe y con qué hash. Si algo cambió → `ConflictError` con la lista de archivos y **sin cambiar nada**. Con `force=True` se restaura igual.
3. Restaura los originales, borra los archivos creados, borra las carpetas de `created_dirs` que hayan quedado vacías (de la más profunda a la menos) y deja el estado en `"deshecha"`.
4. `load_transaction` y `list_transactions` leen los manifiestos. Un manifiesto ilegible se salta en `list_transactions` y da `TransactionError` en `load_transaction`.

## Notas

- Las fechas de modificación de los archivos restaurados no tienen que coincidir; el contenido sí, byte por byte.
- No se usan enlaces simbólicos (en Windows requieren privilegios).
