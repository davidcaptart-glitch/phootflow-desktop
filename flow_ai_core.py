"""Las herramientas de FLOW para la IA, sin ventanas (como `graphics_ai_core` para Graphics).

Cada herramienta es `fn(doc, ctx, **params) -> dict` sobre el documento `.pfflow` (un dict de `flow_model`) y no
sabe nada de la ventana: la ventana (`flow_ai.run`) la llama sobre `FlowView.doc` y deja un paso de Ctrl+Z; la IA
en segundo plano, sobre el documento del encargo. `apply` hace que una herramienta que falla deje el documento
exactamente como estaba. Ninguna exporta, guarda, borra ni comparte.

Los elementos son los de Graphics: lo que hay en una página (textos, formas, fotos, QR, logos de la marca) se
cambia con las mismas funciones de `graphics_ai_core`, sobre una vista de la página (`page_view`) que comparte la
lista de elementos. Lo propio de Flow (páginas, maestras, artículos, estilos, índice, tablas, STORY, imprenta y
cartelería) usa los módulos de Flow; aquí no se repite nada de ellos.

Longitudes en la unidad del documento (mm en imprenta, px en pantalla), como en Graphics.
"""
from __future__ import annotations

import copy
import inspect
from dataclasses import dataclass

import flow_model as FM
import graphics_ai_core as GC
import graphics_engine as G
from graphics_ai_core import ToolError, out_len, in_len

SEV = {"error": "error", "warning": "warn", "info": "info"}


@dataclass
class Ctx(GC.Ctx):
    """El de Graphics y la página activa (`page`, la de la ventana; en segundo plano, la última tocada)."""
    page: int = 0


# ------------------------------------------------------------------ páginas como diseños de Graphics
def _need(doc) -> dict:
    if not doc or not doc.get("pages"):
        raise ToolError("No hay ningún documento de Flow abierto: crea uno con flow.doc.new.")
    return doc


def _page(doc: dict, ctx: Ctx, page) -> int:
    n = len(doc["pages"])
    i = ctx.page if page is None or int(page) < 0 else int(page)
    if not 0 <= i < n:
        raise ToolError(f"No hay página {i}: el documento tiene {n} (de 0 a {n - 1}).")
    return i


def page_view(doc: dict, i: int, elements: list | None = None) -> dict:
    """La página i como diseño de Graphics de una página. Comparte la lista de elementos de la página (lo que las
    funciones de `graphics_ai_core` cambien queda en el documento); con `elements`, una lista aparte (para mirar)."""
    pg = doc["pages"][i]
    w, h = FM.page_size(doc, pg)
    els = pg["elements"] if elements is None else elements
    bg = pg.get("bg") or "#FFFFFF"
    return {"id": doc.get("id", ""), "name": doc.get("name", ""), "w": w, "h": h, "unit": doc.get("unit", "px"),
            "dpi": doc.get("dpi", G.SCREEN_DPI), "bg": bg, "elements": els, "page": 0,
            "pages": [{"elements": els, "bg": bg}], "brand": doc.get("brand", "")}


def _back(doc: dict, i: int, v: dict) -> None:
    """Lo que la herramienta de Graphics haya cambiado en la vista, a la página (fondo y lista)."""
    G.sync_page(v)
    pg = doc["pages"][i]
    if v["elements"] is not pg["elements"]:
        pg["elements"][:] = v["elements"]
    pg["bg"] = v["bg"]


def locate(doc: dict, eid: str) -> int:
    """Página del elemento; un elemento de una maestra no se cambia desde una página."""
    pg, el = FM.find(doc, eid)
    if el is None:
        raise ToolError(f"No hay ningún elemento «{eid}» en el documento (flow.doc.read con page para ver los ids).")
    if pg in doc["masters"]:
        raise ToolError(f"«{G.layer_name(el)[:30]}» es de la maestra «{pg.get('name', '')}»: sale en todas sus "
                        "páginas y no se cambia desde una.")
    return doc["pages"].index(pg)


