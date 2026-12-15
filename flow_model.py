"""FLOW: modelo de documento (sin Qt).

Un documento FLOW es un dict JSON (extensión `.pfflow`):

    {"format": "phootflow-flow", "version": 1, "id", "name", "kind", "created", "modified",
     "unit": "px" | "mm", "dpi", "w", "h",               # tamaño de página por defecto (en px al ppp del documento)
     "layout": {"margins": [arriba, dcha, abajo, izda], "bleed", "columns", "gutter",
                "grid": {"size", "show", "snap"}, "spreads": bool, "first_right": bool, "number_from": int},
     "masters": [{"id", "name", "bg", "elements"}],      # páginas maestras
     "pages": [{"id", "name", "master", "bg", "elements", "notes", "section", "w"?, "h"?}],
     "assets": {id: recurso},                            # recursos que usa (ver flow_assets.asset_record)
     "styles": {"text": {nombre: {...}}, "colors": [...]},
     "brand": id de una marca de flow_assets o ""}

Los elementos son los de Graphics (`graphics_engine`: text, shape, image, vector, path, qr…) para que el mismo
pintor (`G.paint_element`) los dibuje en el lienzo y en la exportación, y para que una página pase a Graphics y
vuelva sin conversiones. FLOW añade claves que Graphics ignora:

- `asset`: id del recurso (en `doc["assets"]`) que muestra un elemento «image». Si el recurso es una foto, `path`
  es su archivo (resolución original, vía la caché de Graphics); si es un vector de VECTOR o un diseño de
  GRAPHICS, el renderizador lo convierte a PNG con transparencia (`flow_render.asset_png`).
- `group`: grupos como en Graphics (mismo id = se mueven juntos).
- En los textos, `{pagina}`, `{paginas}`, `{seccion}` y `{documento}` se sustituyen al pintar (numeración).

Este módulo no toca archivos (salvo `normalize`, que no lee nada): guardar y recuperar está en `flow_store`.
"""
from __future__ import annotations

import copy
import time
import uuid

import graphics_engine as G

FORMAT = "phootflow-flow"
VERSION = 1
EXT = ".pfflow"

# los cinco entornos de composición
MULTIPAGE, CANVAS, PRESENTATION, DIAGRAM, EXPERIENCE = "multipage", "canvas", "presentation", "diagram", "experience"
KINDS = {MULTIPAGE: "Multipágina", CANVAS: "Lienzo libre", PRESENTATION: "Presentación", DIAGRAM: "Diagrama",
         EXPERIENCE: "Experiencia digital"}
KIND_HINT = {MULTIPAGE: "Álbumes, revistas, libros, catálogos, fanzines, dossieres y manuales",
             CANVAS: "Moodboards, collages, storyboards y composiciones libres",
             PRESENTATION: "Presentaciones, portfolios y propuestas visuales",
             DIAGRAM: "Infografías, esquemas, mapas visuales y documentación",
             EXPERIENCE: "Galerías y exposiciones digitales para pantalla"}

# nombre, tipo, ancho, alto, unidad, márgenes (mm o px), columnas, sangrado (mm), dobles páginas
PRESETS = [
    ("Álbum 30×30 cm", MULTIPAGE, 300, 300, "mm", 15, 1, 3, True),
    ("Álbum apaisado 30×20 cm", MULTIPAGE, 300, 200, "mm", 12, 1, 3, True),
    ("Revista A4", MULTIPAGE, 210, 297, "mm", 15, 3, 3, True),
    ("Libro 15×23 cm", MULTIPAGE, 150, 230, "mm", 18, 1, 3, True),
    ("Catálogo A4 horizontal", MULTIPAGE, 297, 210, "mm", 12, 4, 3, False),
    ("Fanzine A5", MULTIPAGE, 148, 210, "mm", 10, 2, 3, True),
    ("Dossier A4", MULTIPAGE, 210, 297, "mm", 20, 2, 0, False),
    ("Manual A4", MULTIPAGE, 210, 297, "mm", 20, 2, 0, True),
    ("Moodboard", CANVAS, 4000, 2800, "px", 0, 1, 0, False),
    ("Storyboard", CANVAS, 3840, 2160, "px", 0, 1, 0, False),
    ("Presentación 16:9", PRESENTATION, 1920, 1080, "px", 96, 12, 0, False),
    ("Presentación 4:3", PRESENTATION, 1600, 1200, "px", 80, 12, 0, False),
    ("Portfolio A4 horizontal", PRESENTATION, 297, 210, "mm", 12, 6, 0, False),
    ("Infografía vertical", DIAGRAM, 1080, 2700, "px", 60, 6, 0, False),
    ("Esquema A3 horizontal", DIAGRAM, 420, 297, "mm", 12, 12, 0, False),
    ("Galería web 16:9", EXPERIENCE, 1920, 1080, "px", 64, 12, 0, False),
    ("Galería móvil 9:16", EXPERIENCE, 1080, 1920, "px", 48, 4, 0, False),
]
PRESET_NAMES = [p[0] for p in PRESETS]
TOKENS = ("{pagina}", "{paginas}", "{seccion}", "{documento}")


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:12]


