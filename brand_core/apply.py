"""Aplicar una marca a un documento (sin Qt). Una sola implementación para Flow y Graphics.

Antes había dos: `flow_model.apply_brand` (fuentes por el **papel** del texto y colores a la paleta) y
`graphics_engine.apply_brand` (solo fuentes, por tamaño). Las dos siguen existiendo con su nombre y llaman aquí.

La marca puede venir en cualquiera de sus formas: una marca de `brand_core` (`.pfbrand`), una marca antigua de la
biblioteca de Flow ({"colors", "fonts": {title, body}}) o el kit de Graphics ({"colors", "title_font",
"body_font"}). Si es una marca de `brand_core`, el documento guarda `model.ref` para saber después si se ha quedado
atrás (`model.stale`).

Nunca se tocan fotos, recursos enlazados, capas técnicas ni lo transparente. Quien llama hace el deshacer.
"""
from __future__ import annotations

import graphics_engine as G

from brand_core import model as BM


# ------------------------------------------------------------------ utilidades (antes en flow_model)
def text_role(el: dict) -> str:
    """title / subtitle / body: el guardado al crearlo o, en textos antiguos, por su aspecto."""
    if el.get("role") in ("title", "subtitle", "body"):
        return el["role"]
    size = float(el.get("size", 0))
    return "title" if el.get("bold") and size >= 40 else "subtitle" if size >= 40 else "body"


def _rgb(c: str):
    c = (c or "").lstrip("#")
    if len(c) < 6:
        return None
    try:
        return tuple(int(c[k:k + 2], 16) for k in (0, 2, 4))
    except ValueError:
        return None


