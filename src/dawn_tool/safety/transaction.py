"""Cambios al mod con vista previa, respaldo automático y deshacer.

Toda herramienta que escriba en el mod arma un `ChangePlan`: primero se ve la
vista previa (no escribe nada), luego se aplica con respaldo en una carpeta
fuera del mod y el resultado es una `Transaction` que se puede deshacer.
Especificación: docs/specs/transaction.md.

Solo usa la biblioteca estándar y no crea enlaces simbólicos.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import secrets
import shutil
import stat
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from dawn_tool import config
from dawn_tool.errors import DawnToolError

MAX_DIFF_BYTES = 2 * 1024 * 1024
MANIFEST = "manifest.json"

ESTADO_EN_CURSO = "en curso"
ESTADO_APLICADA = "aplicada"
ESTADO_REVERTIDA = "revertida"
ESTADO_DESHECHA = "deshecha"
ESTADO_REVERSION_INCOMPLETA = "reversión incompleta"


class TransactionError(DawnToolError):
    """Falló aplicar, revertir o deshacer un cambio."""


class ConflictError(TransactionError):
    """Al deshacer: archivos que cambiaron desde que se aplicó la transacción."""

    def __init__(self, message: str, files: list[str]) -> None:
        super().__init__(message)
        self.files = files


class ChangeKind(StrEnum):
    CREATE = "crear"
    MODIFY = "modificar"
    DELETE = "borrar"
    UNCHANGED = "sin cambios"


@dataclass(frozen=True)
class ChangePreview:
    path: Path
    rel: str
    kind: ChangeKind
    old_size: int | None
    new_size: int | None
    diff: str | None


@dataclass
class TransactionFile:
    rel: str
    existed: bool
    before_sha256: str | None
    after_sha256: str | None


# --------------------------------------------------- operaciones sobre el disco
# Las usa solo la fase de aplicar; los tests las sustituyen para provocar fallos.
# La reversión y `undo` llaman a os.replace / os.remove directamente.

def _replace(src: Path | str, dst: Path | str) -> None:
    os.replace(src, dst)


def _remove(path: Path | str) -> None:
    os.remove(path)


# ------------------------------------------------------------------ utilidades

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _decode_text(data: bytes) -> str | None:
    """Texto del contenido o None si es binario (reglas de la especificación)."""
    if data.startswith(b"\xff\xfe"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            return None


def _make_diff(rel: str, old: bytes | None, new: bytes | None) -> str | None:
    a = b"" if old is None else old
    b = b"" if new is None else new
    if len(a) >= MAX_DIFF_BYTES or len(b) >= MAX_DIFF_BYTES:
        return None
    ta, tb = _decode_text(a), _decode_text(b)
    if ta is None or tb is None:
        return None
    lineas = difflib.unified_diff(
        ta.splitlines(), tb.splitlines(),
        fromfile=f"antes/{rel}", tofile=f"después/{rel}", lineterm="",
    )
    return "\n".join(lineas)


def _tmp_name(dst: Path) -> Path:
    return dst.with_name(f"{dst.name}.dawntmp-{secrets.token_hex(4)}")


def _write_tmp(dst: Path, data: bytes) -> Path:
    """Escribe `data` en un temporal junto a `dst` y lo cierra antes de devolverlo."""
    tmp = _tmp_name(dst)
    with open(tmp, "wb") as f:
        f.write(data)
    return tmp


def _copy_tmp(src: Path, dst: Path) -> Path:
    """Copia el contenido de `src` a un temporal junto a `dst`."""
    tmp = _tmp_name(dst)
    try:
        shutil.copyfile(src, tmp)
    except BaseException:
        _unlink_quiet(tmp)
        raise
    return tmp


def _unlink_quiet(path: Path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _is_read_only(path: Path) -> bool:
    try:
        return not (path.stat().st_mode & stat.S_IWRITE)
    except OSError:
        return False


def _inside(path: Path, root: Path) -> bool:
    """True si `path` está dentro de `root` (o es igual), sin distinguir mayúsculas."""
    r = os.path.normcase(str(root))
    p = os.path.normcase(str(path))
    try:
        return os.path.commonpath([r, p]) == r
    except ValueError:  # otra unidad
        return False


def _write_manifest(directory: Path, data: dict) -> None:
    tmp = directory / (MANIFEST + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, directory / MANIFEST)


def _new_id(backup_root: Path) -> str:
    while True:
        id_ = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        if not (backup_root / id_).exists():
            return id_


def _restaurar(copia: Path, destino: Path) -> None:
    """Pone el contenido de `copia` en `destino` (con os.replace directo)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = _copy_tmp(copia, destino)
    try:
        os.replace(tmp, destino)
    except BaseException:
        _unlink_quiet(tmp)
        raise


