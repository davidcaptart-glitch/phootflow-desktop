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
import re
import inspect
from dataclasses import dataclass

import flow_model as FM
import graphics_ai_core as GC
import graphics_engine as G
from graphics_ai_core import ToolError, out_len, in_len

SEV = {"error": "error", "warning": "warn", "info": "info"}


@dataclass
class Ctx(GC.Ctx):
    """El de Graphics, la página activa (`page`, la de la ventana; en segundo plano, la última tocada) y dónde se
    guarda el documento (`path`: las medidas de una campaña apuntan a su origen)."""
    page: int = 0
    path: str = ""


# ------------------------------------------------------------------ páginas como diseños de Graphics
def _need(doc) -> dict:
    if not doc or not doc.get("pages"):
        raise ToolError("No hay ningún documento de Flow abierto: crea uno con flow.doc.new.")
    return doc


def _page(doc: dict, ctx: Ctx, page) -> int:
    n = len(doc["pages"])
    i = min(max(int(ctx.page or 0), 0), n - 1) if page is None or int(page) < 0 else int(page)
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
    if doc.get("toc"):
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


def new_info(doc: dict) -> dict:
    """Lo que vuelve al crear el documento: lo que hace falta para empezar a escribir (medida, unidad, márgenes,
    sangrado, cuántas páginas, los estilos por nombre y lo que trae la plantilla), sin la ficha de cada página ni cada
    estilo entero. El documento entero (`doc_info`) ocupaba en un álbum de 24 páginas miles de tokens y dejaba los
    encargos de Flow sin caber enteros al aprender; el resto se lee con flow.doc.read."""
    full = doc_info(doc, 0)
    used = [p for p in full["pages"] if p["count"]]
    out = {k: full[k] for k in ("id", "name", "kind", "unit", "width", "height", "layout") if k in full}
    out["pages"] = len(full["pages"])
    if used:
        out["with_content"] = used[:3]
    out["styles"] = {"para": [s["id"] for s in full["styles"]["para"]],
                     "char": [s["id"] for s in full["styles"]["char"]]}
    for k in ("production", "brand", "toc"):
        if full.get(k):
            out[k] = full[k]
    out["more"] = "Cada página y cada estilo, con flow.doc.read."
    return out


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
    if (doc.get("production") or {}).get("campaign"):
        try:
            import flow_campaign as FC
            st = FC.state(work)
            if st.get("kind") in ("outdated", "missing"):
                out.append(GC._issue("campaign_" + st["kind"], "warn" if st["kind"] == "outdated" else "info",
                                     FC.message(st)))
        except Exception:  # noqa: BLE001
            pass
    if doc.get("brand"):                                     # solo lo que usa una marca sigue sus reglas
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
    for x in out:
        x["text"] = flow_words(x.get("text", ""))
    order = {"error": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda x: (order[x["severity"]], x["page"] if isinstance(x["page"], int) else -1))


_TOOL_IN_TEXT = re.compile(r"\s*\((graphics(\.[a-z_]+){2,})\)")


def flow_words(text: str) -> str:
    """Los avisos medidos por Graphics nombran sus herramientas («(graphics.el.set_box)»): en Flow, la de Flow que hace
    lo mismo, o nada si Flow no la tiene. Con el nombre de Graphics, un modelo pequeño la pedía una y otra vez y se
    quedaba en bucle (el álbum de boda del examen del PC, 39 llamadas rechazadas)."""
    def swap(m):
        aid = "flow." + m.group(1).split(".", 1)[1]
        try:
            from actions import registry as R
            ok = R.get(aid) is not None
        except Exception:  # noqa: BLE001
            ok = False
        return f" ({aid})" if ok else ""
    return _TOOL_IN_TEXT.sub(swap, text or "")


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


# ------------------------------------------------------------------ crear: documento y páginas
PRINT_BLEED_MM = 3          # el sangrado de un documento para imprimir que nace sin él


