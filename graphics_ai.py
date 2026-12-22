"""Herramientas de GRAPHICS con parámetros (D-249, D-250): lo mínimo para diseñar con llamadas, sin ratón.

Las llama cualquiera por `actions.bind.call` (la IA por `ai_system.tools.ToolEngine`, Academy y Ctrl+K): cada una es
una acción del registro (`actions/graphics.py`, `DESIGN`) y aquí está lo que hace con la ventana viva (`handlers`).
Nada de IA ni de red aquí.

- Ids de elemento estables (los del diseño) y medidas en la **unidad del documento** (`unit`: px o mm; también el
  tamaño de la letra), redondeadas a 0,1.
- Todo queda editable: textos, formas, fotos y QR de siempre; nunca una imagen plana.
- Cada cambio es un paso de Ctrl+Z por `GraphicsView.commit` (el historial por acciones lo apunta una vez, con el
  nombre de la acción en curso).
- Un parámetro malo o un id que no existe lanza `ToolError` con lo que sí vale, **antes** de tocar nada.
- Fotos solo por id de LIBRARY («lib:…» o el id del activo) o de Subidos («subidos:<archivo>»); nunca una ruta.
- Resultado: un dict JSON (`document`, `elements`, `id`/`ids`, `issues`, `image` con el PNG en base64).
"""
from __future__ import annotations

import base64
import difflib
import os
import re

import graphics_engine as G

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp", ".arw", ".nef", ".cr2", ".cr3", ".dng",
             ".raf", ".heic", ".hif", ".avif")
ORDER = {"front": "front", "back": "back", "forward": "up", "backward": "down"}
ALIGN_HOW = ("left", "hcenter", "right", "top", "vcenter", "bottom")
TEXT_ALIGN = ("left", "center", "right", "justify")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
SHRUNK = 0.6          # un texto que se encogió por debajo del 60 % de su tamaño ya «no cabe»
MARGIN_PX = 0.03      # margen de seguridad en diseños de pantalla: 3 % del lado corto


class ToolError(ValueError):
    """Lo que el que llama ha pedido mal (un id, un valor): el mensaje dice lo que sí vale. Nada ha cambiado."""


# ------------------------------------------------------------------ unidades
def _k(d: dict) -> float:
    """px internos por unidad del documento."""
    return G.mm_to_px(1.0, d.get("dpi", G.PRINT_DPI)) if d.get("unit") == "mm" else 1.0


def out_len(d: dict, v) -> float:
    return round(float(v) / _k(d), 1)


def in_len(d: dict, v) -> float:
    return float(v) * _k(d)


def _list(xs, n: int = 12) -> str:
    xs = list(xs)
    more = f"… (y {len(xs) - n} más)" if len(xs) > n else ""
    return ", ".join(str(x) for x in xs[:n]) + more


def _color(v: str, what: str = "color") -> str:
    if not isinstance(v, str) or not _COLOR.match(v.strip()):
        raise ToolError(f"{what}: «{v}» no es un color; usa #RRGGBB (o #RRGGBBAA con transparencia).")
    return v.strip().upper()


# ------------------------------------------------------------------ lo que se lee
def source_of(el: dict, uploads: str = "") -> str:
    """De dónde es una foto, sin rutas: «lib:…», «subidos:<archivo>» o solo el nombre del archivo."""
    if el.get("source"):
        return el["source"]
    p = el.get("path") or ""
    if not p:
        return ""
    if uploads and os.path.normcase(os.path.dirname(p)) == os.path.normcase(uploads):
        return "subidos:" + os.path.basename(p)
    return os.path.basename(p)


def el_info(d: dict, el: dict, page: int, uploads: str = "") -> dict:
    t = el.get("type")
    out = {"id": el["id"], "type": t, "name": G.layer_name(el) if t else "", "page": page,
           "x": out_len(d, el["x"]), "y": out_len(d, el["y"]), "w": out_len(d, el["w"]), "h": out_len(d, el["h"]),
           "rot": round(float(el.get("rot", 0.0)), 1), "opacity": round(float(el.get("opacity", 1.0)), 2),
           "locked": bool(el.get("locked")), "hidden": bool(el.get("hidden"))}
    if el.get("group"):
        out["group"] = el["group"]
    if t == "text":
        out.update(text=el.get("text", ""), font=el.get("font", ""), size=out_len(d, el.get("size", 0)),
                   bold=bool(el.get("bold")), italic=bool(el.get("italic")), upper=bool(el.get("upper")),
                   color=el.get("color", ""), align=el.get("align", "center"))
        if (el.get("tfx") or {}).get("type"):
            out["effect"] = el["tfx"]["type"]
    elif t == "shape":
        out.update(shape=el.get("shape", ""), fill=el.get("fill", ""), stroke=el.get("stroke", ""),
                   stroke_w=out_len(d, el.get("stroke_w", 0.0)), radius=out_len(d, el.get("radius", 0.0)))
    elif t == "image":
        out.update(source=source_of(el, uploads), empty=not el.get("path"),
                   crop={"zoom": round(float(el.get("zoom", 1.0)), 3), "fx": round(float(el.get("fx", .5)), 3),
                         "fy": round(float(el.get("fy", .5)), 3)})
    elif t == "vector" and el.get("qr"):
        out["qr"] = el["qr"]
    return out


