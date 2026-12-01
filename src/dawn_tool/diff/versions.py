"""Comparar versiones de un mod (herramienta 13).

Compara dos carpetas de un mod (por ejemplo, una copia de `DOW3G_Assets` de la
3.2.4 y la 3.2.5 instalada): qué archivos aparecen, desaparecen o cambian, y
dentro de los cambiados, qué campos de los RGD y qué textos de los `.ucs`.

Con el índice del mod abierto, dice también qué unidades quedan afectadas (las
que cambian y las que usan un arma que cambió) y qué recetas del mod de parches
tocan campos que cambiaron en el original (al volver a aplicarlas, esas no se
pisan y se avisa).

Los archivos grandes (modelos, texturas, sonido) se comparan por tamaño: leer
los 12 GB de 3rd Generation no tiene sentido para esto. El contenido se
compara en los que pesan menos de `CONTENT_LIMIT`.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.ucs import UcsFile
from dawn_tool.vfs import paths as vpaths

CONTENT_LIMIT = 4 * 1024 * 1024
# Siempre se comparan por contenido, pesen lo que pesen: son los datos del juego.
ALWAYS = (".rgd", ".ucs", ".lua", ".ai", ".scar", ".nis", ".race", ".teamcolour", ".module")
NUEVO, BORRADO, CAMBIADO = "nuevo", "borrado", "cambiado"
MISSING = None

Progress = Callable[[str, int, int], None]


@dataclass
class FileChange:
    rel: str                    # ruta normalizada dentro de la carpeta ('data/attrib/weapon/x.rgd')
    kind: str
    old_size: int | None
    new_size: int | None
    by_size_only: bool = False  # grande: no se leyó el contenido


@dataclass
class FieldChange:
    field: str
    old: object
    new: object


@dataclass
class TextChange:
    file: str                   # ruta del .ucs
    id: int
    old: str | None
    new: str | None


@dataclass
class VersionDiff:
    old_root: Path
    new_root: Path
    files: list[FileChange] = field(default_factory=list)
    fields: dict[str, list[FieldChange]] = field(default_factory=dict)
    texts: list[TextChange] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    seconds: float = 0.0

    def by_kind(self, kind: str) -> list[FileChange]:
        return [f for f in self.files if f.kind == kind]

    def summary(self) -> str:
        n = {k: len(self.by_kind(k)) for k in (NUEVO, BORRADO, CAMBIADO)}
        return (f"{n[NUEVO]} archivos nuevos, {n[BORRADO]} borrados y {n[CAMBIADO]} cambiados; "
                f"{sum(len(v) for v in self.fields.values())} campos de RGD y {len(self.texts)} textos distintos "
                f"({self.seconds:.1f} s).")


def _files(root: Path) -> dict[str, tuple[Path, int]]:
    """rel normalizada → (ruta, tamaño). Con scandir: en Windows el tamaño viene con el listado."""
    out: dict[str, tuple[Path, int]] = {}
    pila = [(str(root), "")]
    while pila:
        carpeta, pref = pila.pop()
        try:
            it = os.scandir(carpeta)
        except OSError:
            continue
        with it:
            for e in it:
                rel = f"{pref}{e.name.lower()}"
                if e.is_dir(follow_symlinks=False):
                    pila.append((e.path, rel + "/"))
                elif e.is_file(follow_symlinks=False):
                    out[rel] = (Path(e.path), e.stat(follow_symlinks=False).st_size)
    return out


def _flat_rgd(data: bytes) -> dict[tuple[int, ...], object]:
    return {p: v for p, _t, v in scan(body_of(data))}


def _same(a: object, b: object) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))
    return a == b


def rgd_changes(old: bytes | None, new: bytes | None, label: Callable[[int], str] | None = None) -> list[FieldChange]:
    lab = label or (lambda h: f"0x{h:08x}")
    a = _flat_rgd(old) if old else {}
    b = _flat_rgd(new) if new else {}
    out = []
    for k in sorted(set(a) | set(b)):
        va, vb = a.get(k, MISSING), b.get(k, MISSING)
        if not _same(va, vb):
            out.append(FieldChange("/".join(lab(h) for h in k), va, vb))
    return out


def ucs_changes(rel: str, old: bytes | None, new: bytes | None) -> list[TextChange]:
    a = UcsFile.parse(old).to_dict() if old else {}
    b = UcsFile.parse(new).to_dict() if new else {}
    return [TextChange(rel, i, a.get(i), b.get(i)) for i in sorted(set(a) | set(b)) if a.get(i) != b.get(i)]


def compare(old_root: Path | str, new_root: Path | str, *, label: Callable[[int], str] | None = None,
            progress: Progress | None = None, content_limit: int = CONTENT_LIMIT, deep: bool = False) -> VersionDiff:
    """Sin `deep`, los archivos que no son datos (modelos, texturas, sonido) se comparan solo por tamaño; con
    `deep`, también por contenido los de menos de `content_limit`."""
    t0 = time.perf_counter()
    old_root, new_root = Path(old_root), Path(new_root)
    d = VersionDiff(old_root, new_root)
    a, b = _files(old_root), _files(new_root)
    todos = sorted(set(a) | set(b))
    for n, rel in enumerate(todos, 1):
        pa, sa = a.get(rel, (None, None))
        pb, sb = b.get(rel, (None, None))
        ext = vpaths.suffix(rel)
        old_data = new_data = None
        if pa is None or pb is None:
            kind = NUEVO if pa is None else BORRADO
            d.files.append(FileChange(rel, kind, sa, sb))
        elif ext not in ALWAYS and (not deep or max(sa, sb) > content_limit):
            if sa != sb:
                d.files.append(FileChange(rel, CAMBIADO, sa, sb, by_size_only=True))
            continue
        else:
            if sa == sb:
                old_data, new_data = pa.read_bytes(), pb.read_bytes()
                if old_data == new_data:
                    continue
            d.files.append(FileChange(rel, CAMBIADO, sa, sb))
        # detalle de RGD y .ucs (también de los nuevos y borrados: todo su contenido)
        if ext in (".rgd", ".ucs"):
            try:
                if old_data is None and pa is not None:
                    old_data = pa.read_bytes()
                if new_data is None and pb is not None:
                    new_data = pb.read_bytes()
                if ext == ".rgd":
                    ch = rgd_changes(old_data, new_data, label)
                    if ch:
                        d.fields[rel] = ch
                else:
                    d.texts.extend(ucs_changes(rel, old_data, new_data))
            except Exception as e:  # un archivo dañado no corta la comparación
                d.errors[rel] = f"{type(e).__name__}: {e}"
        if progress and (n % 2000 == 0 or n == len(todos)):
            progress("comparando archivos", n, len(todos))
    d.seconds = time.perf_counter() - t0
    return d


# ===================================================================== con el mod abierto


def game_path(rel: str) -> str | None:
    """'data/attrib/weapon/x.rgd' → 'attrib/weapon/x.rgd' (lo de la carpeta de datos)."""
    parts = rel.split("/", 1)
    return parts[1] if len(parts) == 2 and parts[0].startswith("data") else None


@dataclass
class AffectedUnit:
    unit: str
    reasons: list[str]


def affected_units(d: VersionDiff, users: dict[str, list[str]]) -> list[AffectedUnit]:
    """Unidades (ebps y sbps) que cambian, y las que usan un arma que cambió. `users`: arma → unidades."""
    out: dict[str, list[str]] = {}
    for f in d.files:
        g = game_path(f.rel)
        if g is None or not g.endswith(".rgd"):
            continue
        n = len(d.fields.get(f.rel, []))
        detalle = f"{f.kind}" + (f", {n} campos" if n else "")
        if g.startswith(("attrib/ebps/", "attrib/sbps/")):
            out.setdefault(g, []).append(f"la unidad: {detalle}")
        elif g.startswith("attrib/weapon/"):
            for u in users.get(g, []):
                out.setdefault(u, []).append(f"arma {vpaths.name(g)}: {detalle}")
    return [AffectedUnit(u, r) for u, r in sorted(out.items())]


@dataclass
class AffectedOperation:
    recipe: str
    description: str
    archivo: str
    campo: str
    old: object
    new: object


def affected_recipes(d: VersionDiff, book) -> list[AffectedOperation]:
    """Operaciones de las recetas del parche cuyo campo cambió entre las versiones."""
    cambios: dict[str, dict[str, FieldChange]] = {}
    for rel, chs in d.fields.items():
        g = game_path(rel)
        if g:
            cambios[g] = {c.field: c for c in chs}
    out = []
    for r, o in book.operations():
        if o.op not in ("multiplicar", "fijar"):
            continue
        c = cambios.get(vpaths.normalize(o.archivo), {}).get(o.campo)
        if c is not None:
            out.append(AffectedOperation(r.id, r.descripcion, o.archivo, o.campo, c.old, c.new))
    return out