def new_document(ctx: Ctx, template: str = "", preset: str = "", kind: str = "", product: str = "",
                 width=None, height=None, pages: int = 1, name: str = "", view_m=None, brand: bool = True) -> dict:
    """Documento nuevo: desde una plantilla (flow.templates.list), un tamaño predefinido, un tipo o un producto de
    imprenta o cartelería (flow.signage.products, con medida propia si es orientativa). Con `brand`, la marca activa
    en sus colores y fuentes. No se guarda ni se abre: eso lo decide quien llama."""
    import flow_templates as FTP
    import flow_text as FT
    import production as PR
    pages = max(1, min(int(pages or 1), 400))
    chosen = [x for x in (template, preset, kind, product) if x]
    if len(chosen) > 1:
        raise ToolError("Elige una sola cosa: template, preset, kind o product.")
    if template:
        ids = [t[0] for t in FTP.TEMPLATES]
        if template not in ids:
            raise ToolError(f"No hay plantilla «{template}». Hay: {GC._list(ids)}.")
        doc = FTP.create(template, name)
    elif product:
        try:
            cat = PR.product(product)[0]
        except KeyError:
            raise ToolError(f"No hay producto «{product}» (flow.signage.products).") from None
        doc = PR.new_print_document(product, name=name, pages=pages,
                                    scale=10.0 if cat == "Gran formato" or max(width or 0, height or 0) > PR.LARGE_MM
                                    else 1.0, w_mm=width, h_mm=height)
        if (width or height) and product not in PR.ORIENTATIVE:
            raise ToolError(f"«{product}» es una medida de norma: no se cambia (las orientativas sí).")
    elif preset:
        if preset not in FM.PRESET_NAMES:
            raise ToolError(f"No hay tamaño «{preset}». Hay: {GC._list(FM.PRESET_NAMES, 20)}.")
        doc = FM.new_document(name or preset, preset_name=preset, pages=pages)
    else:
        k = kind or FM.MULTIPAGE
        if k not in FM.KINDS:
            raise ToolError(f"No hay tipo «{k}». Hay: {GC._list(FM.KINDS)}.")
        if (width is None) != (height is None):
            raise ToolError("Para una medida propia, da width y height (en mm).")
        doc = FM.new_document(name or "Documento sin título", k, w=width, h=height,
                              unit="mm" if width else "px", pages=pages)
    if view_m is not None:
        PR.spec(doc)["view_m"] = float(view_m)
    if doc.get("unit") == "mm" and not (doc.get("layout") or {}).get("bleed") and not product:
        # Dossier, Manual, Portfolio y Esquema A3 nacen sin sangrado y su propia comprobación lo da por error, sin
        # herramienta para arreglarlo: la IA se quedaba atascada. Lo que se imprime lleva los 3 mm de siempre.
        doc.setdefault("layout", {})["bleed"] = round(G.mm_to_px(PRINT_BLEED_MM), 2)
    FT.ensure_styles(doc)
    FM.normalize(doc)
    if brand:
        b = ctx.full_brand()
        if b:
            FM.apply_brand(doc, b, None, recolor=bool(b.get("colors")))
    return doc


def add_page(doc, ctx: Ctx, after: int = -1, count: int = 1, master: str = "", duplicate: bool = False,
             before: bool = False) -> dict:
    """Páginas nuevas detrás de `after` (por defecto la activa; con `before`, delante: una portada), con su maestra
    (o la de esa página)."""
    doc = _need(doc)
    i = _page(doc, ctx, after)
    count = max(1, min(int(count), 200))
    mid = doc["pages"][i].get("master")
    if master:
        m = next((m for m in doc["masters"] if master in (m["id"], m.get("name"))), None)
        if not m:
            raise ToolError(f"No hay maestra «{master}». Hay: {GC._list(m.get('name') for m in doc['masters'])}.")
        mid = m["id"]
    new = []
    at = i if before else i + 1
    for n in range(count):
        j = FM.add_page(doc, at + n, mid, duplicate_of=(i + n if before else i) if duplicate else None)
        new.append(j)
    ctx.page = new[0]
    return {"page": new[0], "select": [], "pages": new, "count": len(doc["pages"]), "pages_changed": True}


def set_section(doc, ctx: Ctx, section: str, page: int = -1) -> dict:
    """Nombre de sección de la página (sale en el índice y en {seccion})."""
    doc = _need(doc)
    i = _page(doc, ctx, page)
    doc["pages"][i]["section"] = section.strip()[:120]
    ctx.page = i
    return {"page": i, "select": [], "section": doc["pages"][i]["section"], "pages_changed": True}


