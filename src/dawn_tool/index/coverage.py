"""Diccionario que aprende (M2): cuántos campos de los RGD tienen nombre y nombres nuevos.

Recorre los RGD del mod (con la caché de index.cache, así que solo la primera
vez es lenta) y junta, por archivo, los hashes de campo con cuántas veces
aparecen y dónde, y las palabras que hay en sus valores de texto. Con eso:

1. **Cobertura:** cuántos hashes distintos y cuántas apariciones tienen nombre.
2. **Nombres nuevos**, que se comprueban contra los hashes que faltan:
   - Palabras de los valores de texto. Muchas claves se llaman como el archivo
     que nombran: `squad_cap_ext` tiene `$REF = 'sbpextensions\\squad_cap_ext.lua'`.
   - Hermanos numerados de los nombres conocidos: si existe `modifier_31`,
     se prueban `modifier_00` a `modifier_99`.
   - Una lista corta de nombres sueltos (recursos como `faith` y `souls`).
   - Combinaciones de dos palabras de los campos que aparecen en el mod
     (`guess_combinations`): con 3rd Generation, 766 palabras, 590.000 hashes
     en 4,5 s y 10 nombres más (`armour_value`, `damage_multiplier`...).
   Un nombre solo se acepta si su hash es uno de los que faltan, así que no
   puede poner un nombre falso a un campo que ya tiene otro.
3. Los nombres aprendidos se guardan en `%APPDATA%\\DawnTool\\diccionarios\\aprendidos.rgd_dic`,
   que build_dictionary ya lee, y los que pone el usuario en `manuales.rgd_dic`.

Con 3rd Generation (2026-12-01): 1570 hashes, 123 sin nombre. Las palabras de
los valores dan 11 y los numerados 21 (por ejemplo `modifier_32`…`modifier_45`
y `faith`); las apariciones sin nombre bajan de 553.000 a unas 115.000.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dawn_tool.formats.rgd import body_of, scan
from dawn_tool.formats.rgd_dict import RgdDictionary
from dawn_tool.formats.rgd_hash import name_hash
from dawn_tool.index.cache import DerivedCache
from dawn_tool.index.dictionary import user_dic_dir
from dawn_tool.index.indexer import Index

Progress = Callable[[str, int, int], None]
LEARNED_FILE = "aprendidos.rgd_dic"
MANUAL_FILE = "manuales.rgd_dic"
# Nombres sueltos que vale la pena probar (recursos de otras razas y expansiones).
EXTRA_WORDS = ("faith", "souls", "population", "requisition", "power", "squad_cap", "support_cap")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,80}")
_EXT = re.compile(r"\.(lua|rgd|nil|whm|whe|rsh|rtx|wtp|tga|dds|events|scar|ai|sgb|fda)$", re.IGNORECASE)
_NUM = re.compile(r"^(.*?_)(\d+)$")


def extract_names(data: bytes) -> tuple[dict[int, int], frozenset[str]]:
    """Por archivo: apariciones de cada hash y palabras de sus valores de texto (va a la caché)."""
    cuenta: Counter[int] = Counter()
    palabras: set[str] = set()
    for p, _t, v in scan(body_of(data)):
        cuenta.update(p)
        if isinstance(v, str) and v and v.isascii():
            for parte in re.split(r"[\\/:]", v):
                parte = _EXT.sub("", parte)
                palabras.update(_WORD.findall(parte))
    return dict(cuenta), frozenset(palabras)


def _first_path(data: bytes, h: int) -> tuple[int, ...]:
    for p, _t, _v in scan(body_of(data)):
        if h in p:
            return p[:p.index(h) + 1]
    return (h,)


@dataclass
class Unknown:
    hash: int
    count: int
    file: str
    context: str      # ruta del campo con los nombres que se conocen: 'area_effect/0x7de352c9'


@dataclass
class Coverage:
    hashes: int = 0
    named: int = 0
    occurrences: int = 0
    unnamed_occurrences: int = 0
    unknown: list[Unknown] = field(default_factory=list)
    learned: dict[int, str] = field(default_factory=dict)
    files: int = 0
    errors: int = 0
    words: list[str] = field(default_factory=list)   # palabras de los campos con nombre que aparecen

    @property
    def unknown_hashes(self) -> set[int]:
        return {u.hash for u in self.unknown}

    @property
    def percent(self) -> float:
        return 100.0 * self.named / self.hashes if self.hashes else 100.0


def _numbered(names: list[str]) -> set[str]:
    out: set[str] = set()
    for n in names:
        m = _NUM.match(n)
        if m:
            base, dig = m.groups()
            for i in range(100):
                out.add(f"{base}{i:0{len(dig)}d}")
                out.add(f"{base}{i}")
    return out


def analyze(index: Index, dic: RgdDictionary, cache: DerivedCache | None = None,
            progress: Progress | None = None, *, combinations: bool = True) -> Coverage:
    """Cobertura del diccionario en los RGD del mod y nombres nuevos comprobados (sin guardarlos)."""
    cache = cache or DerivedCache.memory()
    cov = Coverage()
    total: Counter[int] = Counter()
    primer_archivo: dict[int, str] = {}
    palabras: set[str] = set()
    paths = index.under("attrib", ".rgd")
    for n, p in enumerate(paths, 1):
        e = index.winner(p)
        try:
            cuenta, pal = cache.get("nombres", e, extract_names)
        except Exception:
            cov.errors += 1
            continue
        cov.files += 1
        total.update(cuenta)
        for h in cuenta:
            primer_archivo.setdefault(h, p)
        palabras |= pal
        if progress and n % 250 == 0:
            progress("recorriendo los RGD", n, len(paths))
    cache.prune("nombres", {cache.key(index.winner(p)) for p in paths})

    faltan = {h for h in total if h not in dic}
    candidatos = palabras | set(EXTRA_WORDS) | _numbered([n for _h, n in dic.items()])
    for c in candidatos:
        if c.isascii():
            h = name_hash(c)
            if h in faltan and h not in cov.learned:
                cov.learned[h] = c

    def etiqueta(h: int) -> str:
        return dic.name_of(h) or cov.learned.get(h) or f"0x{h:08x}"

    cov.words = sorted({w for h in total if h not in faltan or h in cov.learned
                        for w in etiqueta(h).lower().split("_")
                        if w and w.isascii() and (w.isidentifier() or w.isdigit())})
    cov.hashes = len(total)
    cov.occurrences = sum(total.values())
    sin = faltan - set(cov.learned)
    cov.named = cov.hashes - len(sin)
    cov.unnamed_occurrences = sum(total[h] for h in sin)
    if combinations and sin:
        nuevos = guess_combinations(sin, cov.words, progress=progress)
        cov.learned.update(nuevos)
        sin -= set(nuevos)
        cov.named = cov.hashes - len(sin)
        cov.unnamed_occurrences = sum(total[h] for h in sin)
    # Dónde aparece cada hash que falta: se lee solo un archivo por hash.
    for h in sin:
        f = primer_archivo[h]
        try:
            ruta = _first_path(index.read(f), h)
        except Exception:
            ruta = (h,)
        cov.unknown.append(Unknown(h, total[h], f, "/".join(etiqueta(x) for x in ruta)))
    cov.unknown.sort(key=lambda u: -u.count)
    return cov


def guess_combinations(unknown: set[int], words: list[str], *,
                       progress: Progress | None = None) -> dict[int, str]:
    """Prueba `palabra_palabra` con `words` (Coverage.words: las palabras de los campos que aparecen en los
    RGD del mod, no las 112.000 del diccionario, que darían horas). Del orden de 10 a 30 s."""
    vocab = sorted(set(words))
    out: dict[int, str] = {}
    for i, a in enumerate(vocab):
        for b in vocab:
            nombre = f"{a}_{b}"
            h = name_hash(nombre)
            if h in unknown and h not in out:
                out[h] = nombre
        if progress and i % 50 == 0:
            progress("probando combinaciones", i, len(vocab))
    return out


def save_names(names: dict[int, str], file: str = LEARNED_FILE) -> Path:
    """Agrega nombres a un RGD_DIC del usuario (los que ya estaban se conservan)."""
    d = user_dic_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / file
    dic = RgdDictionary.load(p) if p.is_file() else RgdDictionary()
    for h, n in names.items():
        dic.add_hash(h, n)
    dic.save(p)
    return p


def try_name(name: str, unknown: set[int]) -> tuple[int, bool]:
    """Hash de un nombre propuesto y si corresponde a uno de los que faltan."""
    name = name.strip()
    if not name or not name.isascii():
        raise ValueError("El nombre tiene que ser texto ASCII, sin espacios al inicio ni al final.")
    h = name_hash(name)
    return h, h in unknown