def doc_info(d: dict, page: int = -1, uploads: str = "") -> dict:
    G.sync_page(d)
    pages = []
    for i, pg in enumerate(d["pages"]):
        info = {"index": i, "background": pg.get("bg", "#FFFFFF"), "count": len(pg["elements"])}
        if page < 0 or page == i:
            info["elements"] = [el_info(d, e, i, uploads) for e in pg["elements"]]
        pages.append(info)
    return {"id": d.get("id", ""), "name": d.get("name", ""), "unit": d.get("unit", "px"),
            "width": out_len(d, d["w"]), "height": out_len(d, d["h"]), "dpi": d.get("dpi"),
            "size": G.size_label(d), "page": d.get("page", 0), "pages": pages}


def find(d: dict, eid) -> tuple[int, dict]:
    """(página, elemento) del id; si no está, ToolError con los ids de la página activa."""
    G.sync_page(d)
    for i, pg in enumerate(d["pages"]):
        for e in pg["elements"]:
            if e["id"] == eid:
                return i, e
    ids = [f"{e['id']} ({G.layer_name(e)})" for e in d["elements"]]
    raise ToolError(f"No hay ningún elemento «{eid}». En la página {d.get('page', 0)}: "
                    + (_list(ids) if ids else "ninguno") + ".")


def parse_ids(d: dict, ids: str, need: int = 1) -> tuple[int, list[dict]]:
    """«a, b, c» → (página, elementos); todos de la misma página."""
    parts = [x.strip() for x in str(ids or "").replace(";", ",").split(",") if x.strip()]
    if len(parts) < need:
        raise ToolError(f"Hacen falta al menos {need} ids separados por comas.")
    found = [find(d, x) for x in dict.fromkeys(parts)]
    pages = {p for p, _ in found}
    if len(pages) > 1:
        raise ToolError("Los elementos tienen que estar en la misma página (están en " + _list(sorted(pages)) + ").")
    return found[0][0], [e for _, e in found]


def fonts_available() -> set:
    try:
        from PySide6.QtGui import QFontDatabase
        return {f.lower() for f in QFontDatabase.families()}
    except Exception:  # noqa: BLE001 — sin Qt no se comprueba la fuente
        return set()


def check_font(font: str) -> str:
    fams = fonts_available()
    if fams and font.lower() not in fams:
        close = difflib.get_close_matches(font.lower(), sorted(fams), n=5, cutoff=0.6)
        raise ToolError(f"No está la fuente «{font}» en este equipo."
                        + (f" Parecidas: {_list(close)}." if close else " Usa una instalada (p. ej. Segoe UI)."))
    return font


# ------------------------------------------------------------------ comprobar (lo que ya hay + lo que faltaba)
def _issue(rule, sev, text, page=None, element=None) -> dict:
    return {"rule": rule, "severity": sev, "page": page, "element": element, "text": text}


