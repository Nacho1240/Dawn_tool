"""Diccionario de hashes de RGD a nombres de campo.

Los RGD solo guardan el hash de cada nombre (ver rgd_hash). Para mostrarlos
hace falta un diccionario. Se arma así:

1. Nombres que aparecen en los .lua del juego y del mod: los .lua de attrib
   usan las mismas claves (`GameData["area_effect"]["weapon_damage"] = ...`),
   así que casi todos los nombres salen de ahí.
2. Archivos RGD_DIC (formato de la comunidad: primera línea `#RGD_DIC`,
   entradas `0xHEX=nombre`, `#` para comentarios).

El diccionario se genera en el equipo del usuario y se guarda en la caché, no
en el repositorio. Los hashes sin nombre se muestran como `0xHHHHHHHH`.
"""

from __future__ import annotations

import os
import re
from typing import Iterable

from dawn_tool.formats.rgd_hash import name_hash

HEADER = "#RGD_DIC"
# Nombres confirmados con RGD reales que no aparecen ni en los Lua ni en los binarios.
ALWAYS = ("$REF", "min_damage", "max_damage")
_BIN_IDENT = re.compile(rb"[A-Za-z_$][A-Za-z0-9_]{1,80}")

_BRACKET = re.compile(r"""\[\s*(?:"([^"\r\n]{1,200})"|'([^'\r\n]{1,200})')\s*\]""")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,199}")
_DIC_LINE = re.compile(r"^\s*0x([0-9A-Fa-f]{1,8})\s*=\s*(.*?)\s*$")


def names_in_lua(text: str) -> set[str]:
    """Candidatos a nombre de clave en un texto Lua: claves entre corchetes e identificadores."""
    found = {a or b for a, b in _BRACKET.findall(text)}
    found.update(_IDENT.findall(text))
    return {n for n in found if n.isascii()}


class RgdDictionary:
    def __init__(self, names: Iterable[str] = ()) -> None:
        self._names: dict[int, str] = {}
        self.collisions: dict[int, set[str]] = {}
        for n in ALWAYS:
            self.add(n)
        for n in names:
            self.add(n)

    def __len__(self) -> int:
        return len(self._names)

    def __contains__(self, h: int) -> bool:
        return h in self._names

    def add(self, name: str) -> int:
        """Agrega un nombre y devuelve su hash. Si otro nombre ya tiene el mismo hash, se
        conserva el primero y se anota la colisión."""
        h = name_hash(name)
        prev = self._names.get(h)
        if prev is None:
            self._names[h] = name
        elif prev != name:
            self.collisions.setdefault(h, {prev}).add(name)
        return h

    def add_hash(self, h: int, name: str) -> None:
        """Agrega una entrada de un RGD_DIC tal cual (no se recalcula el hash)."""
        self._names.setdefault(h & 0xFFFFFFFF, name)

    def add_from_lua(self, text: str) -> int:
        """Agrega los nombres de un texto Lua (o .scar, .ai, .nil). Devuelve cuántos son nuevos."""
        antes = len(self._names)
        for n in names_in_lua(text):
            self.add(n)
        return len(self._names) - antes

    def add_from_binary(self, data: bytes) -> int:
        """Agrega las cadenas ASCII tipo identificador de un ejecutable o DLL del juego.

        El motor busca los campos del attrib por nombre, así que esos nombres están
        como texto en `darkcrusade.exe`, `WXPMod.dll`, `SimEngine.dll`, etc. Con eso la
        cobertura pasa del 56 % al 99,3 % de las apariciones (medido con 3rd
        Generation). Agregar los textos Lua primero: si hay choque de hash, gana
        el primer nombre y una cadena suelta de un binario tiene menos peso.
        """
        antes = len(self._names)
        for m in _BIN_IDENT.findall(data):
            self.add(m.decode("ascii"))
        return len(self._names) - antes

    def name_of(self, h: int) -> str | None:
        return self._names.get(h)

    def label(self, h: int) -> str:
        """Nombre del hash, o `0xHHHHHHHH` si no se conoce."""
        return self._names.get(h) or f"0x{h:08x}"

    def path_label(self, path: tuple[int, ...]) -> str:
        return "/".join(self.label(h) for h in path)

    def items(self) -> list[tuple[int, str]]:
        return sorted(self._names.items())

    # --------------------------------------------------------- RGD_DIC

    @classmethod
    def parse_dic(cls, text: str) -> "RgdDictionary":
        d = cls()
        for line in text.splitlines():
            m = _DIC_LINE.match(line)
            if m and m.group(2):
                d.add_hash(int(m.group(1), 16), m.group(2))
        return d

    @classmethod
    def load(cls, path: str | os.PathLike) -> "RgdDictionary":
        with open(path, encoding="utf-8", errors="replace") as fh:
            return cls.parse_dic(fh.read())

    def to_dic(self) -> str:
        lines = [HEADER, "# Generado por Dawn Tool"]
        lines += [f"0x{h:08X}={n}" for h, n in self.items()]
        return "\n".join(lines) + "\n"

    def save(self, path: str | os.PathLike) -> None:
        path = os.fspath(path)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = f"{path}.dawntmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(self.to_dic())
        os.replace(tmp, path)
