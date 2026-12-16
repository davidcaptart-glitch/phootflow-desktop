"""FLOW · cuadrícula base (sin interfaz).

Como en las maquetadoras: unas líneas horizontales cada `size` px desde el margen de arriba (+ `offset`) sobre las
que se apoyan las líneas de texto, para que las columnas y las páginas enfrentadas casen. `doc["layout"]["baseline"]`
= {size, offset, show}; None = sin cuadrícula.

Ajustar un texto a la cuadrícula cambia dos cosas: el interlineado (el paso de línea pasa a ser un múltiplo de la
cuadrícula; el motor de Graphics pone las líneas cada `alto de la fuente × line`) y la posición del marco (la primera
línea base cae en una línea de la cuadrícula, nunca más arriba de donde estaba). En un texto con estilo, el
interlineado va como modificación local (`over`) o se ajusta en el estilo con `snap_styles`. Las historias se
ajustan una vez (el interlineado es de la historia) y cada marco en su sitio.
"""
from __future__ import annotations

import math

import graphics_engine as G
import flow_model as FM
import flow_text as FT


def grid(doc: dict) -> dict | None:
    g = doc["layout"].get("baseline")
    return g if isinstance(g, dict) and float(g.get("size") or 0) > 0 else None


def set_grid(doc: dict, size: float | None, offset: float = 0.0, show: bool = True) -> dict | None:
    """Pone (o quita con size None/0) la cuadrícula. Devuelve la nueva."""
    if not size or size <= 0:
        doc["layout"].pop("baseline", None)
        return None
    doc["layout"]["baseline"] = {"size": float(size), "offset": float(offset), "show": bool(show)}
    return doc["layout"]["baseline"]


def suggest_size(doc: dict) -> float:
    """El paso de línea del estilo de cuerpo (redondeado a 0,5 px): lo habitual."""
    FT.ensure_styles(doc)
    body = FT.resolve_para(doc, "cuerpo")
    el = {"font": body.get("font", "Segoe UI"), "size": body.get("size", 12), "bold": body.get("bold"),
          "italic": body.get("italic"), "line": body.get("line", 1.15)}
    return max(1.0, round(_metrics(el)[0] * float(el["line"]) * 2) / 2)


def lines(doc: dict, i: int) -> list[float]:
    """Las y de las líneas de la cuadrícula en la página i (entre los márgenes de arriba y de abajo)."""
    g = grid(doc)
    if not g:
        return []
    _, h = FM.page_size(doc, doc["pages"][i])
    t, _, b, _ = FM.margins(doc, i)
    out, y = [], t + g["offset"]
    while y <= h - b + 1e-6:
        out.append(y)
        y += g["size"]
    return out


def _metrics(el: dict) -> tuple[float, float]:
    """(alto de la fuente, ascendente) en px del documento, como los mide el motor de Graphics."""
    from PySide6.QtGui import QFontMetricsF
    fm = QFontMetricsF(G.text_font(el))
    return fm.height(), fm.ascent()


def snapped_line(el: dict, size: float) -> float:
    """El factor de interlineado más cercano al actual que da un paso múltiplo de la cuadrícula."""
    h, _ = _metrics(el)
    k = max(1, round(h * float(el.get("line", 1.15)) / size))
    return k * size / h


def first_baseline(el: dict) -> float:
    """Distancia del borde de arriba del marco a la primera línea base."""
    h, asc = _metrics(el)
    lf = float(el.get("line", 1.15))
    return (h * lf - h) / 2 + asc


def _snap_y(doc: dict, i: int, el: dict, g: dict) -> None:
    t = FM.margins(doc, i)[0] + g["offset"]
    base = el["y"] + first_baseline(el)
    k = math.ceil((base - t) / g["size"] - 1e-6)
    el["y"] = t + k * g["size"] - first_baseline(el)


def snap_text(doc: dict, el: dict) -> bool:
    """Ajusta un texto (o la historia entera a la que pertenece) a la cuadrícula. True si había cuadrícula."""
    g = grid(doc)
    if not g or el.get("type") != "text":
        return False
    st = FT.story_of(doc, el)
    lf = snapped_line(el, g["size"])
    target = st if st else el
    if target.get("pstyle") or st:
        FT.set_text_prop(doc, target, "line", lf)
    else:
        el["line"] = lf
    FT.apply_styles(doc)
    where = {e["id"]: k for k, pg in enumerate(doc["pages"]) for e in pg["elements"]}
    frames = [e for pg in doc["pages"] for e in pg["elements"] if st and e.get("id") in st["frames"]] if st else [el]
    for f in frames:
        _snap_y(doc, where[f["id"]], f, g)
    if st:
        FT.reflow(doc)
    return True


def snap_page(doc: dict, i: int) -> int:
    """Ajusta todos los textos de la página (no los de tablas ni el índice ni los bloqueados). Devuelve cuántos."""
    n, done = 0, set()
    for el in list(doc["pages"][i]["elements"]):
        if el.get("type") != "text" or el.get("locked") or el.get("table") or el.get("toc"):
            continue
        st = FT.story_of(doc, el)
        key = st["id"] if st else el["id"]
        if key in done:
            continue
        done.add(key)
        n += bool(snap_text(doc, el))
    return n


def snap_styles(doc: dict, sids: list[str] | None = None) -> list[str]:
    """Pone en los estilos de párrafo (todos o los dados) el interlineado que encaja en la cuadrícula.
    Devuelve los que cambió."""
    g = grid(doc)
    if not g:
        return []
    FT.ensure_styles(doc)
    changed = []
    for s in FT.styles(doc)["para"]:
        sid = s["id"]
        if sids is not None and sid not in sids:
            continue
        r = FT.resolve_para(doc, sid)
        el = {"font": r.get("font", "Segoe UI"), "size": r.get("size", 12), "bold": r.get("bold"),
              "italic": r.get("italic"), "line": r.get("line", 1.15)}
        lf = round(snapped_line(el, g["size"]), 4)
        if abs(lf - float(el["line"])) > 1e-4:
            s["line"] = lf
            changed.append(sid)
    FT.apply_styles(doc)
    FT.reflow(doc)
    return changed


def on_grid(doc: dict, i: int, el: dict, tol: float = 0.5) -> bool:
    """¿La primera línea base del texto cae en la cuadrícula y el paso es múltiplo? (para el preflight o avisos)"""
    g = grid(doc)
    if not g or el.get("type") != "text":
        return True
    h, _ = _metrics(el)
    step = h * float(el.get("line", 1.15))
    t = FM.margins(doc, i)[0] + g["offset"]
    base = el["y"] + first_baseline(el) - t
    r1 = abs(base / g["size"] - round(base / g["size"])) * g["size"]
    r2 = abs(step / g["size"] - round(step / g["size"])) * g["size"]
    return r1 <= tol and r2 <= tol and round(step / g["size"]) >= 1