def _px(v: float, unit: str) -> float:
    return G.mm_to_px(v) if unit == "mm" else float(v)


def preset(name: str):
    for p in PRESETS:
        if p[0] == name:
            return p
    raise KeyError(name)


def new_document(name: str = "Documento sin título", kind: str = MULTIPAGE, preset_name: str | None = None,
                 w: float | None = None, h: float | None = None, unit: str = "px", pages: int = 1) -> dict:
    """Documento vacío de un tipo. Con `preset_name` toma tamaño, márgenes, columnas y sangrado del preajuste."""
    margins, cols, bleed, spreads = 0.0, 1, 0.0, False
    if preset_name:
        _, kind, w, h, unit, margins, cols, bleed, spreads = preset(preset_name)
    if w is None or h is None:
        _, _, w, h, unit, margins, cols, bleed, spreads = next(p for p in PRESETS if p[1] == kind)
    if kind not in KINDS:
        raise ValueError(f"tipo de documento desconocido: {kind}")
    dpi = G.PRINT_DPI if unit == "mm" else G.SCREEN_DPI
    m = _px(margins, unit)
    now = time.time()
    doc = {"format": FORMAT, "version": VERSION, "id": new_id(), "name": name, "kind": kind,
           "created": now, "modified": now, "unit": unit, "dpi": dpi,
           "w": round(_px(w, unit), 2), "h": round(_px(h, unit), 2),
           "layout": {"margins": [m, m, m, m], "bleed": round(G.mm_to_px(bleed), 2) if bleed else 0.0,
                      "columns": int(cols), "gutter": round(_px(5 if unit == "mm" else 24, unit), 2),
                      "grid": {"size": round(_px(10 if unit == "mm" else 40, unit), 2), "show": False,
                               "snap": False},
                      "spreads": bool(spreads), "first_right": True, "number_from": 1},
           "masters": [], "pages": [], "assets": {}, "styles": {"text": {}, "colors": []}, "brand": ""}
    if kind == MULTIPAGE:
        add_master(doc, "A-Maestra")
    for _ in range(max(1, pages)):
        add_page(doc)
    return doc


def normalize(doc: dict) -> dict:
    """Completa un documento leído de disco (claves que faltan de versiones anteriores) y lo valida."""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("No es un documento de FLOW")
    if int(doc.get("version", 1)) > VERSION:
        raise ValueError("Documento de una versión más nueva de PhootFlow")
    base = new_document(doc.get("name", ""), doc.get("kind", MULTIPAGE) if doc.get("kind") in KINDS else MULTIPAGE,
                        w=doc.get("w", 1000), h=doc.get("h", 1000), unit=doc.get("unit", "px"))
    for k, v in base.items():
        if k not in doc:
            doc[k] = v if k not in ("pages", "masters") else []
    for k, v in base["layout"].items():
        doc["layout"].setdefault(k, v)
    for pg in [p for p in doc["pages"] if p.get("_edit_master")]:   # maestra a medio editar al cerrarse
        mm = master(doc, pg["_edit_master"])
        if mm:
            mm["elements"], mm["bg"] = pg.get("elements", []), pg.get("bg", mm["bg"])
        doc["pages"].remove(pg)
    if not doc["pages"]:
        add_page(doc)
    for pg in doc["pages"] + doc["masters"]:
        pg.setdefault("id", new_id())
        pg.setdefault("bg", "#FFFFFF")
        pg.setdefault("elements", [])
    for pg in doc["pages"]:
        pg.setdefault("master", None)
        pg.setdefault("notes", "")
        pg.setdefault("section", "")
        pg.setdefault("name", "")
    return doc


# ------------------------------------------------------------------ páginas y maestras

def page_size(doc: dict, page: dict) -> tuple[float, float]:
    return float(page.get("w") or doc["w"]), float(page.get("h") or doc["h"])


