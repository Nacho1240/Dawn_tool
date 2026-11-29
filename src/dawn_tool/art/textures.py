"""Revisor de rutas de texturas (herramienta 2a).

Un modelo .whm nombra sus texturas de dos formas (docs/REFERENCIA.md, sección 0):
- `RSGM/SSHR` (DATA): textura externa; el nombre es la ruta sin extensión
  ('art/ebps/races/chaos/texture_share/khorne') y el juego carga '<nombre>.rsh'.
- `RSGM/TXTR` (FOLD): textura incrustada en el propio modelo; no hace falta archivo.

Para cada textura externa se busca la .rsh en el índice (mod, requeridos y
juego base). Si falta, se dice si existe con otra extensión (.rtx, .wtp, .dds,
.tga) o con un nombre parecido en otra carpeta, que suele ser la causa.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from dawn_tool.formats.chunky import iter_headers
from dawn_tool.index.indexer import Index
from dawn_tool.vfs import paths as vpaths

OTHER_EXTS = (".rtx", ".wtp", ".dds", ".tga")
Status = Literal["ok", "falta", "otra_extension", "incrustada"]


@dataclass(frozen=True)
class TextureRef:
    model: str
    name: str                 # tal como lo guarda el modelo
    kind: Literal["externa", "incrustada"]
    expected: str             # ruta normalizada que busca el juego ('...khorne.rsh')
    status: Status
    found_in: str | None = None          # origen que la tiene (label)
    alternatives: tuple[str, ...] = ()   # otras extensiones o nombres parecidos

    @property
    def problem(self) -> bool:
        return self.status in ("falta", "otra_extension")


@dataclass
class TextureReport:
    refs: list[TextureRef] = field(default_factory=list)
    models: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)   # modelos que no se pudieron leer
    seconds: float = 0.0

    @property
    def problems(self) -> list[TextureRef]:
        return [r for r in self.refs if r.problem]


def model_textures(index: Index, model: str, data: bytes | None = None) -> list[TextureRef]:
    data = index.read(model) if data is None else data
    out: list[TextureRef] = []
    seen: set[str] = set()
    for h in iter_headers(data, source=model):
        if len(h.path) != 2 or h.path[0] != "RSGM":
            continue
        if h.path[1] == "SSHR" and h.type == "DATA" and h.name:
            exp = vpaths.normalize(h.name) + ".rsh"
            if exp in seen:
                continue
            seen.add(exp)
            out.append(_check(index, model, h.name, exp))
        elif h.path[1] == "TXTR" and h.type == "FOLD" and h.name:
            out.append(TextureRef(model, h.name, "incrustada", vpaths.normalize(h.name), "incrustada"))
    return out


def _check(index: Index, model: str, name: str, expected: str) -> TextureRef:
    e = index.winner(expected)
    if e is not None:
        return TextureRef(model, name, "externa", expected, "ok", e.source.label)
    base = expected[:-4]
    otras = tuple(base + x for x in OTHER_EXTS if base + x in index)
    if otras:
        return TextureRef(model, name, "externa", expected, "otra_extension", None, otras)
    return TextureRef(model, name, "externa", expected, "falta", None, tuple(index.similar(expected, limit=3)))


def check_models(index: Index, models: list[str] | None = None,
                 progress: Callable[[str, int, int], None] | None = None) -> TextureReport:
    """Revisa todos los modelos (o los indicados). Un modelo dañado no corta la revisión."""
    t0 = time.perf_counter()
    models = models if models is not None else index.under("art", ".whm")
    rep = TextureReport(models=len(models))
    for n, m in enumerate(models, 1):
        try:
            rep.refs.extend(model_textures(index, m))
        except Exception as ex:
            rep.errors.append((m, f"{type(ex).__name__}: {ex}"))
        if progress and (n % 100 == 0 or n == len(models)):
            progress("modelos", n, len(models))
    rep.seconds = time.perf_counter() - t0
    return rep


def explain(r: TextureRef) -> str:
    """Causa y acción, en español, para mostrar en la interfaz."""
    if r.status == "ok":
        return f"Bien: se carga desde {r.found_in}."
    if r.status == "incrustada":
        return "Textura incrustada en el modelo: no necesita archivo."
    if r.status == "otra_extension":
        return (f"Falta {vpaths.name(r.expected)}, pero existe {', '.join(vpaths.name(a) for a in r.alternatives)}. "
                "El modelo pide la textura .rsh: conviértela a .rsh o cambia la textura en el modelo.")
    if r.alternatives:
        return (f"No existe {r.expected}. Parecidas: {', '.join(r.alternatives)}. Puede que la carpeta o el "
                "nombre estén mal escritos en el modelo, o que falte copiar la textura al mod.")
    return f"No existe {r.expected} ni nada parecido: falta copiar la textura al mod (el modelo se verá sin textura)."