# ------------------------------------------------------------------ crear: fotos
def photo_record(ctx: Ctx, source: str) -> dict:
    """La ficha de Flow de una foto: de Subidos o LIBRARY (como en Graphics) o de la biblioteca de Flow."""
    import flow_assets as FA
    try:
        path, _sid = ctx.use_photo(source)
    except ToolError as first:
        rec = None
        if ctx.cfg_dir and source and not isinstance(first, GC.Refused):   # solo si no estaba, nunca si se dijo que no
            lib = FA.Library(ctx.cfg_dir)
            rec = lib.assets.get(source)
        if not rec or rec.get("kind") not in ("photo", "image") or FA.link_status(rec) == "missing":
            raise
        why = GC.photo_block(ctx, rec.get("path", ""))      # la misma regla que Subidos y LIBRARY
        if why:
            raise GC.Refused(why) from None
        return rec
    return FA.asset_record(path, "file")


def _photos(ctx: Ctx, photos) -> list[dict]:
    items = [p.strip() for p in (photos.split(",") if isinstance(photos, str) else photos or []) if p and p.strip()]
    if not items:
        raise ToolError("Da al menos una foto (ids de LIBRARY o «subidos:<archivo>», separados por comas).")
    if len(items) > 2000:
        raise ToolError("Como mucho 2000 fotos de una vez.")
    import ai_attachments as AT
    with AT.leave_scope(ctx.cfg_dir):                        # LIBRARY y los espacios, leídos una vez
        return [photo_record(ctx, s) for s in items]         # todas antes de tocar nada


def _box_or_area(doc: dict, i: int, x, y, w, h) -> tuple[float, float, float, float]:
    import flow_story as ST
    ax, ay, aw, ah = ST.area(doc, i)
    return (in_len(doc, x) if x is not None else ax, in_len(doc, y) if y is not None else ay,
            in_len(doc, w) if w is not None else aw, in_len(doc, h) if h is not None else ah)


def add_frame(doc, ctx: Ctx, x=None, y=None, w=None, h=None, page: int = -1, field: str = "",
              photo: str = "") -> dict:
    """Marco de foto (sin caja, el área dentro de los márgenes), vacío o con `photo`. `field` = el nombre de la
    columna de la hoja que lo rellena al combinar datos (flow.data.merge)."""
    import flow_assets as FA
    doc = _need(doc)
    i = _page(doc, ctx, page)
    rec = photo_record(ctx, photo) if photo else None
    bx, by, bw, bh = _box_or_area(doc, i, x, y, w, h)
    el = FM.add_frame(doc, i, bx, by, bw, bh, name=field and f"Foto ({field})" or "")
    if field:
        el["field"] = field.strip()[:80]
    if rec:
        FA.place(doc, rec)
        el.update(asset=rec["id"], path=rec["path"], name=rec.get("name", ""))
    ctx.page = i
    return {"page": i, "select": [el["id"]], "id": el["id"], "element": el_info(doc, i, el)}


def put_photo(doc, ctx: Ctx, id: str, photo: str) -> dict:
    """La foto en un marco que ya existe (sustituye la que tuviera), centrada y sin zoom."""
    import flow_assets as FA
    doc = _need(doc)
    i = locate(doc, id)
    el = FM.find(doc, id)[1]
    if el.get("type") != "image":
        raise ToolError(f"«{G.layer_name(el)[:30]}» no es un marco de foto.")
    rec = photo_record(ctx, photo)
    FA.place(doc, rec)
    el.update(asset=rec["id"], path=rec["path"], name=rec.get("name", ""), fx=0.5, fy=0.5, zoom=1.0)
    ctx.page = i
    return {"page": i, "select": [id], "id": id, "element": el_info(doc, i, el)}


def place_photos(doc, ctx: Ctx, photos, after: int = -1, density: str = "normal", heroes: float = 0.1,
                 order: str = "time", chapters: bool = True, names: str = "", fill: bool = True) -> dict:
    """Maqueta las fotos como STORY: primero rellena los marcos vacíos desde la página `after`; el resto, en páginas
    nuevas detrás, por capítulos (pausas en la hora de la toma, con su página de título) y la composición que menos
    recorta cada foto. `density` airy|normal|dense, `heroes` = parte de fotos que van solas."""
    import flow_story as ST
    doc = _need(doc)
    if density not in ST.DENSITY:
        raise ToolError(f"density: {GC._list(ST.DENSITY)}.")
    if order not in ("time", "name", "score"):
        raise ToolError("order: time, name o score.")
    recs = _photos(ctx, photos)
    at = _page(doc, ctx, after)
    nm = [x.strip() for x in names.split("|") if x.strip()] if names else None
    res = ST.build(doc, recs, at=at, density=density, heroes=max(0.0, min(float(heroes), 1.0)), by=order,
                   chapter_pages=bool(chapters), names=nm, fill=bool(fill))
    first = res["pages"][0] if res["pages"] else (at or 0)
    ctx.page = first
    return {"page": first, "select": [], "pages": res["pages"], "chapters": res["chapters"],
            "photos": res["photos"], "filled": res["filled"], "crop_loss": round(res["loss"], 3),
            "pages_changed": True}


