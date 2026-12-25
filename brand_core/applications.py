"""Aplicaciones de marca (BRAND STUDIO fase 3): papelería, redes e impresión como diseños **de Graphics**.

No hay un segundo editor: cada aplicación es un diseño de Graphics normal (`diseños\\<id>.json`) que se abre, edita y
exporta en Graphics. La marca guarda la lista en `b["applications"]`:
    {id, kind, name, support, target: {module: "graphics", path}, brand_revision, status, created}

Qué se enlaza con la marca (para poder ponerla al día después sin pisar lo hecho a mano):
- `d["brand"]` = `model.ref` (qué revisión y huellas se aplicaron) y `d["brand_applied"]` = la paleta y las fuentes
  que se usaron. Al actualizar, un color que sigue siendo el n.º i de la paleta aplicada pasa a ser el n.º i de la
  nueva; una fuente que sigue siendo la de títulos o la de texto pasa a la nueva. Lo cambiado a mano no se toca.
- Textos con dato de la marca: `el["brand"]` (name, tagline, contact…) y `el["brand_text"]` (lo que se escribió). Solo
  se reescriben si nadie los ha cambiado.
- Logotipos: `el["brand"] = "logo"`, `el["brand_logo"]` (id del logo) y `el["brand_bg"]` (fondo). Los .pfvector y SVG
  se pasan a PNG con transparencia en `marcas\\aplicaciones\\<marca>\\` (Graphics pinta imágenes).

Nada se actualiza solo: `state` avisa, `changes` dice qué cambiaría y `update_application` lo hace cuando se pide.
Una aplicación aprobada o publicada nunca se modifica: se crea una copia nueva en borrador y la aprobada queda igual.
"""
from __future__ import annotations

import copy
import os
import shutil
import time

import graphics_engine as G
from brand_core import color as C
from brand_core import model as BM
from brand_core import store as BS
from brand_core.apply import _rgb, apply_graphics, nearest_color

DARK, PAPER = "#15161B", "#FFFFFF"
FALLBACK_FONT = "Segoe UI"
STATUS = {"draft": "Borrador", "in_review": "En revisión", "approved": "Aprobada", "published": "Publicada",
          "archived": "Archivada"}
LOCKED = ("approved", "published")
STATE = {"current": "al día", "outdated": "la marca ha cambiado", "missing": "no se encuentra el archivo"}
AREAS = dict(BM.AREAS, texts="textos de la marca")
CONTACT = {"person": "Nombre", "role": "Cargo", "phone": "Teléfono", "email": "Correo", "web": "Web",
           "address": "Dirección", "social": "Redes sociales"}
GROUPS = ("Papelería", "Redes sociales", "Pantalla", "Impresión")


# ------------------------------------------------------------------ datos de la marca
def contact(b: dict) -> dict:
    """Datos de contacto de la marca (en `identity.contact`; solo texto)."""
    raw = (b.get("identity") or {}).get("contact")
    raw = raw if isinstance(raw, dict) else {}
    return {k: str(raw.get(k) or "").strip()[:300] for k in CONTACT}


def set_contact(b: dict, key: str, value: str) -> bool:
    """True si cambió."""
    if key not in CONTACT:
        raise KeyError(key)
    cur = contact(b)
    value = (value or "").strip()[:300]
    if cur[key] == value:
        return False
    cur[key] = value
    b.setdefault("identity", {})["contact"] = cur
    return True


def value(b: dict, key: str) -> str:
    """El texto que muestra un elemento con dato de la marca."""
    c = contact(b)
    if key == "name":
        return b.get("name", "")
    if key == "tagline":
        return (b.get("identity") or {}).get("tagline", "")
    if key == "contact":
        return "\n".join(x for x in (c["phone"], c["email"], c["web"], c["address"]) if x)
    if key == "contact_line":
        return "  ·  ".join(x for x in (c["phone"], c["email"], c["web"]) if x)
    if key == "footer":
        return "  ·  ".join(x for x in (b.get("name", ""), c["address"], c["web"]) if x)
    if key == "person_role":
        return c["role"]
    return c.get(key, "")


def _applied(b: dict) -> dict:
    fonts = BM.fonts_for(b)
    return {"palette": BM.palette(b), "fonts": {"title": fonts["title"] or FALLBACK_FONT,
                                                "body": fonts["body"] or fonts["title"] or FALLBACK_FONT}}