def add_master(doc: dict, name: str = "", bg: str = "#FFFFFF") -> dict:
    m = {"id": new_id("m"), "name": name or f"{chr(65 + len(doc['masters']))}-Maestra", "bg": bg, "elements": []}
    doc["masters"].append(m)
    return m


def master(doc: dict, mid) -> dict | None:
    return next((m for m in doc["masters"] if m["id"] == mid), None) if mid else None


def add_page(doc: dict, index: int | None = None, master_id=None, duplicate_of: int | None = None) -> int:
    """Añade una página (detrás de la última o en `index`) y devuelve su índice. Las páginas nuevas de un
    documento multipágina usan la primera maestra salvo que se diga otra."""
    if duplicate_of is not None:
        pg = copy.deepcopy(doc["pages"][duplicate_of])
        pg["id"] = new_id()
        groups = {}
        for e in pg["elements"]:
            e["id"] = G.new_id()
            if e.get("group"):
                e["group"] = groups.setdefault(e["group"], G.new_id())
    else:
        if master_id is None and doc["masters"]:
            master_id = doc["masters"][0]["id"]
        pg = {"id": new_id(), "name": "", "master": master_id, "bg": "#FFFFFF", "elements": [], "notes": "",
              "section": ""}
    i = len(doc["pages"]) if index is None else max(0, min(index, len(doc["pages"])))
    doc["pages"].insert(i, pg)
    return i


def delete_page(doc: dict, i: int) -> None:
    if len(doc["pages"]) > 1 and 0 <= i < len(doc["pages"]):
        del doc["pages"][i]


def move_page(doc: dict, i: int, j: int) -> int:
    """Lleva la página i a la posición j; devuelve dónde queda."""
    n = len(doc["pages"])
    if not (0 <= i < n):
        return i
    j = max(0, min(j, n - 1))
    pg = doc["pages"].pop(i)
    doc["pages"].insert(j, pg)
    return j


def page_number(doc: dict, i: int) -> int:
    return int(doc["layout"].get("number_from", 1)) + i


def spreads(doc: dict) -> list[list[int]]:
    """Índices de página agrupados como se ven al abrir el libro. Con «first_right» la primera va sola a la
    derecha (portada) y luego van de dos en dos; sin dobles páginas, una a una."""
    n = len(doc["pages"])
    if not doc["layout"].get("spreads"):
        return [[i] for i in range(n)]
    out, i = [], 0
    if doc["layout"].get("first_right", True) and n:
        out.append([0])
        i = 1
    while i < n:
        out.append([i, i + 1] if i + 1 < n else [i])
        i += 2
    return out


def is_left(doc: dict, i: int) -> bool:
    """Página par (izquierda) en un libro: decide los márgenes interior/exterior."""
    if not doc["layout"].get("spreads"):
        return False
    return (i % 2 == 1) if doc["layout"].get("first_right", True) else (i % 2 == 0)


def margins(doc: dict, i: int) -> tuple[float, float, float, float]:
    """(arriba, exterior/derecha, abajo, interior/izquierda) de la página i; en dobles páginas se reflejan."""
    t, r, b, l = (float(v) for v in doc["layout"]["margins"])
    return (t, l, b, r) if is_left(doc, i) else (t, r, b, l)


def column_guides(doc: dict, i: int) -> list[tuple[float, float]]:
    """Columnas de la página i como [(x0, x1)] dentro de los márgenes, con el medianil del documento."""
    w, _ = page_size(doc, doc["pages"][i])
    t, r, b, l = margins(doc, i)
    n = max(1, int(doc["layout"].get("columns", 1)))
    g = float(doc["layout"].get("gutter", 0.0)) if n > 1 else 0.0
    inner = w - l - r
    cw = (inner - g * (n - 1)) / n
    return [(l + k * (cw + g), l + k * (cw + g) + cw) for k in range(n)]


def snap_targets(doc: dict, i: int) -> tuple[list[float], list[float]]:
    """Líneas a las que se pega lo que se mueve: bordes y centro de la página, márgenes y columnas."""
    w, h = page_size(doc, doc["pages"][i])
    t, r, b, l = margins(doc, i)
    xs = [0.0, w / 2, w, l, w - r]
    for x0, x1 in column_guides(doc, i):
        xs += [x0, x1]
    ys = [0.0, h / 2, h, t, h - b]
    gr = doc["layout"]["grid"]
    if gr.get("snap") and gr.get("size", 0) > 1:
        s = float(gr["size"])
        xs += [k * s for k in range(int(w / s) + 1)]
        ys += [k * s for k in range(int(h / s) + 1)]
    return sorted(set(round(x, 3) for x in xs)), sorted(set(round(y, 3) for y in ys))