# ------------------------------------------------------------------ crear: texto y estilos
def _para_ids(doc: dict) -> list[str]:
    import flow_text as FT
    FT.ensure_styles(doc)
    return [s["id"] for s in FT.styles(doc)["para"]]


def _style(doc: dict, style: str) -> str:
    ids = _para_ids(doc)
    if style not in ids:
        raise ToolError(f"No hay estilo de párrafo «{style}». Hay: {GC._list(ids)} (flow.text.style_set crea uno).")
    return style


def _overrides(doc: dict, el: dict, align="", color="", size=None) -> None:
    import flow_text as FT
    if align:
        if align not in ("left", "center", "right", "justify"):
            raise ToolError("align: left, center, right o justify.")
        FT.set_text_prop(doc, el, "align", align)
    if color:
        FT.set_text_prop(doc, el, "color", GC._color(color))
    if size is not None:
        if float(size) <= 0:
            raise ToolError("size tiene que ser mayor que 0.")
        FT.set_text_prop(doc, el, "size", in_len(doc, size))


def add_text(doc, ctx: Ctx, text: str, style: str = "cuerpo", x=None, y=None, w=None, page: int = -1,
             align: str = "", color: str = "", size=None) -> dict:
    """Texto corto con un estilo de párrafo del documento (título, subtítulo, cuerpo, pie, cita o los propios);
    align, color y size quedan como cambios sobre el estilo. Sin caja, arriba del área de los márgenes y a su ancho.
    Para textos largos, flow.text.article."""
    import flow_text as FT
    doc = _need(doc)
    if not text.strip():
        raise ToolError("El texto está vacío.")
    i = _page(doc, ctx, page)
    sid = _style(doc, style)
    bx, by, bw, _bh = _box_or_area(doc, i, x, y, w, None)
    el = FM.add_text(doc, i, text, {"titulo": "title", "subtitulo": "subtitle"}.get(sid, "body"))
    el.update(x=bx, y=by, w=bw)
    FT.set_para_style(doc, el, sid)
    _overrides(doc, el, align, color, size)
    FT.apply_styles(doc)
    el["h"] = G.text_height(el)
    ctx.page = i
    return {"page": i, "select": [el["id"]], "id": el["id"], "element": el_info(doc, i, el)}


def add_article(doc, ctx: Ctx, text: str, page: int = -1, style: str = "cuerpo", x=None, y=None, w=None, h=None,
                continue_: bool = True) -> dict:
    """Texto largo (un artículo): sin caja, un marco por columna dentro de los márgenes; con caja, un marco ahí.
    Con `continue_`, si no cabe sigue en páginas nuevas detrás. Los párrafos se separan con una línea en blanco."""
    import flow_text as FT
    doc = _need(doc)
    if not text.strip():
        raise ToolError("El texto está vacío.")
    if len(text) > 400_000:
        raise ToolError("Texto demasiado largo (400 000 caracteres como mucho).")
    i = _page(doc, ctx, page)
    sid = _style(doc, style)
    n = len(doc["pages"])
    if x is None and y is None and w is None and h is None:
        s = FT.place_story(doc, i, text, pstyle=sid, flow=bool(continue_))
    else:
        bx, by, bw, bh = _box_or_area(doc, i, x, y, w, h)
        s, _fr = FT.new_story(doc, i, text, bx, by, bw, bh, pstyle=sid)
        if continue_:
            FT.autoflow(doc, s["id"])
    FT.reflow(doc)
    ctx.page = i
    return {"page": i, "select": list(s["frames"][:1]), "story": s["id"], "frames": len(s["frames"]),
            "added_pages": len(doc["pages"]) - n, "overflow": bool(s.get("overflow")),
            "pages_changed": len(doc["pages"]) != n}