def check(d: dict, cache, brand: dict | None = None, fonts: set | None = None, page: int = -1) -> list[dict]:
    """Texto que no cabe o se sale, solapes de textos, contraste, margen, fuentes que faltan y ppp de las fotos.
    Reutiliza `brand_core.check` (contraste, margen, marca) y `production.preflight` (fuera de página, ppp, fuente
    que falta, letra pequeña); lo de Graphics que no tenía comprobador (texto encogido o fuera, solapes, margen en
    pantalla, foto ampliada) se mira aquí."""
    from brand_core import check as BC
    import production as PR
    G.sync_page(d)
    sev = {"error": "error", "warning": "warn", "info": "info"}
    out = []
    b = brand if brand and brand.get("id") else {"id": "", "name": "", "rules": []}
    try:
        for x in BC.check(d, b):
            if x.get("code") == "stale_brand" and not brand:
                continue
            out.append(_issue(x.get("code") or x.get("rule", ""), sev.get(x.get("level"), "info"), x["message"],
                              x.get("page"), x.get("element")))
    except Exception as ex:  # noqa: BLE001 — una marca rara no impide el resto
        out.append(_issue("brand", "info", f"No se pudo comprobar la marca: {ex}"))
    mm = d.get("unit") == "mm"
    keep = {"outside", "font_missing", "dpi", "small_text"} if mm else {"outside", "font_missing"}
    try:
        pd = dict(d, layout={"bleed": 0.0, "margins": [0.0] * 4}, assets={})    # un diseño de Graphics, sin sangrado
        for x in PR.preflight(pd, PR.generic_profile(), cache, "pdf", fonts=fonts):
            if x.get("code") in keep:
                out.append(_issue(x["code"], sev.get(x.get("level"), "info"), x["message"], x.get("page"),
                                  x.get("element")))
    except Exception as ex:  # noqa: BLE001
        out.append(_issue("preflight", "info", f"No se pudo hacer la comprobación de imprenta: {ex}"))
    W, H = d["w"], d["h"]
    m = MARGIN_PX * min(W, H)
    for i, pg in enumerate(d["pages"]):
        texts = []
        for e in pg["elements"]:
            if e.get("hidden"):
                continue
            x0, y0, x1, y1 = G.bbox(e)
            nm = G.layer_name(e)
            if e.get("type") == "text":
                texts.append((e, (x0, y0, x1, y1)))
                top = float(e.get("size_max") or 0)
                if top and float(e.get("size", top)) < top * SHRUNK:
                    out.append(_issue("text_shrunk", "warn", f"«{nm}» no cabe en su caja: la letra ha bajado de "
                                      f"{out_len(d, top):g} a {out_len(d, e['size']):g} {d.get('unit', 'px')}.",
                                      i, e["id"]))
                inside = x1 > 0 and y1 > 0 and x0 < W and y0 < H
                if inside and (x0 < -0.5 or y0 < -0.5 or x1 > W + 0.5 or y1 > H + 0.5):
                    out.append(_issue("text_outside", "error", f"«{nm}» se sale de la página.", i, e["id"]))
                elif inside and not mm and (x0 < m or y0 < m or x1 > W - m or y1 > H - m):
                    out.append(_issue("margins", "info", f"«{nm}» está a menos de {out_len(d, m):g} px del "
                                      "borde.", i, e["id"]))
            elif e.get("type") == "image" and e.get("path") and not mm and os.path.exists(e["path"]):
                iw, ih = cache.full_size(e["path"])
                if iw:
                    _x, _y, cw, _ch = G.cover_box(iw, ih, e["w"], e["h"], e.get("zoom", 1.0))
                    if cw < e["w"] * 0.9:
                        out.append(_issue("dpi", "warn", f"«{nm}» se ve ampliada ×{e['w'] / max(cw, 1):.1f}: "
                                          "puede verse borrosa.", i, e["id"]))
        for a in range(len(texts)):
            for c in range(a + 1, len(texts)):
                (ea, ba), (ec, bc) = texts[a], texts[c]
                ix = min(ba[2], bc[2]) - max(ba[0], bc[0])
                iy = min(ba[3], bc[3]) - max(ba[1], bc[1])
                if ix > 1 and iy > 1 and ix * iy > 0.15 * min((ba[2] - ba[0]) * (ba[3] - ba[1]),
                                                              (bc[2] - bc[0]) * (bc[3] - bc[1])):
                    out.append(_issue("overlap", "warn", f"«{G.layer_name(ea)}» y «{G.layer_name(ec)}» se montan.",
                                      i, ea["id"]))
    order = {"error": 0, "warn": 1, "info": 2}
    out = [x for x in out if page < 0 or x["page"] in (None, -1, page)]
    return sorted(out, key=lambda x: (order[x["severity"]], x["page"] if isinstance(x["page"], int) else -1))