def nearest_color(c: str, palette: list[str]) -> str:
    """El color de la paleta más parecido (distancia «redmean», cercana a la percepción). Conserva el alfa."""
    a = _rgb(c)
    pal = [(p, _rgb(p)) for p in palette if _rgb(p)]
    if a is None or not pal:
        return c

    def dist(b):
        rm = (a[0] + b[0]) / 2
        dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
        return (2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db
    best = min(pal, key=lambda pb: dist(pb[1]))[0][:7]
    alpha = c.lstrip("#")[6:8]
    return best + alpha if alpha and alpha.upper() != "FF" else best


def parts(brand: dict) -> tuple[list[str], dict, dict | None]:
    """(paleta, {"title", "body"}, referencia o None) de una marca en cualquiera de sus formas."""
    if brand.get("format") == BM.FORMAT:
        return BM.palette(brand), BM.fonts_for(brand), BM.ref(brand)
    fonts = dict(brand.get("fonts") or {})
    fonts.setdefault("title", brand.get("title_font", ""))
    fonts.setdefault("body", brand.get("body_font", ""))
    if not fonts["title"]:
        fonts["title"] = brand.get("title_font", "")
    if not fonts["body"]:
        fonts["body"] = brand.get("body_font", "")
    return [c for c in brand.get("colors") or [] if isinstance(c, str) and _rgb(c)], fonts, None


def _recolor(e: dict, pal: list[str]) -> None:
    for k in ("color", "fill", "stroke"):
        v = e.get(k)
        transparent = isinstance(v, str) and len(v.lstrip("#")) == 8 and v.endswith("00")
        if isinstance(v, str) and _rgb(v) and not transparent:
            e[k] = nearest_color(v, pal)


# ------------------------------------------------------------------ Flow
def apply_flow(doc: dict, brand: dict, pages: list[int] | None = None, fonts: bool = True,
               recolor: bool = False) -> int:
    """Tipografía de títulos y de texto según el papel de cada texto y, si se pide, los colores de textos, formas,
    conectores y fondos al color de la paleta más parecido. También los estilos de párrafo y las historias. Devuelve
    cuántos elementos cambiaron."""
    idx = range(len(doc["pages"])) if pages is None else pages
    pal, bf, ref = parts(brand)
    n = 0
    targets = [doc["pages"][i] for i in idx] + (doc["masters"] if pages is None else [])
    for pg in targets:
        if recolor and pal and "bg" in pg:
            pg["bg"] = nearest_color(pg["bg"], pal)
        for e in pg["elements"]:
            if e.get("tech") or e.get("asset"):
                continue
            before = (e.get("font"), e.get("color"), e.get("fill"), e.get("stroke"))
            if fonts and e.get("type") == "text":
                f = bf.get("title") if text_role(e) in ("title", "subtitle") else bf.get("body")
                if f:
                    e["font"] = f
                    if not e.get("story"):      # los marcos enlazados no crecen: el texto pasa al siguiente
                        e["h"] = max(e["h"], G.text_height(e))
            if recolor and pal:
                _recolor(e, pal)
            if before != (e.get("font"), e.get("color"), e.get("fill"), e.get("stroke")):
                n += 1
    doc["brand"] = {"id": brand.get("id", ""), "name": brand.get("name", ""), "colors": pal,
                    "fonts": {"title": bf.get("title", ""), "body": bf.get("body", "")}}
    if ref:
        doc["brand"].update(revision=ref["revision"], fp=ref["fp"])
    st = doc.get("styles") if isinstance(doc.get("styles"), dict) else {}
    if (fonts and (bf.get("title") or bf.get("body"))) or (recolor and pal):
        for ps in st.get("para") or []:     # los estilos de párrafo también: si no, los textos volverían atrás
            if fonts and "font" in ps:
                f = bf.get("title") if ps["id"] in ("titulo", "subtitulo") else bf.get("body")
                ps["font"] = f or ps["font"]
            if fonts and ps["id"] in ("titulo", "subtitulo") and bf.get("title") and "font" not in ps:
                ps["font"] = bf["title"]
            if recolor and pal and isinstance(ps.get("color"), str) and _rgb(ps["color"]):
                ps["color"] = nearest_color(ps["color"], pal)
        for story in (doc.get("stories") or {}).values():
            fmt = story.setdefault("fmt", {})
            if fonts and bf.get("body") and not story.get("pstyle"):
                fmt["font"] = bf["body"]
            if recolor and pal and isinstance(fmt.get("color"), str) and _rgb(fmt["color"]):
                fmt["color"] = nearest_color(fmt["color"], pal)
        if st.get("para") or doc.get("stories"):
            import flow_text as FT
            FT.apply_styles(doc)
    return n


# ------------------------------------------------------------------ Graphics
def apply_graphics(d: dict, brand: dict, recolor: bool = False, fonts: bool = True,
                   pages: list[int] | None = None) -> int:
    """Fuentes de la marca en todos los textos de un diseño de Graphics (título = los que miden al menos el 6 % del
    lado menor de la página; el resto, texto) y, si se pide, colores a la paleta. Devuelve cuántos textos tomaron la
    fuente de la marca (como antes `G.apply_brand`). `fonts=False` deja las fuentes; `pages` = solo esas páginas
    (el fondo común del diseño solo cambia con todas)."""
    pal, bf, ref = parts(brand)
    n = 0
    G.sync_page(d)
    m = min(d["w"], d["h"])
    for i, pg in enumerate(d["pages"]):
        if pages is not None and i not in pages:
            continue
        for e in pg["elements"]:
            if recolor and pal and e.get("type") in ("text", "shape", "vector"):
                _recolor(e, pal)
            if e["type"] != "text" or not fonts:
                continue
            f = bf.get("title") if e.get("size", 0) >= 0.06 * m else bf.get("body")
            if f:
                e["font"] = f
                G.fit_text(e)
                n += 1
        if recolor and pal and isinstance(pg.get("bg"), str) and _rgb(pg["bg"]):
            pg["bg"] = nearest_color(pg["bg"], pal)
    if recolor and pal and pages is None and isinstance(d.get("bg"), str) and _rgb(d["bg"]):
        d["bg"] = nearest_color(d["bg"], pal)
    if ref:
        d["brand"] = ref
    return n