def _delegate(gtool: str):
    """La herramienta de Graphics `gtool` sobre una página de Flow: la del elemento (id/ids) o `page`."""
    fn = GC.TOOLS[gtool]
    params = inspect.signature(fn).parameters

    def run(doc, ctx: Ctx, **p):
        doc = _need(doc)
        ids = p.get("id") or (str(p.get("ids") or "").split(",")[0].strip() if "ids" in params else "")
        if ids:
            i = locate(doc, ids)
            for other in [x.strip() for x in str(p.get("ids") or "").split(",") if x.strip()]:
                if locate(doc, other) != i:
                    raise ToolError("Esos elementos están en páginas distintas: van de una página en una página.")
        else:
            i = _page(doc, ctx, p.get("page"))
        if "page" in params:
            p["page"] = 0
        else:
            p.pop("page", None)
        v = page_view(doc, i)
        out = dict(fn(v, ctx, **p))
        _back(doc, i, v)
        out["page"] = i
        ctx.page = i
        if "id" in out:
            out["element"] = el_info(doc, i, FM.find(doc, out["id"])[1])
        return out
    run.__name__ = gtool.rsplit(".", 1)[-1]
    run.__doc__ = fn.__doc__
    return run


# ------------------------------------------------------------------ leer
def el_info(doc: dict, i: int, el: dict) -> dict:
    out = GC.el_info(page_view(doc, i), el, i)
    if el.get("story"):
        out["story"] = el["story"]
    if el.get("pstyle"):
        out["style"] = el["pstyle"]
    if el.get("type") == "image":
        out["asset"] = el.get("asset", "")
    if el.get("table"):
        out["table"] = el["table"]
    if el.get("toc"):
        out["toc"] = True
    return out


def _styles(doc: dict) -> dict:
    st = (doc.get("styles") or {})
    para = [{"id": s["id"], "name": s.get("name", ""), "based_on": s.get("based_on", ""),
             **{k: (out_len(doc, s[k]) if k == "size" else s[k]) for k in ("font", "size", "bold", "italic", "color",
                                                                           "align") if k in s}}
            for s in st.get("para", [])]
    char = [{"id": s["id"], "name": s.get("name", "")} for s in st.get("char", [])]
    return {"para": para, "char": char}


def doc_info(doc: dict, page: int = -1) -> dict:
    import production as PR
    pages = []
    for i, pg in enumerate(doc["pages"]):
        els = pg["elements"]
        frames = [e for e in els if e.get("type") == "image"]
        m = FM.master(doc, pg.get("master"))
        info = {"index": i, "number": FM.page_number(doc, i), "name": pg.get("name", ""),
                "section": pg.get("section", ""), "master": m["name"] if m else "",
                "background": pg.get("bg", "#FFFFFF"), "count": len(els),
                "texts": sum(1 for e in els if e.get("type") == "text"),
                "photos": sum(1 for e in frames if e.get("path")),
                "empty_frames": sum(1 for e in frames if not e.get("path"))}
        if page < 0 or page == i:
            info["elements"] = [el_info(doc, i, e) for e in els]
        pages.append(info)
    lay = doc.get("layout", {})
    stories = []
    for sid, s in (doc.get("stories") or {}).items():
        stories.append({"id": sid, "frames": len(s.get("frames", [])), "style": s.get("pstyle", ""),
                        "overflow": bool(s.get("overflow")), "chars": len(s.get("text", "")),
                        "start": s.get("text", "")[:60]})
    tables = []
    for tid, t in (doc.get("tables") or {}).items():
        rows = t.get("rows") or []
        tables.append({"id": tid, "rows": len(rows), "cols": max((len(r) for r in rows), default=0)})
    out = {"id": doc.get("id", ""), "name": doc.get("name", ""), "kind": doc.get("kind", ""),
           "kind_name": FM.KINDS.get(doc.get("kind", ""), ""), "unit": doc.get("unit", "px"),
           "width": out_len(doc, doc["w"]), "height": out_len(doc, doc["h"]),
           "layout": {"margins": [out_len(doc, v) for v in lay.get("margins", [0] * 4)],
                      "columns": lay.get("columns", 1), "gutter": out_len(doc, lay.get("gutter", 0)),
                      "bleed": out_len(doc, lay.get("bleed", 0)), "spreads": bool(lay.get("spreads"))},
           "masters": [{"id": m["id"], "name": m.get("name", ""), "count": len(m.get("elements", []))}
                       for m in doc.get("masters", [])],
           "pages": pages, "stories": stories, "styles": _styles(doc), "tables": tables,
           "brand": doc.get("brand") or ""}
    if any(e.get("toc") for pg in doc["pages"] for e in pg["elements"]):
        import flow_toc as FTOC
        out["toc"] = {"outdated": bool(FTOC.outdated(doc))}
    sp = doc.get("production")
    if sp:
        out["production"] = {"product": sp.get("product", ""), "category": sp.get("category", ""),
                             "scale": sp.get("scale", 1.0), "view_m": sp.get("view_m"),
                             "trim_mm": [round(v, 1) for v in PR.trim_mm(doc, 0)]}
        if sp.get("campaign") or sp.get("campaign_sizes"):
            out["production"]["campaign"] = True
    return out


