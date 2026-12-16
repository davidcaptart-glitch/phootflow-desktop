"""Historial de Graphics (sin Qt): pasos que comparten las páginas que no cambian.

Antes cada paso era el diseño entero en un JSON: con 30 páginas y algunos vectorizados, ≈310 KB por paso y 64 MB en
200 pasos (y el tope de 120 MB dejaba menos pasos con vectorizados grandes). Ahora un paso (`Snap`) es la cabecera
del diseño (tamaño, nombre, marca…) y una tupla con el JSON de cada página; una página igual que en el paso anterior
reutiliza **el mismo texto** en memoria, así que cada paso nuevo solo ocupa lo que cambió (`size` cuenta los bytes
distintos). Dos pasos iguales se comparan con `==`, como antes con el texto. `changed_pages` dice qué páginas cambian
de un paso a otro sin volver a serializar. Medida: `python tools/bench_graphics_history.py`.
"""
from __future__ import annotations

import json

SKIP = ("page", "elements", "bg", "pages")      # la página activa y su copia no son un cambio; las páginas, aparte


class Snap(tuple):
    """(cabecera JSON, (JSON de cada página, …))."""

    __slots__ = ()

    def __new__(cls, meta: str, pages: tuple):
        return super().__new__(cls, (meta, tuple(pages)))

    @property
    def meta(self) -> str:
        return self[0]

    @property
    def pages(self) -> tuple:
        return self[1]


def snap(d: dict, prev=None) -> Snap:
    """Paso del historial de un diseño ya sincronizado (`G.sync_page`). Reutiliza los textos de `prev` que no
    cambian (cabecera y páginas, por posición y, si se movieron, por contenido)."""
    meta = json.dumps({k: v for k, v in d.items() if k not in SKIP}, sort_keys=True)
    pages = [json.dumps(pg, sort_keys=True) for pg in d.get("pages") or []]
    if isinstance(prev, Snap):
        if prev.meta == meta:
            meta = prev.meta
        old = {p: p for p in prev.pages}           # el mismo contenido → el mismo objeto
        pages = [old.get(p, p) for p in pages]
    return Snap(meta, tuple(pages))


def load(s: Snap) -> dict:
    """El diseño de un paso (sin página activa: quien lo restaura elige cuál)."""
    d = json.loads(s.meta)
    d["pages"] = [json.loads(p) for p in s.pages]
    return d


def changed_pages(a, b) -> list[int]:
    """Índices de las páginas que difieren entre dos pasos (también las que sobran o faltan)."""
    pa = a.pages if isinstance(a, Snap) else ()
    pb = b.pages if isinstance(b, Snap) else ()
    return [j for j in range(max(len(pa), len(pb))) if j >= len(pa) or j >= len(pb) or
            (pa[j] is not pb[j] and pa[j] != pb[j])]


def size(snaps) -> int:
    """Bytes de texto distintos entre todos los pasos (lo compartido cuenta una vez)."""
    seen, tot = set(), 0
    for s in snaps:
        if not isinstance(s, Snap):
            continue
        for t in (s.meta,) + s.pages:
            if id(t) not in seen:
                seen.add(id(t))
                tot += len(t)
    return tot


def trim(stack: list, max_steps: int = 200, max_bytes: int = 120_000_000, keep=()) -> None:
    """Quita los pasos más antiguos de `stack` hasta `max_steps` y `max_bytes` (contando también `keep`, los pasos
    que siguen vivos fuera de la pila: el actual y los de rehacer). Deja al menos uno."""
    del stack[:-max_steps]
    while len(stack) > 1 and size(list(stack) + list(keep)) > max_bytes:
        stack.pop(0)
