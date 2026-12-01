"""Lector y editor de archivos `.module` de Dawn of War.

Solo interpreta el texto. No resuelve variables (`%LOCALE%`...) ni busca los
mods requeridos: eso es trabajo del resolver.

El archivo se guarda como una lista de líneas crudas con su terminador, de
modo que `to_bytes()` sin cambios devuelve exactamente los bytes leídos y
`set()` solo toca el valor de la línea afectada.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

_NUMERADA = re.compile(r"^(.+)\.(\d+)$")
_LINEAS = re.compile(r"[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+")
# Listas numeradas con significado especial: nombre canónico por clave en minúsculas.
_LISTAS = {"datafolder": "DataFolder", "archivefile": "ArchiveFile", "requiredmod": "RequiredMod"}

_VACIA, _COMENTARIO, _SECCION, _CLAVE, _OTRA = range(5)


@dataclass(frozen=True)
class ModuleIssue:
    line: int  # desde 1 (0 si no corresponde a una línea)
    severity: str  # "aviso" o "error"
    message: str  # en español, con la causa y qué hacer


class _Linea:
    __slots__ = ("raw", "eol", "kind", "key", "value", "section")

    def __init__(self, raw: str, eol: str) -> None:
        self.raw = raw
        self.eol = eol
        self.kind = _VACIA
        self.key = ""
        self.value = ""
        self.section = ""
        self.clasificar()

    def clasificar(self) -> None:
        s = self.raw.strip()
        self.key = self.value = self.section = ""
        if not s:
            self.kind = _VACIA
        elif s[0] in ";#":
            self.kind = _COMENTARIO
        elif s[0] == "[" and s[-1] == "]":
            self.kind = _SECCION
            self.section = s[1:-1].strip()
        elif "=" in s:
            self.kind = _CLAVE
            k, _, v = s.partition("=")
            self.key = k.strip()
            self.value = v.strip()
        else:
            self.kind = _OTRA


def _norm(clave: str) -> tuple[str, int | None]:
    """Clave normalizada: (base en minúsculas, N) si es numerada, si no (clave en minúsculas, None)."""
    m = _NUMERADA.match(clave)
    if m:
        return m.group(1).lower(), int(m.group(2))
    return clave.lower(), None


# Tamaño del búfer con que darkcrusade.exe lee cada campo (sacado del desensamblado de la función que lee
# el .module, 2026-12-01), menos el \0 final. Un valor más largo hace fallar la lectura y el juego no carga el mod.
FIELD_MAX = {"UIName": 31, "Description": 255, "DllName": 31, "ModFolder": 259, "ModVersion": 15,
             "TextureFE": 259, "TextureIcon": 259}
FILENAME_MAX = 31   # «Mod filename is too long! (max 31 chars)» [verificar si cuenta la extensión]


class ModuleFile:
    """Contenido de un `.module` con ida y vuelta exacta."""

    def __init__(self, lines: list[_Linea], encoding: str, *, name: str = "",
                 source: str | None = None) -> None:
        self._lines = lines
        self._encoding = encoding
        self.name = name
        self.source = source
        self.issues: list[ModuleIssue] = []
        self._analizar()

    # ------------------------------------------------------------ lectura

    @classmethod
    def parse(cls, data: bytes, *, name: str = "", source: str | None = None) -> "ModuleFile":
        if data.startswith(b"\xef\xbb\xbf"):
            codificaciones = ["utf-8-sig"]
        else:
            codificaciones = ["utf-8"]
        codificaciones += ["cp1252", "latin-1"]  # latin-1 nunca falla
        enc = "latin-1"
        texto = ""
        for enc in codificaciones:
            try:
                texto = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        lines = []
        for trozo in _LINEAS.findall(texto):
            if trozo.endswith("\r\n"):
                lines.append(_Linea(trozo[:-2], "\r\n"))
            elif trozo[-1] in "\r\n":
                lines.append(_Linea(trozo[:-1], trozo[-1]))
            else:
                lines.append(_Linea(trozo, ""))
        return cls(lines, enc, name=name, source=source)

    @classmethod
    def read(cls, path) -> "ModuleFile":
        p = Path(path)
        nombre = p.stem if p.suffix.lower() == ".module" else p.name
        return cls.parse(p.read_bytes(), name=nombre, source=str(p))

    # ---------------------------------------------------------- escritura

    def to_bytes(self) -> bytes:
        texto = "".join(ln.raw + ln.eol for ln in self._lines)
        return texto.encode(self._encoding)

    def write(self, path) -> None:
        """Escribe de forma atómica: archivo temporal en la misma carpeta y os.replace."""
        p = Path(path)
        datos = self.to_bytes()
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------- consulta

    def _claves_global(self) -> list[tuple[int, _Linea]]:
        """(índice, línea) de las claves dentro de [global]."""
        res = []
        actual = None
        for i, ln in enumerate(self._lines):
            if ln.kind == _SECCION:
                actual = ln.section.lower()
            elif ln.kind == _CLAVE and actual == "global":
                res.append((i, ln))
        return res

    def get(self, key: str, default: str | None = None) -> str | None:
        buscada = _norm(key.strip())
        for _, ln in self._claves_global():
            if _norm(ln.key) == buscada:
                return ln.value
        return default

    def keys(self) -> list[str]:
        return [ln.key for _, ln in self._claves_global()]

    def numbered(self, base: str) -> list[tuple[int, str]]:
        b = base.strip().lower()
        vistos: dict[int, str] = {}
        for _, ln in self._claves_global():
            k, n = _norm(ln.key)
            if n is not None and k == b and n not in vistos:
                vistos[n] = ln.value
        return sorted(vistos.items())

    def _lista(self, base: str) -> list[str]:
        return [v for _, v in self.numbered(base) if v != ""]

    def too_long(self) -> list[tuple[str, int, int]]:
        """Campos que no caben en el búfer con que los lee darkcrusade.exe: (campo, largo, máximo).
        Con uno así, el juego rechaza el .module («Failed to read field from MOD definition file»)."""
        out = []
        for key, maximo in FIELD_MAX.items():
            v = self.get(key)
            if v is not None and len(v.encode("latin-1", "replace")) > maximo:
                out.append((key, len(v), maximo))
        return out

    @property
    def ui_name(self) -> str | None:
        return self.get("UIName")

    @property
    def description(self) -> str | None:
        return self.get("Description")

    @property
    def dll_name(self) -> str | None:
        return self.get("DllName")

    @property
    def mod_folder(self) -> str | None:
        return self.get("ModFolder")

    @property
    def mod_version(self) -> str | None:
        return self.get("ModVersion")

    @property
    def playable(self) -> bool | None:
        v = self.get("Playable")
        if v == "1":
            return True
        if v == "0":
            return False
        return None

    @property
    def data_folders(self) -> list[str]:
        return self._lista("DataFolder")

    @property
    def archive_files(self) -> list[str]:
        return self._lista("ArchiveFile")

    @property
    def required_mods(self) -> list[str]:
        return self._lista("RequiredMod")

    # -------------------------------------------------------------- edición

    def set(self, key: str, value: str) -> None:
        if "\r" in value or "\n" in value:
            raise ValueError("El valor de una clave de .module no puede tener saltos de línea.")
        key = key.strip()
        if not key or "=" in key or "\r" in key or "\n" in key:
            raise ValueError(f"Nombre de clave no válido para un .module: {key!r}.")
        buscada = _norm(key)
        claves = self._claves_global()
        for _, ln in claves:
            if _norm(ln.key) == buscada:
                # Reemplaza solo el valor y conserva el resto de la línea.
                raw = ln.raw
                ini = raw.index("=") + 1
                while ini < len(raw) and raw[ini].isspace():
                    ini += 1
                fin = ini + len(ln.value)
                ln.raw = raw[:ini] + value + raw[fin:]
                ln.clasificar()
                self._analizar()
                return

        cuenta = Counter(ln.eol for ln in self._lines if ln.eol)
        eol = "\r\n"
        if cuenta:
            eol = max(cuenta, key=lambda e: (cuenta[e], e == "\r\n"))
        nueva = _Linea(f"{key} = {value}", eol)

        if claves:
            pos = claves[-1][0]
        else:
            pos = next((i for i, ln in enumerate(self._lines)
                        if ln.kind == _SECCION and ln.section.lower() == "global"), None)
            if pos is None:
                # No hay [global]: se agrega una sección al final.
                if self._lines and not self._lines[-1].eol:
                    self._lines[-1].eol = eol
                self._lines.append(_Linea("[global]", eol))
                pos = len(self._lines) - 1
        if not self._lines[pos].eol:
            self._lines[pos].eol = eol
            nueva.eol = ""
        self._lines.insert(pos + 1, nueva)
        self._analizar()

    # ------------------------------------------------------------- análisis

    def _analizar(self) -> None:
        av: list[ModuleIssue] = []

        def aviso(linea: int, msg: str, sev: str = "aviso") -> None:
            av.append(ModuleIssue(linea, sev, msg))

        hay_global = False
        seccion: str | None = None
        primeras: dict[tuple[str, int | None], tuple[int, str]] = {}
        listas: dict[str, dict[int, tuple[int, str, str]]] = {}  # base -> N -> (línea, clave, valor)
        mod_folder: str | None = None
        entradas: list[tuple[int, _Linea]] = []

        for i, ln in enumerate(self._lines):
            n = i + 1
            if ln.kind == _OTRA:
                aviso(n, f"Línea {n} no reconocida: no es un comentario, una sección ni una "
                         f"'Clave = valor'. El juego probablemente la ignora; revisa si falta "
                         f"el '=' o bórrala.")
            elif ln.kind == _SECCION:
                seccion = ln.section.lower()
                if seccion == "global":
                    hay_global = True
            elif ln.kind == _CLAVE:
                if seccion != "global":
                    donde = ("antes de cualquier sección" if seccion is None
                             else f"en la sección [{ln.section}]")
                    aviso(n, f"La clave '{ln.key}' (línea {n}) está {donde} y no en [global]; "
                             f"el juego no la lee. Muévela dentro de [global].")
                    continue
                entradas.append((n, ln))

        if not hay_global:
            aviso(0, "El archivo no tiene la sección [global]; el juego no podrá leer ninguna "
                     "clave. Agrega una línea '[global]' al inicio.", "error")

        for n, ln in entradas:
            norm = _norm(ln.key)
            if norm in primeras:
                n0, k0 = primeras[norm]
                aviso(n, f"La clave '{ln.key}' (línea {n}) ya aparece como '{k0}' en la línea "
                         f"{n0}. Se usa la primera aparición (línea {n0}) y esta se ignora; "
                         f"borra una de las dos.")
                continue
            primeras[norm] = (n, ln.key)
            base, num = norm
            if num is not None:
                listas.setdefault(base, {})[num] = (n, ln.key, ln.value)
            if base == "modfolder" and num is None:
                mod_folder = ln.value
            if ";;" in ln.value:
                aviso(n, f"La clave '{ln.key}' (línea {n}) tiene un comentario ';;' al final de "
                         f"la línea. Puede que el juego lo lea como parte del valor; "
                         f"mueve el comentario a su propia línea.")
            if norm == ("playable", None) and ln.value not in ("0", "1"):
                aviso(n, f"Playable (línea {n}) vale '{ln.value}'; solo se esperan 0 o 1. "
                         f"Cámbialo a 1 (jugable) o 0 (no jugable).")

        for base, items in listas.items():
            canon = _LISTAS.get(base)
            if canon is None:
                continue
            nums = sorted(items)
            for ant, sig in zip(nums, nums[1:]):
                for falta in range(ant + 1, sig):
                    aviso(items[sig][0],
                          f"Falta {canon}.{falta} (la lista salta de {canon}.{ant} a "
                          f"{canon}.{sig}, línea {items[sig][0]}); no se sabe si el juego sigue "
                          f"leyendo después de un hueco. Renumera la lista sin huecos.")
            for num in nums:
                n, clave, valor = items[num]
                if valor == "":
                    if canon == "ArchiveFile":
                        carpeta = mod_folder if mod_folder else "<ModFolder>"
                        aviso(n, f"{clave} está vacío (línea {n}); el juego intenta cargar "
                                 f"'{carpeta}\\.sga' y deja un aviso en warnings.log. "
                                 f"Se puede borrar la línea.")
                    elif canon == "DataFolder":
                        aviso(n, f"{clave} está vacío (línea {n}); no apunta a ninguna carpeta. "
                                 f"Escribe la ruta o borra la línea.")
                    else:
                        aviso(n, f"{clave} está vacío (línea {n}); no apunta a ningún mod. "
                                 f"Escribe el nombre del mod o borra la línea.")
                elif canon == "RequiredMod" and valor.lower() == "dxp3":
                    aviso(n, f"{clave} (línea {n}) pide DXP3: el mod parece de Soulstorm y "
                             f"Dawn Tool está pensado para Dark Crusade (DXP2). Puede que no "
                             f"funcione o que le falten archivos.")

        av.sort(key=lambda x: x.line)
        self.issues = av