# ------------------------------------------------------------------ la ventana
class Tools:
    """Las herramientas sobre un anfitrión: la `GraphicsView` de la persona o, en segundo plano (D-251), el `Host` sin
    ventana de `ai_system/graphics_host.py` con el documento del encargo. El mismo código en los dos.

    Lo que usa del anfitrión (no más; una prueba de la sesión de IA lo comprueba):
      d                        el diseño (dict de `graphics_engine`)
      cfg_dir                  carpeta de ajustes (LIBRARY, marca, referencias)
      brand                    el kit de marca (dict: title_font, body_font, colors, palettes, logos)
      canvas.cache             un `graphics_engine.ImageCache`
      uploads_dir()            carpeta de Subidos
      commit()                 un paso de deshacer
      rebuild(select=None)     repintar tras un cambio (en el Host, nada)
      goto_page(i, recenter=False)
      load_design(d)           abrir un diseño nuevo (graphics.doc.new)
    Solo si los tiene (la ventana), con `getattr`: selected(), refresh_pages(), _upload_links(), canvas.set_page(),
    canvas.resetCachedContent(), canvas.sc, size_lbl, top_size."""

    def __init__(self, view):
        self.v = view

    def _opt(self, path: str):
        """Un atributo de la ventana que el Host puede no tener (None si falta)."""
        obj = self.v
        for part in path.split("."):
            obj = getattr(obj, part, None)
            if obj is None:
                return None
        return obj

    def _links(self) -> list:
        fn = self._opt("_upload_links")
        try:
            return list(fn()) if fn else []
        except Exception:  # noqa: BLE001
            return []

    def _dark_bg(self) -> bool:
        c = G.qcolor(self.d.get("bg", "#FFFFFF"))
        return c.lightness() < 110

    def _aspect(self, path: str) -> float:
        w, h = self.v.canvas.cache.full_size(path)
        return w / h if w and h else 1.5

    # ---------------------------------------------------------------- comunes
    @property
    def d(self) -> dict:
        d = getattr(self.v, "d", None)
        if not d:
            raise ToolError("No hay ningún diseño abierto en Graphics: crea uno con graphics.doc.new.")
        return d

    def _uploads(self) -> str:
        try:
            return self.v.uploads_dir()
        except Exception:  # noqa: BLE001
            return ""

    def _page(self, page: int) -> int:
        d = self.d
        if page < 0:
            return d.get("page", 0)
        if page >= len(d["pages"]):
            raise ToolError(f"La página {page} no existe: hay {len(d['pages'])} (de 0 a {len(d['pages']) - 1}).")
        return page

    def _go(self, page: int) -> None:
        if page != self.d.get("page", 0):
            self.v.goto_page(page, recenter=False)

    def _done(self, select=None, all_pages: bool = False) -> None:
        v = self.v
        if all_pages and self._opt("canvas.resetCachedContent"):
            v.canvas.resetCachedContent()
        v.rebuild(select=select)
        v.commit()
        if self._opt("refresh_pages"):
            v.refresh_pages()

    def _editable(self, el: dict) -> None:
        if el.get("locked"):
            raise ToolError(f"«{G.layer_name(el)}» está bloqueado: desbloquéalo antes.")

    def _box(self, el: dict, x=None, y=None, w=None, h=None) -> None:
        d = self.d
        for k, val in (("w", w), ("h", h)):
            if val is not None and val <= 0:
                raise ToolError(f"{k} tiene que ser mayor que 0.")
        if x is not None:
            el["x"] = in_len(d, x)
        if y is not None:
            el["y"] = in_len(d, y)
        if el.get("type") == "text":
            if w is not None:
                el["w"] = in_len(d, w)
            if h is not None:
                el["fit_h"] = in_len(d, h)
            G.fit_text(el)
        else:
            if w is not None:
                el["w"] = in_len(d, w)
            if h is not None:
                el["h"] = in_len(d, h)

    def _new(self, el: dict, page: int) -> dict:
        page = self._page(page)
        self._go(page)
        self.d["elements"].append(el)
        self._done(select=[el["id"]])
        return {"id": el["id"], "element": el_info(self.d, el, page, self._uploads())}

    def _edit(self, eid: str, fn) -> dict:
        page, el = find(self.d, eid)
        self._editable(el)
        fn(el)                               # valida y cambia (ToolError antes de cambiar nada)
        self._go(page)
        self._done(select=[el["id"]])
        return {"id": el["id"], "element": el_info(self.d, el, page, self._uploads())}

    # ---------------------------------------------------------------- leer
    def read(self, page: int = -1) -> dict:
        if page >= 0:
            self._page(page)
        return {"document": doc_info(self.d, page, self._uploads())}

    def selection(self) -> dict:
        d = self.d
        p = d.get("page", 0)
        sel = self._opt("selected")
        els = sel() if sel else []
        return {"page": p, "ids": [e["id"] for e in els], "elements": [el_info(d, e, p, self._uploads()) for e in els]}

    def brand(self) -> dict:
        kit = getattr(self.v, "brand", None) or {}
        name = ""
        try:
            import brand_core.kit as BK
            b = BK.active(self.v.cfg_dir)
            name = (b or {}).get("name", "")
        except Exception:  # noqa: BLE001
            pass
        return {"brand": {"name": name, "title_font": kit.get("title_font", ""), "body_font": kit.get("body_font", ""),
                          "colors": list(kit.get("colors") or []),
                          "palettes": [{"index": i, "name": p.get("name", ""), "colors": list(p.get("colors") or [])}
                                       for i, p in enumerate(kit.get("palettes") or [])],
                          "logos": [os.path.basename(x) for x in kit.get("logos") or []]}}

    def templates(self, group: str = "") -> dict:
        tps = [{"name": n, "group": G.TEMPLATE_GROUP.get(n, ""), "size": G.TEMPLATE_SIZE.get(n, "")}
               for n in G.TEMPLATES if not group or G.TEMPLATE_GROUP.get(n, "").lower() == group.lower()]
        if group and not tps:
            raise ToolError(f"No hay plantillas del grupo «{group}». Grupos: "
                            + _list(sorted({g for g in G.TEMPLATE_GROUP.values() if g}), 30) + ".")
        sizes = [{"name": n, "group": g, "width": w, "height": h, "unit": u} for g, n, w, h, u in G.PRESETS]
        import graphics_magic as M
        return {"templates": tps, "sizes": sizes, "styles": list(M.STYLE_NAMES)}

    def uploads(self) -> dict:
        up = self._uploads()
        files = []
        if up:
            files = [os.path.join(up, n) for n in sorted(os.listdir(up))
                     if n.lower().endswith(IMAGE_EXT) and not n.endswith("-svg.png")]
            files += self._links()
        out = []
        for p in files:
            w, h = self.v.canvas.cache.full_size(p)
            out.append({"id": "subidos:" + os.path.basename(p), "name": os.path.basename(p), "w": w, "h": h})
        return {"uploads": out}

    def thumbnail(self, page: int = -1, side: int = 512) -> dict:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        d = self.d
        page = self._page(page)
        img = G.thumbnail(G.page_views(d)[page], self.v.canvas.cache, side)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return {"image": {"mime": "image/png", "base64": base64.b64encode(bytes(ba)).decode("ascii"),
                          "w": img.width(), "h": img.height(), "page": page}}

    def check(self, page: int = -1) -> dict:
        d = self.d
        if page >= 0:
            self._page(page)
        b = None
        try:
            import brand_core.kit as BK
            b = BK.active(self.v.cfg_dir)
        except Exception:  # noqa: BLE001
            b = None
        issues = check(d, self.v.canvas.cache, b, fonts_available(), page)
        counts = {k: sum(1 for x in issues if x["severity"] == k) for k in ("error", "warn", "info")}
        return {"issues": issues, "counts": counts}

    # ---------------------------------------------------------------- documento y páginas
    def _size(self, size: str, width: float, height: float, unit: str):
        if size:
            p = G.preset_info(size)
            if p is None:
                close = difflib.get_close_matches(size, [x[1] for x in G.PRESETS], n=5, cutoff=0.4)
                raise ToolError(f"No hay ningún tamaño «{size}»."
                                + (f" Parecidos: {_list(close)}." if close else "")
                                + " Todos: " + _list([x[1] for x in G.PRESETS], 40) + ".")
            return p[2], p[3], p[4], p[1]
        if not width or not height:
            raise ToolError("Da un tamaño («size», p. ej. «Instagram cuadrado») o width, height y unit.")
        return width, height, unit, ""

    def new(self, size: str = "", width: float = 0, height: float = 0, unit: str = "px", template: str = "",
            name: str = "", background: str = "") -> dict:
        if template and template not in G.TEMPLATES:
            close = difflib.get_close_matches(template, list(G.TEMPLATES), n=5, cutoff=0.4)
            raise ToolError(f"No hay ninguna plantilla «{template}»." + (f" Parecidas: {_list(close)}." if close else "")
                            + " Mira graphics.templates.list.")
        if template and not size and not width:
            size = G.TEMPLATE_SIZE[template]
        w, h, u, pname = self._size(size, width, height, unit)
        bg = _color(background, "background") if background else "#FFFFFF"
        d = G.new_design(w, h, u, name=name or template or pname or "Diseño sin título", bg=bg)
        if template:
            G.apply_template(d, template)
            if background:
                d["bg"] = bg
                G.sync_page(d)
        self.v.load_design(d)
        return {"document": doc_info(self.v.d, -1, self._uploads())}

    def resize(self, size: str = "", width: float = 0, height: float = 0, unit: str = "") -> dict:
        d = self.d
        w, h, u, _n = self._size(size, width, height, unit or d.get("unit", "px"))
        if u not in ("px", "mm"):
            raise ToolError("unit: px o mm.")
        nd = G.new_design(w, h, u)
        G.sync_page(d)
        G.reflow(d, nd["w"], nd["h"])
        d.update(unit=nd["unit"], dpi=nd["dpi"])
        for lbl, txt in (("size_lbl", G.size_label(d)), ("top_size", "· " + G.size_label(d))):
            w_ = self._opt(lbl)
            if w_ is not None:
                w_.setText(txt)
        if self._opt("canvas.set_page"):
            self.v.canvas.set_page()
        self._done(all_pages=True)
        return {"document": doc_info(d, -1, self._uploads())}

    def add_page(self, duplicate: bool = False) -> dict:
        d = self.d
        i = G.add_page(d, duplicate)
        if self._opt("canvas.set_page"):
            self.v.canvas.set_page()
        self._done(select=[])
        return {"page": i, "pages": len(d["pages"])}

    def go_page(self, page: int) -> dict:
        page = self._page(page)
        self._go(page)
        return {"page": page}

    def background(self, color: str, page: int = -1) -> dict:
        c = _color(color)
        page = self._page(page)
        self._go(page)
        self.d["bg"] = c
        G.sync_page(self.d)
        self._done(all_pages=True)
        return {"page": page, "background": c}

    # ---------------------------------------------------------------- crear
    def add_text(self, text: str, role: str = "body", x=None, y=None, w=None, max_h=None, font: str = "",
                 size=None, color: str = "", bold=None, italic=None, align: str = "", page: int = -1) -> dict:
        d = self.d
        if not text.strip():
            raise ToolError("text: está vacío.")
        kw = {}
        if font:
            kw["font"] = check_font(font)
        else:
            bf = (self.v.brand.get("title_font") if role == "title" else self.v.brand.get("body_font")) \
                if getattr(self.v, "brand", None) else ""
            if bf:
                kw["font"] = bf
        if color:
            kw["color"] = _color(color)
        else:
            kw["color"] = "#FFFFFF" if self._dark_bg() else "#05070F"
        if size is not None:
            if size <= 0:
                raise ToolError("size tiene que ser mayor que 0.")
            kw["size"] = in_len(d, size)
        for k, val in (("bold", bold), ("italic", italic)):
            if val is not None:
                kw[k] = bool(val)
        if align:
            kw["align"] = align
        self._page(page)
        el = G.text_el(d, text, role, **kw)
        if w is not None and w <= 0 or max_h is not None and max_h <= 0:
            raise ToolError("w y max_h tienen que ser mayores que 0.")
        if w is not None:
            el["w"] = in_len(d, w)
            el["x"] = (d["w"] - el["w"]) / 2
        if max_h is not None:
            el["fit_h"] = in_len(d, max_h)
        G.fit_text(el)
        if x is not None:
            el["x"] = in_len(d, x)
        if y is not None:
            el["y"] = in_len(d, y)
        return self._new(el, page)

    def _photo_path(self, source: str) -> tuple[str, str]:
        """Ruta de una foto de LIBRARY o de Subidos; nunca una ruta suelta."""
        s = (source or "").strip()
        if s.lower().startswith("subidos:"):
            name = s.split(":", 1)[1]
            for f in self.uploads()["uploads"]:
                if f["name"] == name:
                    up = self._uploads()
                    p = os.path.join(up, name)
                    if not os.path.exists(p):
                        p = next((x for x in self._links() if os.path.basename(x) == name), "")
                    return p, "subidos:" + name
            raise ToolError(f"No hay ninguna foto «{name}» en Subidos. Hay: "
                            + (_list([f["name"] for f in self.uploads()["uploads"]]) or "ninguna") + ".")
        if os.path.isabs(s) or "\\" in s or "/" in s:
            raise ToolError("Las fotos se ponen por su id de LIBRARY o de Subidos («subidos:<archivo>»), "
                            "no por una ruta.")
        from library import catalog as LC
        db = LC.default_path(self.v.cfg_dir)
        if not os.path.exists(db):
            raise ToolError("LIBRARY está vacía: no hay ninguna foto con ese id. Usa una de Subidos "
                            "(graphics.uploads.list).")
        from library import schema as LS
        cat = LC.Catalog(db, LS.Schema(self.v.cfg_dir), [])
        try:
            a = cat.asset(s)
        finally:
            cat.close()
        if not a:
            raise ToolError(f"No hay ningún activo «{s}» en LIBRARY.")
        p = a.get("path") or ""
        if not p.lower().endswith(IMAGE_EXT):
            raise ToolError(f"«{a.get('name') or s}» no es una foto ni una imagen.")
        if not os.path.exists(p):
            raise ToolError(f"«{a.get('name') or s}» ya no está en su sitio.")
        return p, s

    def add_photo(self, source: str, x=None, y=None, w=None, h=None, into: str = "", page: int = -1) -> dict:
        d = self.d
        path, sid = self._photo_path(source)
        try:
            import references_calco as RCA
            b, _it = RCA.find_reference(path, self.v.cfg_dir)
        except Exception:  # noqa: BLE001
            b = None
        if b is not None:
            raise ToolError("Esa imagen es una referencia «Solo referencia»: no se pone en el diseño. Si es tuya, "
                            "márcala como tuya en Referencias.")
        if into:
            pg, target = find(d, into)
            if target.get("type") != "image":
                raise ToolError(f"«{G.layer_name(target)}» no es un marco de foto.")
            self._editable(target)

            def put(el):
                el.update(path=path, source=sid, zoom=1.0, fx=0.5, fy=0.5)
                el.pop("orig", None)
                self._box(el, x, y, w, h)
            return self._edit(into, put)
        aspect = self._aspect(path)
        el = G.image_el(d, path, aspect, source=sid)
        if w is not None and h is None:
            h = w / aspect
        elif h is not None and w is None:
            w = h * aspect
        self._box(el, x, y, w, h)
        if x is None and w is not None:
            el["x"] = (d["w"] - el["w"]) / 2
        if y is None and h is not None:
            el["y"] = (d["h"] - el["h"]) / 2
        return self._new(el, page)

    def add_shape(self, shape: str, x=None, y=None, w=None, h=None, fill: str = "", stroke: str = "",
                  stroke_w=None, radius=None, page: int = -1) -> dict:
        d = self.d
        kw = {}
        if fill:
            kw["fill"] = _color(fill, "fill")
        if stroke:
            kw["stroke"] = _color(stroke, "stroke")
        if stroke_w is not None:
            kw["stroke_w"] = in_len(d, max(0.0, stroke_w))
        if radius is not None:
            kw["radius"] = in_len(d, max(0.0, radius))
        el = G.shape_el(d, shape, **kw)
        self._box(el, x, y, w, h)
        return self._new(el, page)

    def add_qr(self, text: str, x=None, y=None, size=None, color: str = "", background: str = "",
               page: int = -1) -> dict:
        d = self.d
        if not text.strip():
            raise ToolError("text: está vacío.")
        try:
            el = G.qr_el(d, text.strip(), _color(color) if color else "#05070F",
                         _color(background, "background") if background else "#FFFFFF")
        except ToolError:
            raise
        except Exception as ex:  # noqa: BLE001
            raise ToolError(f"No se pudo crear el código QR: {ex}") from ex
        el["qr"] = text.strip()
        if size is not None:
            if size <= 0:
                raise ToolError("size tiene que ser mayor que 0.")
            el["w"] = el["h"] = in_len(d, size)
        self._box(el, x, y)
        return self._new(el, page)

    # ---------------------------------------------------------------- cambiar por id
    def set_text(self, id: str, text: str) -> dict:
        def fn(el):
            if el.get("type") != "text":
                raise ToolError(f"«{G.layer_name(el)}» no es un texto.")
            if not text.strip():
                raise ToolError("text: está vacío (para quitarlo, bórralo tú).")
            el["text"] = text
            el.pop("runs", None)
            G.fit_text(el)
        return self._edit(id, fn)

    def set_box(self, id: str, x=None, y=None, w=None, h=None) -> dict:
        if x is None and y is None and w is None and h is None:
            raise ToolError("Da al menos uno de x, y, w, h.")
        return self._edit(id, lambda el: self._box(el, x, y, w, h))

    def set_rotation(self, id: str, degrees: float) -> dict:
        return self._edit(id, lambda el: el.update(rot=float(degrees) % 360.0))

    def set_order(self, id: str, to: str) -> dict:
        page, el = find(self.d, id)
        self._go(page)
        els = self.d["elements"]
        i = next(k for k, e in enumerate(els) if e["id"] == id)
        j = {"front": len(els) - 1, "back": 0, "forward": min(i + 1, len(els) - 1), "backward": max(i - 1, 0)}[to]
        els.insert(j, els.pop(i))
        self._done(select=[id])
        return {"id": id, "index": j, "count": len(els)}

    def set_color(self, id: str, color: str, part: str = "auto") -> dict:
        c = _color(color)

        def fn(el):
            t = el.get("type")
            key = part
            if part == "auto":
                key = {"text": "text", "shape": "stroke" if el.get("shape") == "line" else "fill",
                       "vector": "fill"}.get(t)
            if t == "text" and key == "text":
                el["color"] = c
                for r in el.get("runs") or []:
                    r.pop("color", None)
            elif t == "shape" and key in ("fill", "stroke"):
                el.pop("grad", None)
                el[key] = c
            elif t == "vector" and key == "fill":
                for sp in el.get("paths") or []:
                    G.set_path_fill(sp, c)
            else:
                raise ToolError(f"«{G.layer_name(el)}» ({t}) no tiene color de «{part}»: textos = text, formas = "
                                "fill o stroke, vectores y QR = fill.")
        return self._edit(id, fn)

    def set_font(self, id: str, font: str = "", size=None, bold=None, italic=None, upper=None,
                 line=None, spacing=None) -> dict:
        d = self.d
        if font:
            check_font(font)
        if size is not None and size <= 0:
            raise ToolError("size tiene que ser mayor que 0.")

        def fn(el):
            if el.get("type") != "text":
                raise ToolError(f"«{G.layer_name(el)}» no es un texto.")
            if font:
                el["font"] = font
                for r in el.get("runs") or []:
                    r.pop("font", None)
            if size is not None:
                el["size"] = in_len(d, size)
                el.pop("size_max", None)
            for k, val in (("bold", bold), ("italic", italic), ("upper", upper)):
                if val is not None:
                    el[k] = bool(val)
            if line is not None:
                el["line"] = float(line)
            if spacing is not None:
                el["spacing"] = float(spacing)
            G.fit_text(el)
        return self._edit(id, fn)

    def set_align(self, id: str, align: str) -> dict:
        def fn(el):
            if el.get("type") != "text":
                raise ToolError(f"«{G.layer_name(el)}» no es un texto: para colocarlo usa graphics.el.align.")
            el["align"] = align
        return self._edit(id, fn)

    def set_opacity(self, id: str, opacity: float) -> dict:
        return self._edit(id, lambda el: el.update(opacity=float(opacity)))

    def set_crop(self, id: str, zoom=None, fx=None, fy=None) -> dict:
        def fn(el):
            if el.get("type") != "image" or not el.get("path"):
                raise ToolError(f"«{G.layer_name(el)}» no es una foto.")
            for k, val in (("zoom", zoom), ("fx", fx), ("fy", fy)):
                if val is not None:
                    el[k] = float(val)
        return self._edit(id, fn)

    def set_text_fx(self, id: str, effect: str) -> dict:
        def fn(el):
            if el.get("type") != "text":
                raise ToolError(f"«{G.layer_name(el)}» no es un texto.")
            old = el.get("tfx") or {}
            el["tfx"] = None if effect == "none" else (dict(old) if old.get("type") == effect else {"type": effect})
        return self._edit(id, fn)

    def align(self, ids: str, how: str, to: str = "auto") -> dict:
        page, els = parse_ids(self.d, ids)
        for e in els:
            self._editable(e)
        if to == "page" and len(els) > 1:
            for e in els:
                G.align(self.d, [e], how)
        else:
            G.align(self.d, els, how)
        self._go(page)
        self._done(select=[e["id"] for e in els])
        return {"ids": [e["id"] for e in els], "elements": [el_info(self.d, e, page) for e in els]}

    def distribute(self, ids: str, axis: str) -> dict:
        page, els = parse_ids(self.d, ids, 3)
        for e in els:
            self._editable(e)
        G.distribute(els, axis)
        self._go(page)
        self._done(select=[e["id"] for e in els])
        return {"ids": [e["id"] for e in els], "elements": [el_info(self.d, e, page) for e in els]}

    def group(self, ids: str) -> dict:
        page, els = parse_ids(self.d, ids, 2)
        gid = G.new_id()
        for e in els:
            e["group"] = gid
        self._go(page)
        self._done(select=[e["id"] for e in els])
        return {"group": gid, "ids": [e["id"] for e in els]}

    def ungroup(self, id: str) -> dict:
        page, el = find(self.d, id)
        gid = el.get("group")
        if not gid:
            raise ToolError(f"«{G.layer_name(el)}» no está en ningún grupo.")
        ids = [e["id"] for e in self.d["pages"][page]["elements"] if e.get("group") == gid]
        for e in self.d["pages"][page]["elements"]:
            if e.get("group") == gid:
                e.pop("group", None)
        self._go(page)
        self._done(select=ids)
        return {"ids": ids}

    def select(self, ids: str = "") -> dict:
        if not ids.strip():
            sc = self._opt("canvas.sc")
            if sc is not None:
                sc.clearSelection()
            return {"ids": []}
        page, els = parse_ids(self.d, ids)
        self._go(page)
        self.v.rebuild(select=[e["id"] for e in els])
        return {"ids": [e["id"] for e in els]}

    # ---------------------------------------------------------------- marca y estilo
    def use_palette(self, index: int = -1, name: str = "") -> dict:
        pals = (getattr(self.v, "brand", None) or {}).get("palettes") or []
        if not pals:
            raise ToolError("La marca activa no tiene paletas: créalas en el panel Marca o usa graphics.style.apply.")
        if name:
            i = next((k for k, p in enumerate(pals) if p.get("name", "").lower() == name.lower()), None)
            if i is None:
                raise ToolError(f"No hay ninguna paleta «{name}». Hay: {_list(p.get('name', '') for p in pals)}.")
        else:
            i = 0 if index < 0 else index
            if i >= len(pals):
                raise ToolError(f"La paleta {i} no existe: hay {len(pals)} (de 0 a {len(pals) - 1}).")
        import graphics_magic as M
        pal = pals[i]
        G.sync_page(self.d)
        kit = self.v.brand
        M.restyle(self.d, M.style_from_palette(pal.get("name", ""), pal.get("colors", []),
                                               kit.get("title_font", ""), kit.get("body_font", "")))
        self._done(all_pages=True)
        return {"palette": pals[i].get("name", ""), "document": doc_info(self.d, -1, self._uploads())}

    def use_fonts(self) -> dict:
        v = self.v
        kit = getattr(v, "brand", None) or {}
        if not (kit.get("title_font") or kit.get("body_font")):
            raise ToolError("La marca activa no tiene fuentes: elígelas en el panel Marca.")
        import brand_core.kit as BK
        n = G.apply_brand(self.d, BK.active(v.cfg_dir) or kit)
        G.ensure_pages(self.d)
        self._done(all_pages=True)
        return {"changed": n, "title_font": kit.get("title_font", ""), "body_font": kit.get("body_font", "")}

    def style(self, name: str) -> dict:
        import graphics_magic as M
        G.sync_page(self.d)
        M.restyle(self.d, name)
        self._done(all_pages=True)
        return {"style": name, "document": doc_info(self.d, -1, self._uploads())}


