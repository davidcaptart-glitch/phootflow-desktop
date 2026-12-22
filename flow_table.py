"""FLOW · tablas (sin interfaz).

Una tabla vive en `doc["tables"][id]` (celdas, anchos de columna en fracciones, cabecera, colores y dónde está) y se
dibuja como un **grupo** de elementos normales de Graphics: un rectángulo y un texto por celda, marcados
`table` = id. Así se ve, se exporta y pasa a Graphics o al PDF sin que ningún pintor sepa de tablas (como los
conectores). `layout` la vuelve a generar al cambiar celdas, filas o columnas; el alto de cada fila es el del texto
más alto. Se puede crear desde una hoja CSV/XLSX (`flow_merge.read_table`).
"""
from __future__ import annotations

import copy

import graphics_engine as G
import flow_model as FM
import flow_text as FT

STYLE = {"header_fill": "#1F2534", "header_color": "#FFFFFF", "fill": "#FFFFFF", "band": "#F3F4F8",
         "color": "#05070F", "line": "#C9CCD6", "line_w": 1.0, "pad": 0.5, "banded": True}


def tables(doc: dict) -> dict:
    t = doc.setdefault("tables", {})
    if not isinstance(t, dict):
        doc["tables"] = t = {}
    return t


def new_table(doc: dict, i: int, rows: list[list], x: float | None = None, y: float | None = None,
              w: float | None = None, header: bool = True, widths: list[float] | None = None,
              style: dict | None = None) -> dict:
    """Tabla nueva en la página i (dentro de los márgenes si no se da sitio). Devuelve la tabla."""
    rows = [[str(c) if c is not None else "" for c in r] for r in rows] or [[""]]
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    pw, _ = FM.page_size(doc, doc["pages"][i])
    t_, r_, _, l_ = FM.margins(doc, i)
    tid = "t" + G.new_id()[:10]
    t = {"id": tid, "page": doc["pages"][i]["id"], "x": l_ if x is None else x, "y": t_ if y is None else y,
         "w": (pw - l_ - r_) if w is None else w, "rows": rows, "header": bool(header),
         "widths": _norm(widths, ncol), "style": dict(STYLE, **(style or {}))}
    tables(doc)[tid] = t
    layout(doc, tid)
    return t


def from_sheet(doc: dict, i: int, path: str, **kw) -> dict:
    """Tabla con el contenido de un CSV o XLSX (primera fila = cabecera)."""
    import flow_merge as MG
    cols, recs = MG.read_table(path)
    return new_table(doc, i, [list(cols)] + [[r.get(c, "") for c in cols] for r in recs], header=True, **kw)


def _norm(widths, n):
    if not widths or len(widths) != n or min(widths) <= 0:
        return [1.0 / n] * n
    s = float(sum(widths))
    return [w / s for w in widths]


def _page_index(doc, t):
    return next((k for k, pg in enumerate(doc["pages"]) if pg["id"] == t["page"]), None)


def elements(doc: dict, tid: str) -> list[dict]:
    return [e for pg in doc["pages"] for e in pg["elements"] if e.get("table") == tid]


def layout(doc: dict, tid: str) -> None:
    """Rehace los elementos de la tabla en el mismo sitio de la pila (encima de lo que tenía debajo)."""
    t = tables(doc)[tid]
    i = _page_index(doc, t)
    if i is None:
        return
    page = doc["pages"][i]
    old = [k for k, e in enumerate(page["elements"]) if e.get("table") == tid]
    at = old[0] if old else len(page["elements"])
    gid = next((page["elements"][k].get("group") for k in old if page["elements"][k].get("group")), None) or \
        "tbl" + tid
    page["elements"] = [e for e in page["elements"] if e.get("table") != tid]
    FT.ensure_styles(doc)
    st = t["style"]
    body = FT.resolve_para(doc, "cuerpo")
    size = float(body.get("size") or 12)
    pad = size * float(st.get("pad", 0.5))
    lw = float(st["line_w"])
    if doc.get("unit") == "mm":                     # en imprenta, nunca una línea que no llega a imprimirse
        lw = max(lw, G.mm_to_px(0.12, doc.get("dpi", G.PRINT_DPI)))
    xs = [t["x"]]
    for f in t["widths"]:
        xs.append(xs[-1] + f * t["w"])
    new, y = [], t["y"]
    for r, row in enumerate(t["rows"]):
        head = t["header"] and r == 0
        texts = []
        for c, val in enumerate(row):
            el = G.text_el({"w": doc["w"], "h": doc["h"]}, val, "body")
            el.update(x=xs[c] + pad, y=y + pad, w=max(1.0, xs[c + 1] - xs[c] - 2 * pad), table=tid, cell=[r, c],
                      group=gid, name=f"Celda {r + 1}·{c + 1}")
            el["pstyle"] = "cuerpo"
            for k, v in body.items():
                if k in FT.PARA_KEYS:
                    el[k] = copy.deepcopy(v)
            el["align"] = "left"
            el["color"] = st["header_color"] if head else st["color"]
            el["bold"] = bool(head or el.get("bold"))
            # lo de la tabla, como cambios sobre el estilo: si no, al aplicar los estilos la cabecera vuelve al
            # color del cuerpo (oscuro sobre su fondo oscuro)
            el["over"] = {"align": "left", "color": el["color"], "bold": el["bold"]}
            el["h"] = G.text_height(el)
            texts.append(el)
        rh = max([e["h"] for e in texts] + [size]) + 2 * pad
        fill = st["header_fill"] if head else (st["band"] if st.get("banded") and r % 2 == 0 else st["fill"])
        for c in range(len(row)):
            new.append(G.base_el("shape", xs[c], y, xs[c + 1] - xs[c], rh, shape="rect", fill=fill,
                                 stroke=st["line"], stroke_w=lw, radius=0.0, table=tid,
                                 cell=[r, c], group=gid, name=f"Fondo {r + 1}·{c + 1}"))
        new += texts
        y += rh
    t["h"] = y - t["y"]
    page["elements"][at:at] = new