# ------------------------------------------------------------------ elementos

def page_view(doc: dict, i: int) -> dict:
    """La página i como diseño de Graphics (w, h, bg, elements, dpi, unit): sirve a sus funciones (alinear,
    crear textos y formas a escala) sin copiar los elementos."""
    pg = doc["pages"][i]
    w, h = page_size(doc, pg)
    return {"w": w, "h": h, "bg": pg["bg"], "elements": pg["elements"], "dpi": doc["dpi"], "unit": doc["unit"],
            "name": doc.get("name", "")}


def find(doc: dict, eid: str):
    """(página o maestra, elemento) del id, o (None, None)."""
    for pg in doc["pages"] + doc["masters"]:
        for e in pg["elements"]:
            if e.get("id") == eid:
                return pg, e
    return None, None


def add_element(doc: dict, i: int, el: dict) -> dict:
    el.setdefault("id", G.new_id())
    doc["pages"][i]["elements"].append(el)
    return el


def add_text(doc: dict, i: int, text: str, role: str = "body", **kw) -> dict:
    return add_element(doc, i, G.text_el(page_view(doc, i), text, role, **kw))


def add_shape(doc: dict, i: int, kind: str = "rect", **kw) -> dict:
    return add_element(doc, i, G.shape_el(page_view(doc, i), kind, **kw))


def add_frame(doc: dict, i: int, x: float, y: float, w: float, h: float, **kw) -> dict:
    """Marco de imagen vacío (hueco de maquetación): se rellena arrastrando un recurso."""
    props = dict(path="", zoom=1.0, fx=0.5, fy=0.5, radius=0.0, bw=False)
    props.update(kw)
    return add_element(doc, i, G.base_el("image", x, y, w, h, **props))


def remove_elements(doc: dict, ids) -> int:
    ids = set(ids)
    n = 0
    for pg in doc["pages"] + doc["masters"]:
        before = len(pg["elements"])
        pg["elements"] = [e for e in pg["elements"] if e.get("id") not in ids]
        n += before - len(pg["elements"])
    return n


def reorder(page: dict, ids, how: str) -> None:
    """Orden de apilado: front, back, up (uno arriba) o down."""
    ids = set(ids)
    els = page["elements"]
    sel = [e for e in els if e.get("id") in ids]
    rest = [e for e in els if e.get("id") not in ids]
    if how == "front":
        page["elements"] = rest + sel
    elif how == "back":
        page["elements"] = sel + rest
    elif how in ("up", "down"):
        order = list(els)
        idx = [k for k, e in enumerate(order) if e.get("id") in ids]
        if how == "up":
            for k in reversed(idx):
                if k + 1 < len(order) and order[k + 1].get("id") not in ids:
                    order[k], order[k + 1] = order[k + 1], order[k]
        else:
            for k in idx:
                if k > 0 and order[k - 1].get("id") not in ids:
                    order[k], order[k - 1] = order[k - 1], order[k]
        page["elements"] = order


def group(page: dict, ids) -> str:
    gid = G.new_id()
    for e in page["elements"]:
        if e.get("id") in set(ids):
            e["group"] = gid
    return gid


def ungroup(page: dict, ids) -> None:
    gids = {e.get("group") for e in page["elements"] if e.get("id") in set(ids)} - {None, ""}
    for e in page["elements"]:
        if e.get("group") in gids:
            e.pop("group", None)


def with_group(page: dict, ids) -> list[str]:
    """Los ids más todos los de sus grupos (seleccionar uno selecciona el grupo)."""
    ids = set(ids)
    gids = {e.get("group") for e in page["elements"] if e.get("id") in ids} - {None, ""}
    return [e["id"] for e in page["elements"] if e.get("id") in ids or e.get("group") in gids]


def align(doc: dict, i: int, ids, how: str, to_margins: bool = False) -> None:
    """Alinea como Graphics; un solo elemento se alinea a la página o, con `to_margins`, a la caja de márgenes."""
    pg = doc["pages"][i]
    els = [e for e in pg["elements"] if e.get("id") in set(ids)]
    if len(els) == 1 and to_margins:
        w, h = page_size(doc, pg)
        t, r, b, l = margins(doc, i)
        box = {"w": w - l - r, "h": h - t - b}
        for e in els:
            e["x"] -= l
            e["y"] -= t
        G.align(box, els, how)
        for e in els:
            e["x"] += l
            e["y"] += t
    else:
        G.align(page_view(doc, i), els, how)