# ----------------------------------------------------------------------- plan

@dataclass
class _Change:
    path: Path
    rel: str
    data: bytes | None  # None = borrar


class ChangePlan:
    """Lista ordenada de cambios a un mod, aún sin escribir nada."""

    def __init__(self, root: Path | str, description: str) -> None:
        self.root = Path(os.path.abspath(root))
        self.description = description
        self._changes: list[_Change] = []
        self._keys: set[str] = set()

    def _resolve(self, path: Path | str) -> tuple[Path, str]:
        p = Path(path)
        absoluta = Path(os.path.abspath(p if p.is_absolute() else self.root / p))
        if not _inside(absoluta, self.root) or os.path.normcase(str(absoluta)) == os.path.normcase(str(self.root)):
            raise ValueError(f"La ruta {path} queda fuera de la carpeta del mod ({self.root}).")
        rel = Path(os.path.relpath(absoluta, self.root)).as_posix()
        return absoluta, rel

    def _add(self, absoluta: Path, rel: str, data: bytes | None) -> None:
        key = os.path.normcase(rel)
        if key in self._keys:
            raise ValueError(f"La ruta {rel} ya está en el plan (las mayúsculas no cuentan).")
        self._keys.add(key)
        self._changes.append(_Change(absoluta, rel, data))

    def write(self, path: Path | str, data: bytes) -> None:
        absoluta, rel = self._resolve(path)
        if absoluta.is_dir():
            raise ValueError(f"{rel} es una carpeta; no se puede escribir un archivo ahí.")
        self._add(absoluta, rel, bytes(data))

    def delete(self, path: Path | str) -> None:
        absoluta, rel = self._resolve(path)
        if absoluta.is_dir():
            raise ValueError(f"{rel} es una carpeta; solo se pueden borrar archivos.")
        if not absoluta.is_file():
            raise ValueError(f"No se puede borrar {rel}: el archivo no existe.")
        self._add(absoluta, rel, None)

    # -------------------------------------------------------------- vista previa

    @staticmethod
    def _classify(ch: _Change) -> tuple[ChangeKind, bytes | None]:
        """Tipo de cambio y contenido actual (None si no existe)."""
        old = ch.path.read_bytes() if ch.path.is_file() else None
        if ch.data is None:
            return ChangeKind.DELETE, old
        if old is None:
            return ChangeKind.CREATE, None
        if old == ch.data:
            return ChangeKind.UNCHANGED, old
        return ChangeKind.MODIFY, old

    def preview(self) -> list[ChangePreview]:
        """Qué cambiaría, comparando con el disco ahora. No escribe nada."""
        res: list[ChangePreview] = []
        for ch in self._changes:
            kind, old = self._classify(ch)
            diff = None if kind == ChangeKind.UNCHANGED else _make_diff(ch.rel, old, ch.data)
            res.append(ChangePreview(
                path=ch.path, rel=ch.rel, kind=kind,
                old_size=None if old is None else len(old),
                new_size=None if ch.data is None else len(ch.data),
                diff=diff,
            ))
        return res

    # -------------------------------------------------------------------- aplicar

    def apply(self, *, backup_root: Path | None = None) -> Transaction:
        """Aplica los cambios con respaldo. Si algo falla, revierte y lanza TransactionError."""
        trabajo: list[tuple[_Change, ChangeKind, bytes | None]] = []
        for ch in self._changes:
            kind, old = self._classify(ch)
            if kind != ChangeKind.UNCHANGED:
                trabajo.append((ch, kind, old))
        if not trabajo:
            raise ValueError("no hay cambios que aplicar")

        raiz_resp = Path(backup_root) if backup_root is not None else config.backup_dir()
        id_ = _new_id(raiz_resp)
        bdir = raiz_resp / id_
        bdir.mkdir(parents=True)

        files = [
            TransactionFile(
                rel=ch.rel,
                existed=old is not None,
                before_sha256=None if old is None else _sha256(old),
                after_sha256=None if ch.data is None else _sha256(ch.data),
            )
            for ch, _kind, old in trabajo
        ]
        tx = Transaction(
            id=id_, description=self.description, root=self.root,
            created=datetime.now().astimezone().isoformat(timespec="seconds"),
            status=ESTADO_EN_CURSO, backup_dir=bdir, files=files, created_dirs=[],
            created_ns=time.time_ns(),
        )

        hechos: list[tuple[_Change, ChangeKind]] = []   # cambios ya escritos en el mod
        tmps: list[Path] = []
        dirs_creadas: list[Path] = []                   # de la más superficial a la más profunda
        actual: Path | None = None
        try:
            # Respaldo de los originales y manifiesto "en curso".
            for ch, _kind, old in trabajo:
                if old is not None:
                    copia = bdir / "files" / Path(ch.rel)
                    copia.parent.mkdir(parents=True, exist_ok=True)
                    copia.write_bytes(old)
            tx._save()

            for ch, kind, _old in trabajo:
                actual = ch.path
                if ch.data is None:
                    _remove(ch.path)
                    hechos.append((ch, kind))
                    continue
                faltan: list[Path] = []
                d = ch.path.parent
                while not d.exists() and d != self.root and _inside(d, self.root):
                    faltan.append(d)
                    d = d.parent
                for d in reversed(faltan):
                    d.mkdir()
                    dirs_creadas.append(d)
                    tx.created_dirs.append(d.relative_to(self.root).as_posix())
                tmp = _write_tmp(ch.path, ch.data)
                tmps.append(tmp)
                _replace(tmp, ch.path)
                tmps.remove(tmp)
                hechos.append((ch, kind))
        except BaseException as e:
            problemas = self._rollback(bdir, hechos, tmps, dirs_creadas)
            tx.status = ESTADO_REVERTIDA if not problemas else ESTADO_REVERSION_INCOMPLETA
            try:
                tx._save()
            except OSError:
                pass
            if not isinstance(e, Exception):
                raise
            msg = f"No se pudo aplicar «{self.description}»: {e}."
            if isinstance(e, PermissionError) and actual is not None and _is_read_only(actual):
                msg += (f" El archivo {actual} tiene el atributo de solo lectura: "
                        "quítalo (propiedades del archivo) y vuelve a intentarlo.")
            if problemas:
                msg += (" No se pudo revertir todo: " + "; ".join(problemas)
                        + f". Los originales están en {bdir / 'files'}.")
            else:
                msg += " Se revirtieron los cambios; el mod quedó como estaba."
            raise TransactionError(msg) from e

        tx.status = ESTADO_APLICADA
        tx._save()
        return tx

    @staticmethod
    def _rollback(bdir: Path, hechos: list[tuple[_Change, ChangeKind]],
                  tmps: list[Path], dirs_creadas: list[Path]) -> list[str]:
        """Deja el mod como estaba con os.replace/os.remove directos. Devuelve los problemas."""
        problemas: list[str] = []
        for tmp in tmps:
            _unlink_quiet(tmp)
        for ch, kind in reversed(hechos):
            try:
                if kind == ChangeKind.CREATE:
                    os.remove(ch.path)
                else:
                    _restaurar(bdir / "files" / Path(ch.rel), ch.path)
            except OSError as e:
                problemas.append(f"{ch.rel}: {e}")
        for d in reversed(dirs_creadas):
            try:
                os.rmdir(d)
            except OSError as e:
                if d.exists():
                    problemas.append(f"carpeta {d}: {e}")
        return problemas