def text_style(doc, ctx: Ctx, id: str, style: str, keep_changes: bool = False) -> dict:
    """Pone un estilo de párrafo a un texto o a todo su artículo (sin `keep_changes`, quita sus cambios a mano)."""
    import flow_text as FT
    doc = _need(doc)
    i = locate(doc, id)
    el = FM.find(doc, id)[1]
    if el.get("type") != "text":
        raise ToolError(f"«{G.layer_name(el)[:30]}» no es un texto.")
    sid = _style(doc, style)
    target = FT.story_of(doc, el) or el
    FT.set_para_style(doc, target, sid, keep_overrides=bool(keep_changes))
    if target is el:
        el["h"] = max(el["h"], G.text_height(el))
    ctx.page = i
    return {"page": i, "select": [id], "id": id, "element": el_info(doc, i, el)}


STYLE_KEYS = ("font", "size", "bold", "italic", "color", "align", "line", "spacing", "upper")


def style_set(doc, ctx: Ctx, style: str, name: str = "", based_on: str = "", font: str = "", size=None,
              bold=None, italic=None, color: str = "", align: str = "", line=None, spacing=None, upper=None) -> dict:
    """Crea o cambia un estilo de párrafo: todo texto y artículo con ese estilo cambia a la vez (lo cambiado a mano en
    un texto se conserva). Para un estilo nuevo, `style` es su id y `name` su nombre."""
    import flow_text as FT
    doc = _need(doc)
    ids = _para_ids(doc)
    props = {}
    if font:
        props["font"] = GC.check_font(ctx, font)
    if size is not None:
        if float(size) <= 0:
            raise ToolError("size tiene que ser mayor que 0.")
        props["size"] = in_len(doc, size)
    for k, v in (("bold", bold), ("italic", italic), ("upper", upper)):
        if v is not None:
            props[k] = bool(v)
    if color:
        props["color"] = GC._color(color)
    if align:
        if align not in ("left", "center", "right", "justify"):
            raise ToolError("align: left, center, right o justify.")
        props["align"] = align
    if line is not None:
        props["line"] = max(0.7, min(float(line), 3.0))
    if spacing is not None:
        props["spacing"] = float(spacing)
    if style in ids:
        if based_on:
            raise ToolError("based_on solo al crear un estilo.")
        st = FT.para_style(doc, style)
        st.update(props)
        if name:
            st["name"] = name.strip()[:60]
        created = False
    else:
        if based_on and based_on not in ids:
            raise ToolError(f"No hay estilo «{based_on}» en el que basarlo. Hay: {GC._list(ids)}.")
        st = FT.new_para_style(doc, name.strip()[:60] or style, based_on=based_on or "cuerpo", **props)
        st["id"] = style.strip()[:40] or st["id"]
        created = True
    FT.apply_styles(doc)
    users = sum(1 for t in FT._text_targets(doc) if t.get("pstyle") == st["id"])
    return {"page": ctx.page, "select": [], "style": st["id"], "created": created, "used_by": users,
            "all_pages": True}


# ------------------------------------------------------------------ crear: índice, tablas, marca
def add_toc(doc, ctx: Ctx, page: int = -1, levels: str = "section,titulo", title: str = "Índice") -> dict:
    """Índice en la página (sustituye al que hubiera): secciones de página y títulos con su número de página."""
    import flow_toc as FTOC
    doc = _need(doc)
    i = _page(doc, ctx, page)
    lv = tuple(x.strip() for x in levels.split(",") if x.strip())
    bad = [x for x in lv if x not in FTOC.LEVELS]
    if bad or not lv:
        raise ToolError(f"levels: {GC._list(FTOC.LEVELS)} separados por comas.")
    n = len(doc["pages"])
    res = FTOC.build(doc, i, levels=lv, title=title.strip()[:80] or "Índice")
    if not res.get("entries"):
        raise ToolError("No hay nada que poner en el índice: pon secciones (flow.page.section) o títulos.")
    ctx.page = i
    return {"page": i, "select": [], "entries": int(res["entries"]), "pages": res.get("pages", [i]),
            "pages_changed": len(doc["pages"]) != n}