def set_cell(doc: dict, tid: str, r: int, c: int, text: str) -> None:
    tables(doc)[tid]["rows"][r][c] = str(text)
    layout(doc, tid)


def insert_row(doc: dict, tid: str, at: int | None = None) -> None:
    t = tables(doc)[tid]
    at = len(t["rows"]) if at is None else max(int(t["header"]), at)
    t["rows"].insert(at, [""] * len(t["widths"]))
    layout(doc, tid)


def remove_row(doc: dict, tid: str, r: int) -> None:
    t = tables(doc)[tid]
    if len(t["rows"]) > 1:
        del t["rows"][r]
        if r == 0:
            t["header"] = False
        layout(doc, tid)


def insert_col(doc: dict, tid: str, at: int | None = None) -> None:
    t = tables(doc)[tid]
    n = len(t["widths"])
    at = n if at is None else at
    for row in t["rows"]:
        row.insert(at, "")
    t["widths"].insert(at, 1.0 / n)
    t["widths"] = _norm(t["widths"], n + 1)
    layout(doc, tid)


def remove_col(doc: dict, tid: str, c: int) -> None:
    t = tables(doc)[tid]
    if len(t["widths"]) > 1:
        for row in t["rows"]:
            del row[c]
        del t["widths"][c]
        t["widths"] = _norm(t["widths"], len(t["widths"]))
        layout(doc, tid)


def set_widths(doc: dict, tid: str, widths: list[float]) -> None:
    t = tables(doc)[tid]
    t["widths"] = _norm(widths, len(t["widths"]))
    layout(doc, tid)


def set_style(doc: dict, tid: str, **kw) -> None:
    t = tables(doc)[tid]
    t["style"].update({k: v for k, v in kw.items() if k in STYLE})
    layout(doc, tid)


def sync_from_elements(doc: dict, tid: str) -> bool:
    """Si se ha movido o escalado el grupo en el lienzo, la tabla toma su nueva caja y se rehace (True si cambió).
    Si se escribió en una celda directamente, ese texto pasa a la tabla."""
    t = tables(doc)[tid]
    els = elements(doc, tid)
    if not els:
        return False
    changed = False
    for e in els:
        if e.get("type") == "text":
            r, c = e["cell"]
            if r < len(t["rows"]) and c < len(t["rows"][r]) and t["rows"][r][c] != e.get("text", ""):
                t["rows"][r][c] = e.get("text", "")
                changed = True
    boxes = [e for e in els if e.get("type") == "shape"]
    x0 = min(e["x"] for e in boxes)
    y0 = min(e["y"] for e in boxes)
    x1 = max(e["x"] + e["w"] for e in boxes)
    if abs(x0 - t["x"]) > 0.01 or abs(y0 - t["y"]) > 0.01 or abs((x1 - x0) - t["w"]) > 0.01:
        t.update(x=x0, y=y0, w=x1 - x0)
        changed = True
    if changed:
        layout(doc, tid)
    return changed


def prune(doc: dict) -> int:
    """Olvida las tablas cuyos elementos se han borrado todos (deshacer devuelve tablas y elementos a la vez)."""
    alive = {e.get("table") for pg in doc["pages"] for e in pg["elements"] if e.get("table")}
    gone = [k for k in tables(doc) if k not in alive]
    for k in gone:
        del tables(doc)[k]
    return len(gone)


def to_rows(doc: dict, tid: str) -> list[list[str]]:
    return copy.deepcopy(tables(doc)[tid]["rows"])
