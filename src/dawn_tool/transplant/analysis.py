"""Comparación del árbol de dependencias con el mod de destino (fase (a) del trasplante).

Para cada archivo del árbol (deps.build sobre el origen):

- **falta**: el destino no lo tiene; se copia.
- **igual**: el destino tiene el mismo contenido; no se copia.
- **del juego**: el origen usa la versión del juego base, que el destino también tiene (quizá cambiada por el
  destino para todas sus unidades); no se copia.
- **choca**: el destino tiene un archivo distinto con esa ruta; en la fase (b) se copia con otro nombre y se
  actualizan las referencias.

Los textos: **falta** (el ID no existe en el destino), **igual** o **choca** (el destino usa ese ID para otro
texto: hay que renumerarlo). Los requisitos se revisan contra el destino: si el edificio, la investigación o el
addon que pide no existe allí, la unidad no se podrá conseguir hasta cambiar el requisito o traerlo también.

En el clonado (origen = destino) todo sale «igual»: la copia la decide la fase (b).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from dawn_tool.diff.conflicts import GAME_MODULES
from dawn_tool.index.indexer import Index
from dawn_tool.transplant.deps import Dep, DepTree, Ref

FALTA, IGUAL, DEL_JUEGO, CHOCA = "falta", "igual", "del juego", "choca"
TEXTO_FALTA, TEXTO_IGUAL, TEXTO_CHOCA, TEXTO_SIN = "falta", "igual", "choca", "sin texto en el origen"


@dataclass
class FileStatus:
    dep: Dep
    status: str
    size: int = 0
    module_src: str = ""
    module_dst: str = ""


@dataclass
class TextStatus:
    id: int
    status: str
    text: str = ""
    dst_text: str = ""
    used_by: list[str] = field(default_factory=list)


@dataclass
class ReqStatus:
    ref: Ref
    in_dst: bool
    in_tree: bool       # el destino del requisito ya viene en el trasplante


@dataclass
class Analysis:
    tree: DepTree
    src: str
    dst: str
    files: list[FileStatus] = field(default_factory=list)
    texts: list[TextStatus] = field(default_factory=list)
    requirements: list[ReqStatus] = field(default_factory=list)

    def by_status(self, status: str) -> list[FileStatus]:
        return [f for f in self.files if f.status == status]

    @property
    def to_copy(self) -> list[FileStatus]:
        return [f for f in self.files if f.status in (FALTA, CHOCA)]

    @property
    def broken_requirements(self) -> list[ReqStatus]:
        return [r for r in self.requirements if not r.in_dst and not r.in_tree]

    def summary(self) -> str:
        c = Counter(f.status for f in self.files)
        t = Counter(x.status for x in self.texts)
        mb = sum(f.size for f in self.to_copy) / 1e6
        partes = [f"{len(self.files)} archivos: {c[FALTA]} faltan en el destino, {c[CHOCA]} chocan, "
                  f"{c[IGUAL]} ya están y {c[DEL_JUEGO]} son del juego ({mb:.1f} MB para copiar)",
                  f"{len(self.texts)} textos: {t[TEXTO_FALTA]} faltan, {t[TEXTO_CHOCA]} chocan con otro texto del "
                  f"destino y {t[TEXTO_IGUAL]} ya están"]
        if t[TEXTO_SIN]:
            partes[-1] += f" ({t[TEXTO_SIN]} sin texto en el origen)"
        rotos = len({r.ref.target or r.ref.value for r in self.broken_requirements})
        partes.append(f"{len({r.ref.target or r.ref.value for r in self.requirements})} requisitos distintos"
                      + (f", {rotos} no existen en el destino" if rotos else ", todos existen en el destino"))
        if self.tree.missing:
            partes.append(f"{len(self.tree.missing)} referencias que no existen ni en el origen")
        return ". ".join(partes) + "."


def _same_bytes(a, b) -> bool:
    if a.size != b.size:
        return False
    if a.source is b.source and a.path == b.path:
        return True
    try:
        return a.read() == b.read()
    except Exception:
        return False


def analyze(tree: DepTree, src: Index, dst: Index, src_texts=None, dst_texts=None) -> Analysis:
    """`src_texts` y `dst_texts`: TextCatalog del origen y del destino (sin ellos no se revisan los textos)."""
    an = Analysis(tree, src.resolved.name, dst.resolved.name)
    for dep in tree.files.values():
        a = src.winner(dep.path)
        if a is None:
            continue
        b = dst.winner(dep.path)
        st = FileStatus(dep, FALTA, a.size, a.source.module)
        if b is not None:
            st.module_dst = b.source.module
            if a.source.module.lower() in GAME_MODULES:
                # El origen usa el del juego. Si el destino lo cambió, ese cambio es de todo el destino (un
                # efecto o una formación que usan muchas unidades): no se pisa.
                st.status = DEL_JUEGO
            else:
                st.status = IGUAL if _same_bytes(a, b) else CHOCA
        an.files.append(st)
    if src_texts is not None and dst_texts is not None:
        for i in sorted(tree.texts):
            s = src_texts.text(i)
            d = dst_texts.text(i)
            ts = TextStatus(i, TEXTO_FALTA, s[0] if s else "", d[0] if d else "", sorted(set(tree.texts[i])))
            if s is None:
                ts.status = TEXTO_SIN
            elif d is not None:
                ts.status = TEXTO_IGUAL if d[0] == s[0] else TEXTO_CHOCA
            an.texts.append(ts)
    for r in tree.requirements:
        target = r.target
        an.requirements.append(ReqStatus(r, bool(target) and target in dst, bool(target) and target in tree.files))
    return an
