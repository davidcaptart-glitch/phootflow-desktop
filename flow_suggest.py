"""FLOW · sugerencias de composición de una página (sin interfaz, sin IA en la nube).

Para las fotos de una página propone otras distribuciones: las plantillas de STORY (`flow_story.LAYOUTS`) para 1–4
fotos y cuadrículas para más, probando el orden de las fotos que menos recorta (las verticales en celdas
verticales). Cada sugerencia dice cuánto recorta de media y si mejora lo que hay. Aplicar solo cambia la caja de los
marcos de foto (y centra el encuadre: zoom 1, punto en el centro); textos, formas y lo bloqueado no se tocan.
Las cajas se calculan dentro del hueco que dejan los textos de la página (arriba o abajo) si los hay.
"""
from __future__ import annotations

import itertools
import math

import flow_story as FS

MAX_PERM = 24


def frames(doc: dict, i: int) -> list[dict]:
    """Marcos de foto con foto de la página, en orden de lectura (los bloqueados no cuentan)."""
    els = [e for e in doc["pages"][i]["elements"] if e.get("type") == "image" and (e.get("path") or e.get("asset"))
           and not e.get("locked") and not e.get("hidden") and not e.get("table")]
    return sorted(els, key=lambda e: (round(e["y"] / max(doc["h"] * 0.05, 1)), e["x"]))


def _aspect(e: dict, size_of) -> float:
    try:
        w, h = size_of(e["path"]) if e.get("path") else (0, 0)
    except Exception:
        w = h = 0
    return (w / h) if w and h else max(e["w"], 1e-6) / max(e["h"], 1e-6)


def free_area(doc: dict, i: int) -> tuple[float, float, float, float]:
    """Zona de márgenes sin la franja de arriba o de abajo que ocupan los textos y formas (no las fotos)."""
    x, y, w, h = FS.area(doc, i)
    top, bottom = y, y + h
    for e in doc["pages"][i]["elements"]:
        if e.get("type") in ("image",) or e.get("hidden") or e.get("toc"):
            continue
        ey0, ey1 = e["y"], e["y"] + e["h"]
        if ey1 <= y or ey0 >= y + h or e["x"] + e["w"] <= x or e["x"] >= x + w:
            continue
        mid = (ey0 + ey1) / 2
        if mid < y + h * 0.35:
            top = max(top, ey1 + FS.gap(doc))
        elif mid > y + h * 0.65:
            bottom = min(bottom, ey0 - FS.gap(doc))
    if bottom - top < h * 0.4:            # textos en medio o demasiado: toda la zona
        return x, y, w, h
    return x, top, w, bottom - top


def _grid(n: int, aspect: float) -> list[tuple[str, list[tuple]]]:
    out = []
    for cols in range(2, min(n, 6) + 1):
        rows = math.ceil(n / cols)
        if rows > 6 or rows * cols - n >= cols:
            continue
        cells = []
        for k in range(n):
            r, c = divmod(k, cols)
            in_row = cols if r < rows - 1 else n - cols * (rows - 1)
            cw = 1 / in_row
            cells.append((c * cw, r / rows, cw, 1 / rows))
        out.append((f"Cuadrícula {cols} × {rows}", cells))
    return out


def _layouts(n: int, aspect: float):
    return FS.LAYOUTS.get(n) or _grid(n, aspect)


def _boxes(doc, area, cells):
    x, y, w, h = area
    g = FS.gap(doc)
    out = []
    for cx, cy, cw, ch in cells:
        fx, fy = x + cx * w + (g / 2 if cx > 0 else 0), y + cy * h + (g / 2 if cy > 0 else 0)
        fw = cw * w - (g / 2 if cx > 0 else 0) - (g / 2 if cx + cw < 0.999 else 0)
        fh = ch * h - (g / 2 if cy > 0 else 0) - (g / 2 if cy + ch < 0.999 else 0)
        out.append((fx, fy, max(1.0, fw), max(1.0, fh)))
    return out


def _loss(aspects, boxes):
    return sum(FS._crop_loss(a, b[2] / b[3]) for a, b in zip(aspects, boxes)) / max(1, len(aspects))


def current_loss(doc: dict, i: int, size_of=None) -> float:
    els = frames(doc, i)
    if not els:
        return 0.0
    size_of = size_of or _qt_size
    return _loss([_aspect(e, size_of) for e in els], [(e["x"], e["y"], e["w"], e["h"]) for e in els])


def _qt_size(path):
    from PySide6.QtGui import QImageReader
    s = QImageReader(path).size()
    return s.width(), s.height()


def suggest(doc: dict, i: int, size_of=None, limit: int = 6) -> list[dict]:
    """[{name, boxes: [(x, y, w, h)] en el orden de `frames`, loss, better}] de menos a más recorte."""
    els = frames(doc, i)
    if not els:
        return []
    size_of = size_of or _qt_size
    aspects = [_aspect(e, size_of) for e in els]
    area = free_area(doc, i)
    now = _loss(aspects, [(e["x"], e["y"], e["w"], e["h"]) for e in els])
    out = []
    n = len(els)
    for name, cells in _layouts(n, area[2] / max(area[3], 1e-6)):
        boxes = _boxes(doc, area, cells)
        best = None
        perms = itertools.permutations(range(n)) if n <= 4 else [tuple(range(n))]
        for perm in itertools.islice(perms, MAX_PERM):
            # perm[k] = foto que va en la celda k
            assigned = [None] * n
            for cell, ph in enumerate(perm):
                assigned[ph] = boxes[cell]
            loss = _loss(aspects, assigned)
            if best is None or loss < best[0] - 1e-9:
                best = (loss, assigned)
        out.append({"name": name, "boxes": best[1], "loss": best[0], "better": best[0] < now - 0.02})
    out.sort(key=lambda s: s["loss"])
    return out[:limit]


def apply(doc: dict, i: int, suggestion: dict) -> int:
    """Pone las fotos de la página en las cajas de la sugerencia. Devuelve cuántos marcos movió."""
    els = frames(doc, i)
    if len(els) != len(suggestion["boxes"]):
        return 0
    for e, (x, y, w, h) in zip(els, suggestion["boxes"]):
        e.update(x=x, y=y, w=w, h=h, zoom=1.0, fx=0.5, fy=0.5, rot=0.0)
    return len(els)