def read(doc, ctx: Ctx, page: int = -1) -> dict:
    doc = _need(doc)
    if page >= 0:
        _page(doc, ctx, page)
    return {"document": doc_info(doc, page)}


def templates(doc, ctx: Ctx) -> dict:
    import flow_templates as FTP
    return {"templates": [{"id": t[0], "name": t[1], "group": t[2], "hint": t[3]} for t in FTP.TEMPLATES],
            "presets": [{"name": p[0], "kind": p[1], "size": f"{p[2]:g}×{p[3]:g} {p[4]}"} for p in FM.PRESETS],
            "kinds": dict(FM.KINDS)}


# ------------------------------------------------------------------ comprobar
def _profile(doc: dict, ctx: Ctx) -> dict:
    import production as PR
    pid = (doc.get("production") or {}).get("profile") or PR.GENERIC_ID
    return PR.Profiles(ctx.cfg_dir).get(pid) if ctx.cfg_dir else PR.generic_profile()


def _flat_view(doc: dict, i: int) -> dict:
    """La página como se imprime (con su maestra y los conectores), en una lista aparte."""
    v = page_view(doc, i, [copy.deepcopy(e) for e in FM.flat_elements(doc, i)])
    m = FM.master(doc, doc["pages"][i].get("master"))
    if m and (doc["pages"][i].get("bg") or "#FFFFFF").upper() == "#FFFFFF":
        v["bg"] = v["pages"][0]["bg"] = m.get("bg") or v["bg"]
    return v


def _safe_box(doc: dict, el: dict, safe: float, i: int) -> dict | None:
    """Caja del elemento dentro de la zona de seguridad (moviéndolo; si no cabe, también más pequeño)."""
    w, h = FM.page_size(doc, doc["pages"][i])
    safe += in_len(doc, 0.2)                                 # un poco dentro: la caja se da redondeada a 0,1
    ew, eh = min(el["w"], w - 2 * safe), min(el["h"], h - 2 * safe)
    if ew <= 0 or eh <= 0:
        return None
    x = min(max(el["x"], safe), w - safe - ew)
    y = min(max(el["y"], safe), h - safe - eh)
    out = {"id": el["id"], "x": out_len(doc, x), "y": out_len(doc, y)}
    if ew < el["w"] or eh < el["h"]:
        out.update(w=out_len(doc, ew), h=out_len(doc, eh))
    return out


def _fix(doc: dict, x: dict, ctx: Ctx, profile: dict) -> dict | None:
    """El arreglo de un aviso del preflight, si se hace con una herramienta tal cual."""
    import production as PR
    code, eid, i = x.get("code"), x.get("element"), x.get("page")
    el = FM.find(doc, eid)[1] if eid else None
    if code == "overset":
        pg = next((s for s in (doc.get("stories") or {}).values() if eid in s.get("frames", [])), None)
        return {"tool": "flow.text.continue", "params": {"story": pg["id"]}} if pg else None
    if el is None or i is None or el in [e for m in doc["masters"] for e in m["elements"]]:
        return None
    if code == "no_bleed":
        return {"tool": "flow.el.to_bleed", "params": {"id": eid}}
    if code == "safe_area":
        sp = PR.spec(copy.deepcopy(doc))
        safe = PR.mm_to_px(doc, float(profile.get("safe_mm", 0.0)) / float(sp.get("scale", 1)))
        box = _safe_box(doc, el, safe, i)
        return {"tool": "flow.el.set_box", "params": box} if box else None
    if code == "view_text":
        vm = float((doc.get("production") or {}).get("view_m") or 0)
        if vm and el.get("type") == "text":
            sc = float((doc.get("production") or {}).get("scale", 1.0))
            need = PR.mm_to_px(doc, PR.distance_letter_mm(vm) / PR.CAP_HEIGHT / sc)
            return {"tool": "flow.el.set_font", "params": {"id": eid, "size": out_len(doc, need * 1.02)}}
    return None


