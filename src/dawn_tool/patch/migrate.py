"""Traer al mod de parches los cambios que se hicieron directo en el mod original.

Antes del mod de parches (etapa 2), el editor de daño escribía en la carpeta de
datos del mod. Esas escrituras quedaron como transacciones aplicadas. Mover una:

1. Copia al parche el archivo tal como está ahora en el mod.
2. Guarda el cambio como receta (`fijar` por cada campo distinto del original:
   el respaldo de la transacción o, si el archivo era nuevo, la versión que hay
   debajo en la cadena de mods).
3. Deshace la transacción original, que deja el mod como estaba.

Todo con vista previa. Si deshacer choca (el archivo cambió después), el
parche ya tiene la copia y el mod sigue cambiado: el juego ve lo mismo, y se
avisa para resolverlo a mano.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from dawn_tool.index.indexer import Index
from dawn_tool.patch.patchmod import PatchMod
from dawn_tool.patch.recipes import Operation, RecipeBook, diff_operations, new_recipe
from dawn_tool.safety.transaction import ChangePlan, ConflictError, Transaction, TransactionError, list_transactions
from dawn_tool.vfs import paths as vpaths

GAME_MODULES = {"w40k", "wxp", "dxp2", "dxp3"}


@dataclass
class MovePlan:
    plan: ChangePlan
    transactions: list[Transaction] = field(default_factory=list)
    operations: list[Operation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _mod_data_folders(index: Index, patch: PatchMod) -> list[Path]:
    return [s.path for s in index.resolved.sources
            if s.kind == "folder" and s.module.lower() not in GAME_MODULES and s.module.lower() != patch.name.lower()]


def pending(index: Index, patch: PatchMod, backup_root: Path | None = None) -> list[Transaction]:
    """Transacciones aplicadas que escribieron en las carpetas del mod original (no del parche)."""
    carpetas = {str(p).lower() for p in _mod_data_folders(index, patch)}
    return [t for t in list_transactions(backup_root)
            if t.status == "aplicada" and str(t.root).lower() in carpetas]


def plan_move(index: Index, patch: PatchMod, transactions: list[Transaction], label=None) -> MovePlan:
    mp = MovePlan(patch.plan("Traer al parche los cambios hechos en el mod original"))
    nuevas = []
    for t in transactions:
        ops: list[Operation] = []
        for f in t.files:
            rel = vpaths.normalize(f.rel)
            actual = t.root.joinpath(*f.rel.split("/"))
            if (patch.data / f.rel).exists():
                mp.warnings.append(f"{rel} ya está en el parche; no se pisa. Revísalo a mano.")
                continue
            if not actual.is_file():
                mp.warnings.append(f"{rel} ya no está en el mod; no hay nada que traer.")
                continue
            data = actual.read_bytes()
            mp.plan.write(patch.data_rel(f.rel), data)
            if f.existed:
                antes = (t.backup_dir / "files").joinpath(*f.rel.split("/"))
                before = antes.read_bytes() if antes.is_file() else None
            else:  # archivo nuevo en el mod: el original es la versión de debajo
                debajo = [e for e in index.versions(rel) if e.source.module.lower() != patch.name.lower()
                          and str(getattr(e.source, "location", "")).lower() != str(t.root).lower()]
                before = debajo[0].read() if debajo else None
            if not rel.endswith(".rgd"):
                mp.warnings.append(f"{rel} no es un RGD: se copia al parche, pero sin receta.")
                continue
            if before is None:
                mp.warnings.append(f"{rel} no tiene una versión original con qué comparar: se copia sin receta.")
                continue
            try:
                o, avisos = diff_operations(rel, before, data, label)
            except Exception as e:
                mp.warnings.append(f"{rel}: no se pudo comparar ({e}); se copia sin receta.")
                continue
            ops.extend(o)
            mp.warnings.extend(avisos)
        mp.transactions.append(t)
        if ops:
            nuevas.append(new_recipe(f"Traído del mod original: {t.description}", "cambio anterior al parche", ops))
            mp.operations.extend(ops)
    if nuevas:
        book = RecipeBook.load(patch.recipes_path, patch.base)
        for r in nuevas:
            book = book.with_recipe(r)
        mp.plan.write(patch.recipes_path.name, book.to_bytes())
    return mp


def apply_move(mp: MovePlan, backup_root: Path | None = None) -> tuple[Transaction, list[str]]:
    """Aplica la copia al parche y deshace las transacciones originales. Devuelve los problemas al deshacer."""
    t = mp.plan.apply(backup_root=backup_root)
    problemas = []
    for old in mp.transactions:
        try:
            old.undo()
        except ConflictError as e:
            problemas.append(f"«{old.description}»: {e} Archivos: {', '.join(e.files)}. El parche ya tiene la copia; "
                             "el mod quedó con el cambio.")
        except TransactionError as e:
            problemas.append(f"«{old.description}»: {e}")
    return t, problemas