def update_toc(doc, ctx: Ctx) -> dict:
    import flow_toc as FTOC
    doc = _need(doc)
    n = len(doc["pages"])
    res = FTOC.update(doc)
    if res is None:
        raise ToolError("El documento no tiene índice: ponlo con flow.toc.add.")
    return {"page": ctx.page, "select": [], "entries": int(res.get("entries") or 0), "all_pages": True,
            "pages_changed": len(doc["pages"]) != n}


def _rows(data: str) -> list[list[str]]:
    import csv
    import io
    text = (data or "").strip()
    if not text:
        raise ToolError("Sin datos: una fila por línea y las celdas separadas por «;» (o tabulador o coma).")
    if len(text) > 200_000:
        raise ToolError("Demasiados datos de una vez (200 000 caracteres como mucho).")
    if "\n" not in text and ";" in text and " / " in text:
        text = "\n".join(p.strip() for p in text.split(" / "))     # «A;B / x;y»: como se escribe en una frase
    first = text.splitlines()[0]
    delim = ";" if ";" in first else ("	" if "	" in first else ",")
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    return [r for r in rows if any(r)]


def _table_style(doc, ctx: Ctx) -> dict | None:
    """Con una marca aplicada, la tabla en sus colores (cabecera en el principal, bandas en el neutro, texto en el
    principal): así no salen colores fuera de la paleta. Sin marca, los de siempre."""
    if not doc.get("brand"):
        return None
    try:
        cols = [c for c in (ctx.full_brand() or {}).get("colors") or [] if c.get("hex")]
    except Exception:  # noqa: BLE001
        return None
    role = {c.get("role"): c["hex"] for c in cols}
    main = role.get("primary") or (cols[0]["hex"] if cols else None)
    if not main:
        return None
    light = role.get("neutral") or "#FFFFFF"
    return {"header_fill": main, "header_color": "#FFFFFF", "fill": "#FFFFFF", "band": light, "color": main,
            "line": light}


def add_table(doc, ctx: Ctx, rows: str, page: int = -1, x=None, y=None, w=None, header: bool = True) -> dict:
    """Tabla con estas filas (una por línea, celdas con «;»), la primera de cabecera; sin caja, dentro de los
    márgenes. Es un grupo de textos y formas editable como los demás."""
    import flow_table as FTB
    doc = _need(doc)
    i = _page(doc, ctx, page)
    data = _rows(rows)
    if len(data) > 400 or max(len(r) for r in data) > 20:
        raise ToolError("Como mucho 400 filas y 20 columnas.")
    t = FTB.new_table(doc, i, data, x=in_len(doc, x) if x is not None else None,
                      y=in_len(doc, y) if y is not None else None, w=in_len(doc, w) if w is not None else None,
                      header=bool(header), style=_table_style(doc, ctx))
    els = FTB.elements(doc, t["id"])
    ctx.page = i
    x0 = min(e["x"] for e in els)
    y0 = min(e["y"] for e in els)
    x1 = max(e["x"] + e["w"] for e in els)
    y1 = max(e["y"] + e["h"] for e in els)
    return {"page": i, "select": [e["id"] for e in els[:1]], "table": t["id"], "rows": len(data),
            "cols": max(len(r) for r in data), "box": {"x": out_len(doc, x0), "y": out_len(doc, y0),
                                                       "w": out_len(doc, x1 - x0), "h": out_len(doc, y1 - y0)}}


def apply_brand(doc, ctx: Ctx, pages: str = "", recolor: bool = True, fonts: bool = True) -> dict:
    """La marca activa en el documento (o en esas páginas, «0,2,5»): sus fuentes en títulos y textos y, con
    `recolor`, sus colores en lugar de los del documento. Queda apuntada para avisar si la marca cambia."""
    doc = _need(doc)
    b = ctx.full_brand()
    if not b:
        raise ToolError("No hay ninguna marca activa (BRAND STUDIO o la pestaña Marca de Graphics).")
    idx = None
    if pages.strip():
        try:
            idx = sorted({int(p) for p in pages.split(",") if p.strip()})
        except ValueError:
            raise ToolError("pages: números de página separados por comas (0 = la primera).") from None
        for p in idx:
            _page(doc, ctx, p)
    n = FM.apply_brand(doc, b, idx, fonts=bool(fonts), recolor=bool(recolor))
    return {"page": ctx.page, "select": [], "brand": b.get("name", ""), "changed": n, "all_pages": True,
            "pages_changed": True}