# ---------------------------------------------------------------- transacción

@dataclass
class Transaction:
    id: str
    description: str
    root: Path
    created: str
    status: str
    backup_dir: Path
    files: list[TransactionFile] = field(default_factory=list)
    created_dirs: list[str] = field(default_factory=list)
    created_ns: int = 0
    """Sello en nanosegundos para ordenar: dos transacciones del mismo segundo
    tienen ids que solo difieren en el sufijo al azar."""

    def _save(self) -> None:
        _write_manifest(self.backup_dir, {
            "id": self.id,
            "description": self.description,
            "root": str(self.root),
            "created": self.created,
            "status": self.status,
            "files": [
                {"rel": f.rel, "existed": f.existed,
                 "before_sha256": f.before_sha256, "after_sha256": f.after_sha256}
                for f in self.files
            ],
            "created_dirs": self.created_dirs,
            "created_ns": self.created_ns,
        })

    def _path(self, rel: str) -> Path:
        return self.root / Path(rel)

    def undo(self, *, force: bool = False) -> None:
        """Restaura el mod al estado anterior a la transacción."""
        if self.status != ESTADO_APLICADA:
            raise TransactionError(
                f"No se puede deshacer la transacción {self.id}: su estado es «{self.status}» "
                f"y solo se deshacen las «{ESTADO_APLICADA}».")

        if not force:
            cambiados = []
            for f in self.files:
                p = self._path(f.rel)
                try:
                    if p.is_file():
                        actual = _sha256_file(p)
                    elif p.exists():
                        actual = "<no es un archivo>"
                    else:
                        actual = None
                except OSError as e:
                    raise TransactionError(f"No se pudo leer {f.rel} para comprobarlo: {e}") from e
                if actual != f.after_sha256:
                    cambiados.append(f.rel)
            if cambiados:
                raise ConflictError(
                    "Estos archivos cambiaron después de aplicar la transacción y deshacerla "
                    "los sobrescribiría: " + ", ".join(cambiados)
                    + ". Revísalos o usa deshacer forzado.",
                    cambiados)

        # Primero se preparan todos los temporales: si algo falla aquí, el mod no se toca.
        preparados: list[tuple[Path, Path]] = []
        try:
            for f in self.files:
                if f.existed:
                    dst = self._path(f.rel)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    preparados.append((_copy_tmp(self.backup_dir / "files" / Path(f.rel), dst), dst))
        except OSError as e:
            for tmp, _ in preparados:
                _unlink_quiet(tmp)
            raise TransactionError(f"No se pudo preparar la restauración: {e}. No se cambió nada.") from e

        errores: list[str] = []
        for tmp, dst in preparados:
            try:
                os.replace(tmp, dst)
            except OSError as e:
                _unlink_quiet(tmp)
                msg = f"{dst}: {e}"
                if isinstance(e, PermissionError) and _is_read_only(dst):
                    msg += " (el archivo es de solo lectura)"
                errores.append(msg)
        for f in self.files:
            if not f.existed:
                p = self._path(f.rel)
                try:
                    if p.is_file():
                        os.remove(p)
                except OSError as e:
                    errores.append(f"{p}: {e}")
        for rel in sorted(self.created_dirs, key=lambda r: r.count("/"), reverse=True):
            try:
                os.rmdir(self._path(rel))
            except OSError:
                pass  # no existe o no está vacía: se deja
        if errores:
            raise TransactionError(
                "No se pudo deshacer todo (la transacción sigue como «aplicada»; "
                "puedes reintentar tras cerrar los programas que usen estos archivos): "
                + "; ".join(errores))
        self.status = ESTADO_DESHECHA
        self._save()