class _Screen(Exception):
    pass


def _meets(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1


def issues(doc: dict, ctx: Ctx, page: int = -1) -> list[dict]:
    """El preflight de imprenta de Flow (con el perfil del documento y los avisos de gran formato), lo de Flow que
    él no sabe (vídeos), la marca y, en cada página, lo medido de Graphics: contraste y fondo partido detrás de cada
    texto y textos que se montan. No cambia nada."""
    import production as PR
    work = copy.deepcopy(doc)                                # el preflight completa claves: nunca en el de verdad
    profile = _profile(work, ctx)
    out = []
    brand = None
    try:
        brand = ctx.full_brand()
    except Exception:  # noqa: BLE001
        brand = None
    measured = set()
    for i in range(len(work["pages"])):
        if page >= 0 and i != page:
            continue
        v = _flat_view(work, i)
        try:
            found, seen = GC.backdrop_issues(v, ctx.cache, brand)
        except Exception as ex:  # noqa: BLE001 — una página rara no impide el resto
            found, seen = [GC._issue("contrast", "info", f"No se pudo medir el contraste: {type(ex).__name__}", i)], set()
        measured |= seen
        empty = [G.bbox(e) for e in v["elements"] if e.get("type") == "image" and not e.get("path")]
        waiting = set()
        for e in v["elements"]:
            if e.get("type") == "text" and any(_meets(G.bbox(e), b) for b in empty):
                waiting.add(e["id"])                         # sobre un marco vacío: se medirá con su foto
        if waiting:
            found = [x for x in found if x.get("element") not in waiting]
            out.append(GC._issue("empty_frame", "info", f"Página {i + 1}: {len(waiting)} texto(s) sobre marcos de "
                                 "foto vacíos; su contraste se mide cuando el marco tenga foto.", i))
        for x in found:
            x["page"] = i
            if x.get("fix"):
                x["fix"]["tool"] = x["fix"]["tool"].replace("graphics.", "flow.", 1)
                if x["element"] and not any(e.get("id") == x["element"] for e in doc["pages"][i]["elements"]):
                    x.pop("fix")                             # de la maestra: no se arregla desde la página
            out.append(x)
        texts = [(e, G.bbox(e)) for e in v["elements"] if e.get("type") == "text" and not e.get("hidden")
                 and e.get("text", "").strip()]
        out.extend(GC.overlaps(texts, i))
    printed = doc.get("unit") == "mm" or bool(doc.get("production"))
    try:
        if not printed:
            raise _Screen                                    # en pantalla no hay sangrado, ICC ni ppp de imprenta
        fonts = None
        try:
            import flow_extras as FX
            fonts = FX.fonts_available(work)
        except Exception:  # noqa: BLE001
            fonts = None
        found = PR.preflight(work, profile, ctx.cache, "pdf", fonts=fonts)
        try:
            import flow_extras as FX
            found += FX.extra_issues(work, "pdf")
        except Exception:  # noqa: BLE001
            pass
        for x in found:
            if x.get("code") == "profile":
                continue                                     # perfil genérico: la ventana lo dice al exportar
            sev = SEV.get(x.get("level"), "info")
            if x.get("code") == "icc" and profile.get("id") == PR.GENERIC_ID:
                sev = "info"                                 # sin el perfil de la imprenta no se sabe cuál pedir
            out.append(GC._issue(x["code"], sev, x["message"], x.get("page"),
                                 x.get("element"), _fix(doc, x, ctx, profile)))
    except _Screen:
        pass
    except Exception as ex:  # noqa: BLE001
        out.append(GC._issue("preflight", "info", f"No se pudo hacer la comprobación de imprenta: {type(ex).__name__}"))
    if brand or doc.get("brand"):
        try:
            from brand_core import check as BC
            for x in BC.check(work, brand or {"id": "", "name": "", "rules": []}):
                code = x.get("code") or x.get("rule", "")
                if code == "text_contrast" and x.get("element") in measured:
                    continue
                if code == "stale_brand" and not brand:
                    continue
                out.append(GC._issue(code, SEV.get(x.get("level"), "info"), x["message"], x.get("page"),
                                     x.get("element")))
        except Exception as ex:  # noqa: BLE001
            out.append(GC._issue("brand", "info", f"No se pudo comprobar la marca: {type(ex).__name__}"))
    out = [x for x in out if page < 0 or x["page"] in (None, -1, page)]
    order = {"error": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda x: (order[x["severity"]], x["page"] if isinstance(x["page"], int) else -1))


def check(doc, ctx: Ctx, page: int = -1) -> dict:
    doc = _need(doc)
    if page >= 0:
        _page(doc, ctx, page)
    found = issues(doc, ctx, page)
    counts = {k: sum(1 for x in found if x["severity"] == k) for k in ("error", "warn", "info")}
    return {"issues": found, "counts": counts, "unit": doc.get("unit", "px"),
            "profile": _profile(doc, ctx).get("name", "")}


# ------------------------------------------------------------------ arreglos de imprenta
def to_bleed(doc, ctx: Ctx, id: str) -> dict:
    """La foto o la forma que llega al corte se alarga hasta el sangrado por los bordes que toca."""
    doc = _need(doc)
    i = locate(doc, id)
    el = FM.find(doc, id)[1]
    if el.get("type") not in ("image", "shape"):
        raise ToolError("Solo las fotos y las formas se llevan al sangrado.")
    b = float(doc.get("layout", {}).get("bleed", 0.0))
    if b <= 0:
        raise ToolError("El documento no tiene sangrado.")
    w, h = FM.page_size(doc, doc["pages"][i])
    x0, y0, x1, y1 = el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]
    tol = max(0.5, 0.01 * min(w, h))
    moved = False
    if abs(x0) < tol:
        x0, moved = -b, True
    if abs(y0) < tol:
        y0, moved = -b, True
    if abs(x1 - w) < tol:
        x1, moved = w + b, True
    if abs(y1 - h) < tol:
        y1, moved = h + b, True
    if not moved:
        raise ToolError(f"«{G.layer_name(el)[:30]}» no llega a ningún borde de corte.")
    el.update(x=x0, y=y0, w=x1 - x0, h=y1 - y0)
    ctx.page = i
    return {"page": i, "select": [id], "id": id, "element": el_info(doc, i, el)}