# ------------------------------------------------------------------ combinar datos
def merge(doc, ctx: Ctx, data: str, pages: str = "", cols: int = 1, rows: int = 1, name: str = "") -> dict:
    """Documento nuevo con las páginas de plantilla repetidas para cada registro de la hoja `data` (cabecera + una
    fila por registro, celdas con «;»): {{Campo}} en los textos y los marcos con `field` (sus valores, ids de fotos
    de LIBRARY o Subidos). Con cols × rows, varios registros por página. El documento de partida no cambia."""
    import flow_merge as FMG
    doc = _need(doc)
    table = _rows(data)
    if len(table) < 2:
        raise ToolError("La hoja necesita la fila de cabecera y al menos un registro.")
    head = [h or f"Columna {n + 1}" for n, h in enumerate(table[0])]
    recs = [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in table[1:]]
    idx = None
    if pages.strip():
        try:
            idx = sorted({int(p) for p in pages.split(",") if p.strip()})
        except ValueError:
            raise ToolError("pages: números de página separados por comas (0 = la primera).") from None
        for p in idx:
            _page(doc, ctx, p)
    missing = FMG.check(doc, head, idx)
    if missing:
        raise ToolError(f"La plantilla usa campos que la hoja no tiene: {GC._list(missing)}. La hoja tiene: "
                        f"{GC._list(head)}.")
    _t, images = FMG.fields_in(doc, idx)
    import ai_attachments as AT
    with AT.leave_scope(ctx.cfg_dir):                        # la regla común, leída una vez para todas las filas
        for r in recs:                                       # fotos por su id, nunca rutas
            for k in list(r):
                if FMG._key(k) in images and r[k].strip():
                    r[k] = photo_record(ctx, r[k].strip())["path"]
    try:
        out, warns = FMG.merge(doc, recs, "", idx, cols=int(cols), grid_rows=int(rows), name=name.strip()[:120])
    except ValueError as ex:
        raise ToolError(str(ex)) from None
    FM.normalize(out)
    return {"document": out, "records": len(recs), "pages": len(out["pages"]), "warnings": warns}


# ------------------------------------------------------------------ cartelería y gran formato
def signage_products(doc, ctx: Ctx) -> dict:
    """Los productos de cartelería y gran formato: medida, sangrado, zona segura, si la medida es orientativa (se
    puede cambiar al crear) y la escala a la que se diseña (1:10 en gran formato)."""
    import production as PR
    return {"groups": {g: [{"name": r["name"], "width_mm": r["w_mm"], "height_mm": r["h_mm"],
                            "bleed_mm": r["bleed_mm"], "safe_mm": r["safe_mm"],
                            "orientative": r["orientative"], "scale": r["scale"]}
                           for r in PR.sign_products(g)] for g in PR.SIGN_GROUPS},
            "note": "Las cifras de sangrado y zona segura son de partida: manda la especificación de tu taller."}


def _reading(doc: dict, view_m: float) -> dict:
    import production as PR
    sc = float((doc.get("production") or {}).get("scale", 1.0) or 1.0)
    letter = PR.distance_letter_mm(view_m)
    size = PR.mm_to_px(doc, letter / PR.CAP_HEIGHT / sc)
    return {"view_m": view_m, "photo_ppi": round(PR.distance_ppi(view_m)), "cap_height_mm": round(letter, 1),
            "min_text_size": out_len(doc, size), "unit": doc.get("unit", "px"), "scale": sc,
            "why": "ppp por la agudeza visual (1 minuto de arco) y mayúsculas por la regla de rotulación (2,5 cm por "
                   "cada 10 m aprox.); son cifras orientativas: manda tu taller."}


def signage_reading(doc, ctx: Ctx, view_m=None) -> dict:
    """Qué pide la distancia de lectura (la del documento o `view_m`): ppp de las fotos a tamaño real, alto de las
    mayúsculas y el tamaño de letra mínimo en la unidad del documento (con su escala)."""
    doc = _need(doc)
    vm = float(view_m if view_m is not None else (doc.get("production") or {}).get("view_m") or 0)
    if vm <= 0:
        raise ToolError("El documento no dice a qué distancia se mira: da view_m (o ponla con flow.signage.view).")
    return _reading(doc, vm)