def _on(bg: str, ink: str) -> str:
    """Color de texto legible sobre `bg`."""
    return PAPER if C.luminance(bg) < 0.4 else ink


# ------------------------------------------------------------------ logotipos a PNG
def cache_dir(cfg: str, b: dict) -> str:
    p = os.path.join(BS.root(cfg), "aplicaciones", b["id"])
    os.makedirs(p, exist_ok=True)
    return p


def logo_png(cfg: str, b: dict, lg: dict | None, px: int = 1600) -> tuple[str, float] | None:
    """(ruta de imagen, proporción ancho/alto) del logotipo para Graphics. Las imágenes se usan tal cual; los
    .pfvector, SVG y diseños se pintan a PNG transparente (necesita Qt). None si no hay logo o no se puede."""
    if not lg:
        return None
    path = (lg.get("asset") or {}).get("path", "")
    if not path or not os.path.isfile(path):
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
        try:
            from PIL import Image
            with Image.open(path) as im:
                return path, im.width / max(1, im.height)
        except (OSError, ValueError):
            return None
    out = os.path.join(cache_dir(cfg, b), f"logo-{lg['id']}-{int(os.path.getmtime(path))}.png")
    if os.path.isfile(out):
        try:
            from PIL import Image
            with Image.open(out) as im:
                return out, im.width / max(1, im.height)
        except (OSError, ValueError):
            pass
    try:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QGuiApplication, QImage, QPainter

        import flow_render as FR
    except ImportError:
        return None
    if QGuiApplication.instance() is None:
        return None
    hit = FR.linked(path)
    if not hit:
        return None
    kind, obj, (x, y, w, h) = hit
    if w <= 0 or h <= 0:
        return None
    s = px / max(w, h)
    img = QImage(max(1, round(w * s)), max(1, round(h * s)), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(s, s)
    p.translate(-x, -y)
    if kind == "vector":
        import vector_render as VR
        VR.paint_document(p, obj)
    elif kind == "svg":
        obj.render(p, QRectF(x, y, w, h))
    else:
        G.paint_design(p, G.ensure_pages(obj), G.ImageCache())
    p.end()
    tmp = out + ".tmp.png"
    if not img.save(tmp, "PNG"):
        return None
    os.replace(tmp, out)
    return out, img.width() / max(1, img.height())


# ------------------------------------------------------------------ generadores
class _Ctx:
    """Lo común al generar una aplicación: tamaño, colores y fuentes de la marca y cómo marcar los elementos."""

    def __init__(self, cfg: str, b: dict, d: dict):
        self.cfg, self.b, self.d = cfg, b, d
        self.W, self.H = d["w"], d["h"]
        self.m = min(self.W, self.H)
        ap = _applied(b)
        pal = ap["palette"]
        self.primary = pal[0] if pal else DARK
        self.secondary = pal[1] if len(pal) > 1 else self.primary
        darks = [c for c in pal if C.luminance(c) < 0.025]     # casi negros
        self.ink = darks[0] if darks else DARK
        self.title_font, self.body_font = ap["fonts"]["title"], ap["fonts"]["body"]
        self.notes: list[str] = []

    def text(self, key: str, x, y, w, size, color, role="body", bold=False, align="left", upper=False,
             spacing=0.0, text: str | None = None, line=1.25) -> dict | None:
        """Texto con dato de la marca (`key`) o libre (`text`, key «free»). Sin dato no se crea."""
        t = value(self.b, key) if text is None else text
        if not t:
            return None
        el = G.text_el(self.d, t, role, x=x, y=y, w=w, size=round(size, 1), color=color, bold=bold, align=align,
                       upper=upper, spacing=spacing, line=line,
                       font=self.title_font if role == "title" else self.body_font)
        el["role"] = role
        el["name"] = key if text is None else "Texto"
        if text is None:
            el["brand"], el["brand_text"] = key, t
        self.d["elements"].append(el)
        return el

    def rect(self, x, y, w, h, fill, name="Forma", radius=0.0) -> dict:
        el = G.shape_el(self.d, "rect", x=x, y=y, w=w, h=h, fill=fill, stroke_w=0.0, radius=radius, name=name)
        self.d["elements"].append(el)
        return el

    def logo(self, x, y, w, h, background: str, align: str = "left") -> dict | None:
        lg = BM.logo_for(self.b, background)
        got = logo_png(self.cfg, self.b, lg)
        if not got:
            if "logo" not in " ".join(self.notes):
                self.notes.append("Sin logotipo: la marca no tiene uno que se pueda colocar (añádelo en Logotipos).")
            return None
        dark = C.norm_hex(background or "") and C.luminance(background) < 0.35
        if dark and lg["background"] not in ("dark", "color"):
            note = (f"Sobre el color {background} se ha puesto «{lg['asset'].get('name', 'el logotipo')}», que no está "
                    "marcado para fondos oscuros: revísalo o crea su variante en negativo (Logotipos).")
            if note not in self.notes:
                self.notes.append(note)
        path, aspect = got
        el = G.image_el(self.d, path, aspect, name="Logotipo")
        el.update(brand="logo", brand_logo=lg["id"], brand_bg=background, brand_align=align)
        _fit(el, x, y, w, h, aspect, align)
        self.d["elements"].append(el)
        return el


def _fit(el: dict, x, y, w, h, aspect: float, align: str) -> None:
    """Encaja (contain) una imagen de proporción `aspect` en la caja, alineada a la izquierda, centro o derecha."""
    if w / max(h, 1e-6) > aspect:
        nw, nh = h * aspect, h
    else:
        nw, nh = w, w / max(aspect, 1e-6)
    nx = x if align == "left" else x + w - nw if align == "right" else x + (w - nw) / 2
    el.update(x=float(nx), y=float(y + (h - nh) / 2), w=float(nw), h=float(nh), zoom=1.0, fx=0.5, fy=0.5)
    el["brand_box"] = [float(x), float(y), float(w), float(h)]


def _card(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = PAPER
    c.rect(W * 0.955, 0, W * 0.045, H, c.primary, "Franja")
    c.logo(W * 0.08, H * 0.1, W * 0.45, H * 0.26, PAPER)
    c.text("person", W * 0.08, H * 0.42, W * 0.8, H * 0.08, c.ink, "title", bold=True)
    c.text("person_role", W * 0.08, H * 0.53, W * 0.8, H * 0.05, c.secondary)
    c.text("contact", W * 0.08, H * 0.64, W * 0.8, H * 0.04, c.ink, line=1.1)
    # reverso
    G.sync_page(c.d)
    c.d["pages"].append({"bg": c.primary, "elements": []})
    c.d["page"] = 1
    G.ensure_pages(c.d)
    c.logo(W * 0.2, H * 0.22, W * 0.6, H * 0.38, c.primary, "center")
    c.text("tagline", W * 0.1, H * 0.7, W * 0.8, H * 0.06, _on(c.primary, c.ink), align="center")
    G.sync_page(c.d)
    c.d["page"] = 0
    G.ensure_pages(c.d)


def _letter(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = PAPER
    c.logo(W * 0.09, H * 0.045, W * 0.32, H * 0.065, PAPER)
    c.text("contact", W * 0.55, H * 0.045, W * 0.36, H * 0.0105, c.ink, align="right", line=1.35)
    c.rect(W * 0.09, H * 0.13, W * 0.82, max(3.0, H * 0.0012), c.primary, "Línea")
    c.rect(W * 0.09, H * 0.935, W * 0.82, max(2.0, H * 0.0008), c.secondary, "Línea")
    c.text("footer", W * 0.09, H * 0.945, W * 0.82, H * 0.0095, c.ink, align="center")


def _envelope(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = PAPER
    c.logo(W * 0.05, H * 0.08, W * 0.3, H * 0.2, PAPER)
    c.text("address", W * 0.05, H * 0.33, W * 0.4, H * 0.045, c.ink, line=1.3)
    c.rect(0, H * 0.95, W, H * 0.05, c.primary, "Franja")


def _signature(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = PAPER
    c.logo(W * 0.03, H * 0.15, W * 0.3, H * 0.7, PAPER, "center")
    c.rect(W * 0.36, H * 0.15, max(2.0, W * 0.004), H * 0.7, c.primary, "Separador")
    c.text("person", W * 0.4, H * 0.14, W * 0.58, H * 0.13, c.ink, "title", bold=True)
    c.text("person_role", W * 0.4, H * 0.33, W * 0.58, H * 0.09, c.secondary)
    c.text("contact_line", W * 0.4, H * 0.52, W * 0.58, H * 0.08, c.ink)
    c.text("social", W * 0.4, H * 0.68, W * 0.58, H * 0.08, c.ink)


def _social(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = c.primary
    fg = _on(c.primary, c.ink)
    c.logo(W * 0.3, H * 0.08, W * 0.4, H * 0.12, c.primary, "center")
    c.text("", W * 0.1, H * 0.36, W * 0.8, c.m * 0.09, fg, "title", bold=True, align="center",
           text="Tu mensaje aquí")
    c.text("tagline", W * 0.1, H * 0.58, W * 0.8, c.m * 0.045, fg, align="center")
    c.rect(W * 0.42, H * 0.86, W * 0.16, max(4.0, H * 0.004), c.secondary, "Línea")
    c.text("web", W * 0.1, H * 0.89, W * 0.8, c.m * 0.035, fg, align="center")


def _banner(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = c.primary
    fg = _on(c.primary, c.ink)
    c.logo(W * 0.06, H * 0.25, W * 0.3, H * 0.5, c.primary)
    c.text("tagline", W * 0.42, H * 0.34, W * 0.52, H * 0.12, fg, "title", bold=True, align="right")
    c.text("web", W * 0.42, H * 0.58, W * 0.52, H * 0.07, fg, align="right")


def _poster(c: _Ctx) -> None:
    W, H = c.W, c.H
    c.d["bg"] = PAPER
    c.rect(0, 0, W, H * 0.62, c.primary, "Bloque")
    fg = _on(c.primary, c.ink)
    c.text("", W * 0.08, H * 0.2, W * 0.84, W * 0.1, fg, "title", bold=True, text="Título del cartel")
    c.text("tagline", W * 0.08, H * 0.42, W * 0.84, W * 0.04, fg)
    c.logo(W * 0.08, H * 0.8, W * 0.36, H * 0.1, PAPER)
    c.text("contact", W * 0.52, H * 0.8, W * 0.4, W * 0.022, c.ink, align="right", line=1.35)


# id: (nombre, grupo, soporte, tamaño = preset de Graphics o (ancho, alto, unidad), generador)
KINDS = {
    "business_card": ("Tarjeta de visita", "Papelería", "print", "Tarjeta de visita", _card),
    "letterhead": ("Papel de carta A4", "Papelería", "print", "A4 vertical", _letter),
    "envelope": ("Sobre DL", "Papelería", "print", (220, 110, "mm"), _envelope),
    "email_signature": ("Firma de correo", "Pantalla", "digital", (600, 180, "px"), _signature),
    "social_square": ("Publicación cuadrada", "Redes sociales", "social", "Instagram cuadrado", _social),
    "social_portrait": ("Publicación vertical 4:5", "Redes sociales", "social", "Instagram vertical 4:5", _social),
    "social_story": ("Historia / Reel", "Redes sociales", "social", "Story / Reel", _social),
    "linkedin_banner": ("Banner de LinkedIn", "Redes sociales", "social", "Banner de LinkedIn", _banner),
    "facebook_cover": ("Portada de Facebook", "Redes sociales", "social", "Portada de Facebook", _banner),
    "poster": ("Cartel A3", "Impresión", "print", "Póster A3", _poster),
}
TEMPLATE = "template"


def templates() -> list[tuple[str, str]]:
    """(grupo, nombre) de las plantillas de Graphics, para crearlas «con la marca»."""
    try:
        import graphics_templates as GT
        GT.register()
    except ImportError:
        pass
    return sorted(((G.TEMPLATE_GROUP.get(n, "Otras"), n) for n in G.TEMPLATES), key=lambda t: (t[0], t[1]))


def kind_name(kind: str, template: str = "") -> str:
    if kind == TEMPLATE:
        return f"Plantilla «{template}»" if template else "Plantilla de Graphics"
    return KINDS[kind][0] if kind in KINDS else kind


# ------------------------------------------------------------------ crear
def build(cfg: str, b: dict, kind: str, template: str = "", name: str = "") -> dict:
    """Diseño de Graphics nuevo con la marca (sin guardar)."""
    if kind == TEMPLATE:
        templates()
        if template not in G.TEMPLATES:
            raise KeyError(template)
        d = G.design_from_preset(G.TEMPLATE_SIZE.get(template, "Instagram cuadrado"))
        G.apply_template(d, template)
        apply_graphics(d, b, recolor=True)
    elif kind in KINDS:
        _n, _g, _s, size, fn = KINDS[kind]
        d = G.design_from_preset(size) if isinstance(size, str) else G.new_design(*size)
        ctx = _Ctx(cfg, b, d)
        fn(ctx)
        notes = ctx.notes
        G.sync_page(d)
    else:
        raise KeyError(kind)
    if kind == TEMPLATE:
        notes = []
    d["name"] = name or f"{b['name']} · {kind_name(kind, template)}"
    d["brand"] = BM.ref(b)
    d["brand_applied"] = _applied(b)
    d["brand_application"] = {"kind": kind, "template": template, "notes": notes}
    return d


def entries(b: dict) -> list[dict]:
    return [g for g in b.get("applications") or [] if isinstance(g, dict) and g.get("id")]


def superseded(b: dict) -> set[str]:
    """Las aprobadas que ya tienen una copia puesta al día: siguen como se aprobaron y no piden nada."""
    return {g["replaces"] for g in entries(b) if g.get("replaces")}


def entry(b: dict, aid: str) -> dict | None:
    return next((g for g in entries(b) if g["id"] == aid), None)


def create(cfg: str, b: dict, kind: str, template: str = "", name: str = "") -> dict:
    """Crea el diseño en Graphics y lo apunta en la marca (hay que guardar la marca). Devuelve la entrada."""
    d = build(cfg, b, kind, template, name)
    path = G.save(d, G.designs_dir(cfg))
    g = {"id": BM.new_id("ap"), "kind": kind, "template": template, "name": d["name"],
         "support": KINDS[kind][2] if kind in KINDS else "", "target": {"module": "graphics", "path": path},
         "brand_revision": b.get("revision", 1), "status": "draft", "created": time.time(),
         "notes": d["brand_application"]["notes"]}
    b.setdefault("applications", []).append(g)
    return g


def load_design(g: dict) -> dict | None:
    path = (g.get("target") or {}).get("path", "")
    try:
        return G.load(path) if path and os.path.isfile(path) else None
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ estado y puesta al día
def _texts_changed(d: dict, b: dict) -> list[dict]:
    out = []
    for pg in d.get("pages") or []:
        for el in pg.get("elements") or []:
            key = el.get("brand")
            if key and key != "logo" and el.get("text") == el.get("brand_text") and value(b, key) != el.get("text"):
                out.append(el)
    return out


def outdated(d: dict, b: dict) -> list[str]:
    """Partes (colors, fonts, logos, texts) que cambiaron desde que el diseño tomó la marca."""
    areas = BM.stale(d.get("brand"), b)
    if (d.get("brand") or {}).get("id") == b["id"] and _texts_changed(d, b):
        areas.append("texts")
    return areas


def state(g: dict, b: dict) -> tuple[str, list[str]]:
    d = load_design(g)
    if d is None:
        return "missing", []
    areas = outdated(d, b)
    return ("outdated" if areas else "current"), areas


def _map_color(v, old: list[str], new: list[str]):
    if not isinstance(v, str) or not _rgb(v) or not new:
        return v
    key = v[:7].upper()
    olds = [c[:7].upper() for c in old]
    if key not in olds:
        return v              # no venía de la marca (o lo cambiaron a mano): se queda
    i = olds.index(key)
    c = new[i] if i < len(new) else nearest_color(v[:7], new)
    alpha = v.lstrip("#")[6:8]
    return c[:7] + alpha if alpha and alpha.upper() != "FF" else c[:7]


def reapply(cfg: str, d: dict, b: dict) -> dict:
    """Pone el diseño al día con la marca sin tocar lo cambiado a mano. Devuelve {colors, fonts, texts, logos}."""
    rep = {"colors": 0, "fonts": 0, "texts": 0, "logos": 0}
    old = d.get("brand_applied") or {"palette": [], "fonts": {}}
    new = _applied(b)
    G.sync_page(d)

    def col(obj, k):
        v = obj.get(k)
        nv = _map_color(v, old.get("palette") or [], new["palette"])
        if nv != v:
            obj[k] = nv
            rep["colors"] += 1
    for pg in d["pages"]:
        col(pg, "bg")
        for el in pg["elements"]:
            for k in ("color", "fill", "stroke"):
                col(el, k)
            if el.get("type") == "text":
                f = el.get("font")
                of = old.get("fonts") or {}
                nf = (new["fonts"]["title"] if f and f == of.get("title")
                      else new["fonts"]["body"] if f and f == of.get("body") else f)
                if nf != f:
                    el["font"] = nf
                    rep["fonts"] += 1
                key = el.get("brand")
                if key and el.get("text") == el.get("brand_text") and value(b, key) != el["text"]:
                    t = value(b, key)
                    el["text"] = el["brand_text"] = t
                    el["hidden"] = not t
                    rep["texts"] += 1
                if nf != f or el.get("brand"):
                    G.fit_text(el)
            elif el.get("brand") == "logo":
                lg = next((x for x in b.get("logos") or [] if x["id"] == el.get("brand_logo")), None)
                lg = lg or BM.logo_for(b, el.get("brand_bg", "any"))
                got = logo_png(cfg, b, lg)
                if got and (got[0] != el.get("path") or lg["id"] != el.get("brand_logo")):
                    box = el.get("brand_box") or [el["x"], el["y"], el["w"], el["h"]]
                    el["path"], el["brand_logo"] = got[0], lg["id"]
                    _fit(el, *box, got[1], el.get("brand_align", "left"))
                    rep["logos"] += 1
    d["bg"] = d["pages"][d.get("page", 0)]["bg"]
    G.ensure_pages(d)
    d["brand"] = BM.ref(b)
    d["brand_applied"] = new
    return rep


def changes(cfg: str, g: dict, b: dict) -> list[str]:
    """Qué cambiaría al actualizar (sin tocar nada)."""
    d = load_design(g)
    if d is None:
        return ["No se encuentra el diseño: no se puede actualizar."]
    areas = outdated(d, b)
    if not areas:
        return []
    out = [f"Ha cambiado: {', '.join(AREAS[a] for a in areas)}."]
    test = copy.deepcopy(d)
    rep = reapply(cfg, test, b)
    bits = [f"{rep[k]} {n if rep[k] == 1 else m}" for k, n, m in (
        ("colors", "color", "colores"), ("fonts", "fuente", "fuentes"), ("texts", "texto", "textos"),
        ("logos", "logotipo", "logotipos")) if rep[k]]
    out.append(("Se cambiaría " if sum(rep.values()) == 1 else "Se cambiarían ") + ", ".join(bits) + "." if bits else
               "Nada de lo que hay en el diseño viene ya de esa parte de la marca (se cambió a mano).")
    if g.get("status") in LOCKED:
        out.append("Está aprobada: se creará una copia nueva en borrador y la aprobada no se toca.")
    return out


def update_application(cfg: str, g: dict, b: dict) -> tuple[dict, dict]:
    """Actualiza una aplicación (cuando se pide). Aprobada o publicada → copia nueva en borrador (entrada nueva en
    la marca); si no, copia de seguridad en `marcas\\aplicaciones\\<marca>\\copias` y se actualiza en su sitio.
    Devuelve (entrada, informe). Hay que guardar la marca después."""
    d = load_design(g)
    if d is None:
        raise FileNotFoundError((g.get("target") or {}).get("path", ""))
    path = g["target"]["path"]
    if g.get("status") in LOCKED:
        d["id"] = G.new_id()
        d["name"] = f"{d.get('name') or g.get('name', 'Aplicación')} (revisión {b.get('revision', 1)})"
        rep = reapply(cfg, d, b)
        new_path = G.save(d, os.path.dirname(path) or G.designs_dir(cfg))
        ng = dict(copy.deepcopy(g), id=BM.new_id("ap"), name=d["name"], status="draft", created=time.time(),
                  target={"module": "graphics", "path": new_path}, brand_revision=b.get("revision", 1),
                  replaces=g["id"])
        b.setdefault("applications", []).append(ng)
        return ng, rep
    bak = os.path.join(cache_dir(cfg, b), "copias")
    os.makedirs(bak, exist_ok=True)
    shutil.copyfile(path, os.path.join(bak, f"{d['id']}-{time.strftime('%Y%m%d-%H%M%S')}.json"))
    rep = reapply(cfg, d, b)
    G.save(d, os.path.dirname(path))
    g["brand_revision"] = b.get("revision", 1)
    return g, rep


def remove(b: dict, aid: str) -> bool:
    """Quita la aplicación de la lista de la marca. El diseño no se borra."""
    n = len(b.get("applications") or [])
    b["applications"] = [g for g in b.get("applications") or [] if g.get("id") != aid]
    return len(b["applications"]) != n