def _from_manifest(directory: Path) -> Transaction:
    ruta = directory / MANIFEST
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        return Transaction(
            id=str(d["id"]),
            description=str(d["description"]),
            root=Path(d["root"]),
            created=str(d["created"]),
            status=str(d["status"]),
            backup_dir=directory,
            files=[TransactionFile(rel=str(f["rel"]), existed=bool(f["existed"]),
                                   before_sha256=f.get("before_sha256"),
                                   after_sha256=f.get("after_sha256"))
                   for f in d["files"]],
            created_dirs=[str(x) for x in d.get("created_dirs", [])],
            created_ns=int(d.get("created_ns", 0)),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise TransactionError(f"No se pudo leer el manifiesto {ruta}: {e}") from e


def list_transactions(backup_root: Path | None = None) -> list[Transaction]:
    """Transacciones respaldadas, la más reciente primero. Salta manifiestos ilegibles."""
    raiz = Path(backup_root) if backup_root is not None else config.backup_dir()
    if not raiz.is_dir():
        return []
    res: list[Transaction] = []
    for d in raiz.iterdir():
        if d.is_dir() and (d / MANIFEST).is_file():
            try:
                res.append(_from_manifest(d))
            except TransactionError:
                continue
    res.sort(key=lambda t: (t.created_ns, t.id), reverse=True)
    return res


def load_transaction(id: str, backup_root: Path | None = None) -> Transaction:
    """Carga una transacción por id; TransactionError si no existe o es ilegible."""
    if not id or id != Path(id).name or id in (".", ".."):
        raise TransactionError(f"Identificador de transacción no válido: {id!r}.")
    raiz = Path(backup_root) if backup_root is not None else config.backup_dir()
    return _from_manifest(raiz / id)