def distribute(doc: dict, i: int, ids, axis: str) -> None:
    G.distribute([e for e in doc["pages"][i]["elements"] if e.get("id") in set(ids)], axis)


def place_in_columns(doc: dict, i: int, el: dict, col: int, span: int = 1) -> None:
    """Encaja un elemento en las columnas [col, col+span) de la página (ancho y x), conservando la proporción
    de las imágenes."""
    cols = column_guides(doc, i)
    col = max(0, min(col, len(cols) - 1))
    end = max(col, min(col + span - 1, len(cols) - 1))
    x0, x1 = cols[col][0], cols[end][1]
    ratio = el["h"] / max(el["w"], 1e-6)
    el["x"], el["w"] = x0, x1 - x0
    if el.get("type") == "image":
        el["h"] = el["w"] * ratio


def text_value(doc: dict, i: int, text: str) -> str:
    """Sustituye los marcadores de numeración en el texto de la página i."""
    if "{" not in text:
        return text
    pg = doc["pages"][i]
    return (text.replace("{pagina}", str(page_number(doc, i)))
            .replace("{paginas}", str(len(doc["pages"])))
            .replace("{seccion}", pg.get("section", "") or "")
            .replace("{documento}", doc.get("name", "")))


def content_bounds(page: dict) -> tuple[float, float, float, float] | None:
    """Caja de todo lo que hay en una página (para el lienzo libre)."""
    bs = [G.bbox(e) for e in page["elements"] if not e.get("hidden")]
    if not bs:
        return None
    return min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)


def grow_canvas(doc: dict, i: int, pad: float = 200.0) -> bool:
    """Lienzo libre: amplía la página para que quepa lo que se ha salido por la derecha o por abajo (lo que se
    sale por arriba o la izquierda se trae dentro moviendo todo). Devuelve si cambió algo."""
    if doc["kind"] not in (CANVAS, DIAGRAM):
        return False
    pg = doc["pages"][i]
    bb = content_bounds(pg)
    if not bb:
        return False
    w, h = page_size(doc, pg)
    changed = False
    dx, dy = max(0.0, pad - bb[0]) if bb[0] < 0 else 0.0, max(0.0, pad - bb[1]) if bb[1] < 0 else 0.0
    if dx or dy:
        for e in pg["elements"]:
            e["x"] += dx
            e["y"] += dy
        w, h = w + dx, h + dy
        bb = (bb[0] + dx, bb[1] + dy, bb[2] + dx, bb[3] + dy)
        changed = True
    if bb[2] > w:
        w, changed = bb[2] + pad, True
    if bb[3] > h:
        h, changed = bb[3] + pad, True
    if changed:
        pg["w"], pg["h"] = round(w, 2), round(h, 2)
    return changed


def asset_elements(doc: dict, asset_id: str | None = None) -> list[dict]:
    """Elementos que muestran recursos (todos, o los de uno)."""
    return [e for pg in doc["pages"] + doc["masters"] for e in pg["elements"]
            if e.get("asset") and (asset_id is None or e["asset"] == asset_id)]


def stats(doc: dict) -> dict:
    els = [e for pg in doc["pages"] for e in pg["elements"]]
    return {"pages": len(doc["pages"]), "elements": len(els), "assets": len(doc["assets"]),
            "texts": sum(e["type"] == "text" for e in els), "images": sum(e["type"] == "image" for e in els)}


def to_graphics(doc: dict, pages: list[int] | None = None) -> dict:
    """Las páginas como un diseño de Graphics (mismo tamaño, maestras aplanadas debajo, numeración resuelta):
    para abrirlo en Graphics o exportarlo con su motor."""
    idx = list(range(len(doc["pages"]))) if pages is None else pages
    d = G.new_design(doc["w"], doc["h"], name=doc.get("name", ""))
    d["dpi"], d["unit"] = doc["dpi"], doc["unit"]
    d["pages"] = [{"bg": doc["pages"][i]["bg"], "elements": flat_elements(doc, i)} for i in idx]
    d["page"] = 0
    return G.ensure_pages(d)


def flat_elements(doc: dict, i: int) -> list[dict]:
    """Elementos que se ven en la página i: los de su maestra (debajo) y los suyos, con los textos numerados."""
    pg = doc["pages"][i]
    m = master(doc, pg.get("master"))
    out = []
    for e in (m["elements"] if m else []) + pg["elements"]:
        if e.get("type") == "text" and "{" in e.get("text", ""):
            e = dict(e, text=text_value(doc, i, e["text"]))
            e.pop("runs", None)   # los tramos ya no suman el texto nuevo
        out.append(e)
    return out