def handlers(view) -> dict:
    """id de acción → función con los parámetros de su esquema (`actions.bind.call` los pasa con nombre). Entran en
    `GraphicsView.action_handlers`, con las demás acciones de Graphics."""
    t = Tools(view)
    return {
        "graphics.doc.read": t.read, "graphics.doc.selection": t.selection, "graphics.brand.read": t.brand,
        "graphics.templates.list": t.templates, "graphics.uploads.list": t.uploads,
        "graphics.page.thumbnail": t.thumbnail, "graphics.doc.check": t.check,
        "graphics.doc.new": t.new, "graphics.doc.resize": t.resize, "graphics.page.add": t.add_page,
        "graphics.page.go": t.go_page, "graphics.page.background": t.background,
        "graphics.el.add_text": t.add_text, "graphics.el.add_photo": t.add_photo,
        "graphics.el.add_shape": t.add_shape, "graphics.el.add_qr": t.add_qr,
        "graphics.el.set_text": t.set_text, "graphics.el.set_box": t.set_box,
        "graphics.el.set_rotation": t.set_rotation, "graphics.el.set_order": t.set_order,
        "graphics.el.set_color": t.set_color, "graphics.el.set_font": t.set_font,
        "graphics.el.set_align": t.set_align, "graphics.el.set_opacity": t.set_opacity,
        "graphics.el.set_crop": t.set_crop, "graphics.el.set_text_fx": t.set_text_fx,
        "graphics.el.align": t.align, "graphics.el.distribute": t.distribute,
        "graphics.el.group": t.group, "graphics.el.ungroup": t.ungroup, "graphics.el.select": t.select,
        "graphics.brand.use_palette": t.use_palette, "graphics.brand.use_fonts": t.use_fonts,
        "graphics.style.apply": t.style,
    }