def continue_story(doc, ctx: Ctx, story: str) -> dict:
    """El artículo desbordado sigue en páginas nuevas detrás de su último marco, un marco por columna."""
    import flow_text as FT
    doc = _need(doc)
    if story not in (doc.get("stories") or {}):
        raise ToolError(f"No hay ningún artículo «{story}». Hay: "
                        + (GC._list(doc.get("stories") or {}) or "ninguno") + ".")
    n = FT.autoflow(doc, story)
    s = doc["stories"][story]
    pages = sorted({locate(doc, f) for f in s["frames"]})
    ctx.page = pages[-1]
    return {"page": pages[-1], "select": [], "added_pages": n, "pages": pages, "overflow": bool(s.get("overflow")),
            "pages_changed": True}


# ------------------------------------------------------------------ registro
READ = {"flow.doc.read": read, "flow.doc.check": check, "flow.templates.list": templates}
ELEMENT_TOOLS = ("el.set_box", "el.set_color", "el.set_font", "el.style_text", "el.clear_text_styles",
                 "el.set_text", "el.set_align", "el.set_opacity", "el.set_rotation", "el.set_order", "el.set_crop",
                 "el.align", "el.distribute", "el.group", "el.ungroup")
CHANGE = {"flow.el.to_bleed": to_bleed, "flow.text.continue": continue_story,
          **{"flow." + t: _delegate("graphics." + t) for t in ELEMENT_TOOLS}}
TOOLS = {**READ, **CHANGE}
PAGES_CHANGE = ("flow.text.continue",)      # cambian cuántas páginas hay: la ventana rehace sus miniaturas


def apply(tool: str, doc, ctx: Ctx, **params) -> dict:
    """La herramienta `tool` sobre `doc`. Si falla (ToolError u otra cosa), `doc` queda exactamente como estaba."""
    fn = TOOLS.get(tool)
    if fn is None:
        raise ToolError(f"No hay ninguna herramienta «{tool}».")
    if tool in READ or doc is None:
        return fn(doc, ctx, **params)
    keep = copy.deepcopy(doc)
    try:
        return fn(doc, ctx, **params)
    except BaseException:
        doc.clear()
        doc.update(keep)
        raise