def signage_view(doc, ctx: Ctx, view_m: float) -> dict:
    """La distancia de lectura del documento: desde ahí avisa flow.doc.check de fotos y letras que no se ven."""
    import production as PR
    doc = _need(doc)
    if not 0.2 <= float(view_m) <= 500:
        raise ToolError("view_m: de 0,2 a 500 metros.")
    PR.spec(doc)["view_m"] = float(view_m)
    return dict(_reading(doc, float(view_m)), page=ctx.page, select=[])


def _sizes(sizes: str) -> list[tuple]:
    import production as PR
    out = []
    for part in [x.strip() for x in (sizes or "").split("|") if x.strip()]:
        name, _, wh = part.partition("@")
        name = name.strip()
        try:
            PR.product(name)
        except KeyError:
            raise ToolError(f"No hay producto «{name}» (flow.signage.products).") from None
        w = h = None
        if wh.strip():
            try:
                w, h = (float(v.replace(",", ".")) for v in wh.lower().replace("x", "×").split("×"))
            except ValueError:
                raise ToolError(f"«{wh.strip()}»: la medida va como 400×100 (mm).") from None
            if name not in PR.ORIENTATIVE:
                raise ToolError(f"«{name}» es una medida de norma: no se cambia (las orientativas sí).")
        out.append((name, w, h))
    if not out:
        raise ToolError("Da al menos un producto: «Póster A3 | Lona PVC 300×100@400×100».")
    if len(out) > 12:
        raise ToolError("Como mucho 12 medidas de una vez.")
    return out


def signage_campaign(doc, ctx: Ctx, sizes: str) -> dict:
    """La misma pieza en otras medidas: un documento nuevo por producto (separados por «|»; «producto@400×100»
    para una medida propia en las orientativas), con el diseño recolocado a su proporción. El original apunta sus
    medidas y cada medida recuerda su origen: si el original cambia, flow.doc.check lo avisa en la medida (nunca
    se rehace sola). Los documentos nuevos van en `made`; quien llama los guarda."""
    import flow_campaign as FC
    import flow_store as FS
    doc = _need(doc)
    want = _sizes(sizes)
    made = []
    for name, w, h in want:
        d = FC.make_size(doc, name, w, h, ctx.path)
        FM.normalize(d)
        path = FS.doc_path(ctx.cfg_dir, d["id"]) if ctx.cfg_dir else ""
        FC.note_size(doc, d, path)
        made.append((d, path))
    import production as PR
    info = [{"id": d["id"], "name": d["name"], "product": PR.spec(d).get("product", ""),
             "size_mm": [round(v, 1) for v in PR.trim_mm(d, 0)], "scale": PR.spec(d).get("scale", 1.0)}
            for d, _p in made]
    return {"page": ctx.page, "select": [], "documents": info, "made": made}


# ------------------------------------------------------------------ registro
READ = {"flow.doc.read": read, "flow.doc.check": check, "flow.templates.list": templates,
        "flow.signage.products": signage_products, "flow.signage.reading": signage_reading}
ELEMENT_TOOLS = ("el.set_box", "el.set_color", "el.set_font", "el.style_text", "el.clear_text_styles",
                 "el.set_text", "el.set_align", "el.set_opacity", "el.set_rotation", "el.set_order", "el.set_crop",
                 "el.align", "el.distribute", "el.group", "el.ungroup",
                 "el.add_shape", "el.add_qr", "page.background", "brand.add_logo",
                 "photo.adjust", "photo.shade", "photo.cut", "photo.uncut")
CHANGE = {"flow.el.to_bleed": to_bleed, "flow.text.continue": continue_story,
          "flow.page.insert": add_page, "flow.page.section": set_section,
          "flow.el.add_frame": add_frame, "flow.el.put_photo": put_photo, "flow.photos.place": place_photos,
          "flow.text.add": add_text, "flow.text.article": add_article, "flow.text.style": text_style,
          "flow.text.style_set": style_set, "flow.toc.add": add_toc, "flow.toc.update": update_toc,
          "flow.table.add": add_table, "flow.brand.apply": apply_brand,
          "flow.signage.view": signage_view, "flow.signage.campaign": signage_campaign,
          **{"flow." + t: _delegate("graphics." + t) for t in ELEMENT_TOOLS}}
TOOLS = {**READ, **CHANGE}
# dan un documento nuevo ({"document": …}): no cambian el abierto; la ventana lo abre (y lo guarda)
NEW = {"flow.data.merge": merge}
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
