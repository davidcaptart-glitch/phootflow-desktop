"""Manual de marca (BRAND STUDIO fase 2): la marca → un documento de Flow (.pfflow) con secciones.

No hay un segundo motor de documentos: el manual es un documento multipágina de Flow como cualquier otro (se abre,
edita, presenta y exporta en Flow; PDF con `production.export_print_pdf` y su preflight).

Cómo se enlazan los datos:
- Cada página generada lleva `pg["brand_section"]` (id de la sección) y `pg["brand_page"]` (n.º dentro de ella).
- Cada elemento generado lleva `el["bg_key"]` (qué dato de la marca muestra, p. ej. «colors.<id>.swatch») y
  `el["bg_sig"]` (huella de cómo se generó). Si alguien lo cambia a mano, su huella ya no coincide.
- Regenerar (`update`) sustituye los elementos generados que nadie tocó, **conserva** los editados a mano y lo
  añadido a mano (elementos sin `bg_key`, páginas sin `brand_section`) y añade o quita páginas según la marca.
- `changes` dice qué secciones cambiarían, sin tocar nada.
- `update_manual` guarda antes una versión con nombre del documento (flow_store) y deja el manual en borrador: un
  manual aprobado nunca se sobrescribe sin dejar su versión aprobada guardada.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

import graphics_engine as G
from brand_core import color as C
from brand_core import model as BM
from textos import coma

PRESET = "Manual A4"
DARK, MUTED, LINE, BAD = "#1A1A1F", "#6B7080", "#D9DBE1", "#D92D3A"
NOTE_COLOR = ("Los colores de la pantalla y los del papel no coinciden: para imprenta usa el CMYK calculado con el "
              "perfil ICC de tu imprenta y pide una prueba impresa. Un CMYK «aprox.» es solo orientativo.")


def _pt(doc: dict, pt: float) -> float:
    return pt * float(doc.get("dpi", G.PRINT_DPI)) / 72.0


def _sig(el: dict) -> str:
    d = {k: v for k, v in el.items() if k not in ("id", "bg_key", "bg_sig")}
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def edited(el: dict) -> bool:
    """Un elemento generado que alguien ha cambiado a mano."""
    return bool(el.get("bg_key")) and el.get("bg_sig") != _sig(el)


# ------------------------------------------------------------------ maquetación de una sección
class _Pages:
    """Páginas de una sección: título arriba, cursor vertical y salto de página cuando no cabe."""

    def __init__(self, doc: dict, b: dict, sid: str, title: str):
        self.doc, self.b, self.sid, self.title = doc, b, sid, title
        self.fonts = BM.fonts_for(b)
        self.accent = (BM.palette(b) or ["#F50D8A"])[0]
        self.pages: list[dict] = []
        self.W, self.H = float(doc["w"]), float(doc["h"])
        ml, mt, mr, mb = doc["layout"]["margins"]
        self.x0, self.y0, self.x1, self.y1 = ml, mt, self.W - mr, self.H - mb - _pt(doc, 24)
        self.y = self.y0
        self.new_page()

    @property
    def cw(self) -> float:
        return self.x1 - self.x0

    def new_page(self) -> dict:
        pg = {"id": BM.new_id("p"), "name": self.title, "master": (self.doc["masters"][0]["id"]
                                                                  if self.doc["masters"] else None),
              "bg": "#FFFFFF", "elements": [], "notes": "", "section": self.title,
              "brand_section": self.sid, "brand_page": len(self.pages)}
        self.pages.append(pg)
        self.y = self.y0
        self.text(f"{self.title}", "title", size=26, key=f"{self.sid}.title.{len(self.pages)}",
                  bold=True, color=DARK)
        self.rule()
        return pg

    def add(self, el: dict, key: str) -> dict:
        el["bg_key"] = key
        el["bg_sig"] = _sig(el)
        self.pages[-1]["elements"].append(el)
        return el

    def _view(self) -> dict:
        return {"w": self.W, "h": self.H}

    def text_el(self, text: str, role: str = "body", size: float = 10.0, x: float | None = None,
                w: float | None = None, y: float | None = None, **kw) -> dict:
        font = kw.pop("font", None) or (self.fonts["title"] if role in ("title", "subtitle") else self.fonts["body"])
        el = G.text_el(self._view(), text, role, x=self.x0 if x is None else x, y=self.y if y is None else y,
                       w=self.cw if w is None else w, size=round(_pt(self.doc, size), 1), font=font or "Segoe UI",
                       align=kw.pop("align", "left"), color=kw.pop("color", DARK), bold=kw.pop("bold", False),
                       line=kw.pop("line", 1.3), **kw)
        el["role"] = role
        return el

    def fits(self, h: float) -> bool:
        return self.y + h <= self.y1

    def text(self, text: str, role: str = "body", size: float = 10.0, key: str = "", gap: float = 6.0,
             **kw) -> dict | None:
        if not text:
            return None
        el = self.text_el(text, role, size, **kw)
        if not self.fits(el["h"]) and self.y > self.y0 + _pt(self.doc, 60):
            self.new_page()
            el["y"] = self.y
        self.add(el, key)
        self.y += el["h"] + _pt(self.doc, gap)
        return el

    def rule(self, key: str = "") -> None:
        self.add(G.base_el("shape", self.x0, self.y, self.cw, _pt(self.doc, 1.2), shape="rect", fill=self.accent,
                           stroke=self.accent, stroke_w=0.0, radius=0.0), key or f"{self.sid}.rule.{len(self.pages)}")
        self.y += _pt(self.doc, 14)

    def rect(self, x, y, w, h, fill: str, key: str, stroke: str = "", stroke_w: float = 0.0) -> dict:
        return self.add(G.base_el("shape", x, y, w, h, shape="rect", fill=fill, stroke=stroke or fill,
                                  stroke_w=stroke_w, radius=0.0), key)

    def space(self, pt: float) -> None:
        self.y += _pt(self.doc, pt)

    def need(self, h: float) -> None:
        if not self.fits(h):
            self.new_page()


# ------------------------------------------------------------------ logotipos dentro del documento
def _aspect(rec: dict) -> float:
    path = rec.get("path", "")
    try:
        if os.path.splitext(path)[1].lower() in (".pfvector", ".svg", ".json"):
            import flow_render as FR
            hit = FR.linked(path)
            if hit:
                return max(0.05, hit[2][2] / max(hit[2][3], 1e-6))
        else:
            from PIL import Image
            with Image.open(path) as im:
                return im.width / max(1, im.height)
    except Exception:  # noqa: BLE001 — un logotipo ilegible se pinta como «falta»
        pass
    return 1.6


def _logo(P: _Pages, lg: dict, x: float, y: float, w: float, h: float, key: str, **kw) -> dict | None:
    """El logotipo encajado (contain) en la caja. Va al documento por referencia, como cualquier recurso de Flow."""
    import flow_assets as FA
    rec = lg["asset"]
    if not rec.get("path"):
        return None
    FA.place(P.doc, rec)
    a = _aspect(rec)
    bw, bh = (w, w / a) if w / a <= h else (h * a, h)
    bw, bh = kw.pop("size", (bw, bh))
    raster = rec.get("kind") in ("photo", "image")
    el = G.base_el("image", x + (w - bw) / 2, y + (h - bh) / 2, bw, bh, path=rec["path"] if raster else "",
                   zoom=1.0, fx=0.5, fy=0.5, radius=0.0, bw=False, asset=rec["id"],
                   name=rec.get("name", "Logotipo"))
    el.update(kw)
    return P.add(el, key)


def _bg_for(b: dict, background: str) -> str:
    pal = BM.palette(b)
    return {"dark": "#14151A", "color": pal[0] if pal else "#F50D8A"}.get(background, "#FFFFFF")


# ------------------------------------------------------------------ secciones
def _cover(P: _Pages) -> None:
    b, doc = P.b, P.doc
    pg = P.pages[-1]
    pg["elements"].clear()
    pal = BM.palette(b)
    bgc = pal[0] if pal else "#14151A"
    pg["bg"] = "#FFFFFF"
    P.rect(0, 0, P.W, P.H * 0.62, bgc, "cover.band")
    lg = BM.logo_for(b, "color") or BM.logo_for(b, "dark") or BM.logo_for(b)
    if lg:
        _logo(P, lg, P.x0, P.H * 0.16, P.cw, P.H * 0.30, "cover.logo")
    P.y = P.H * 0.67
    P.text(b["name"], "title", 40, "cover.name", bold=True)
    P.text(b["identity"].get("tagline", ""), "subtitle", 16, "cover.tagline", color=MUTED)
    P.y = P.y1 - _pt(doc, 40)
    P.text(f"Manual de marca · revisión {b.get('revision', 1)} · {time.strftime('%m/%Y')}", "body", 9,
           "cover.meta", color=MUTED)


def _index(P: _Pages) -> None:
    P.text("(se completa al generar)", "body", 11, "index.list")


def _intro(P: _Pages) -> None:
    i = P.b["identity"]
    if i.get("tagline"):
        P.text(i["tagline"], "subtitle", 18, "intro.tagline", color=P.accent)
    for k, t in (("description", "Quiénes somos"), ("story", "Historia y concepto")):
        if i.get(k):
            P.text(t, "subtitle", 13, f"intro.{k}.h", bold=True)
            P.text(i[k], "body", 10.5, f"intro.{k}", gap=14)


def _purpose(P: _Pages) -> None:
    i = P.b["identity"]
    for k, t in (("mission", "Misión"), ("vision", "Visión")):
        if i.get(k):
            P.text(t, "subtitle", 13, f"purpose.{k}.h", bold=True)
            P.text(i[k], "body", 10.5, f"purpose.{k}", gap=14)
    if i.get("values"):
        P.text("Valores", "subtitle", 13, "purpose.values.h", bold=True)
        P.text("\n".join("• " + v for v in i["values"]), "body", 10.5, "purpose.values", gap=14)


def _voice(P: _Pages) -> None:
    i, v = P.b["identity"], P.b["voice"]
    if i.get("personality"):
        P.text("Personalidad", "subtitle", 13, "voice.personality.h", bold=True)
        P.text("  ·  ".join(i["personality"]), "body", 11, "voice.personality", gap=14)
    if v.get("tone"):
        P.text("Tono", "subtitle", 13, "voice.tone.h", bold=True)
        P.text(v["tone"], "body", 10.5, "voice.tone", gap=14)
    for k, t in (("messages", "Mensajes principales"), ("terms", "Terminología"), ("prefer", "Decimos"),
                 ("avoid", "Evitamos")):
        if v.get(k):
            P.text(t, "subtitle", 13, f"voice.{k}.h", bold=True)
            P.text("\n".join("• " + x for x in v[k]), "body", 10.5, f"voice.{k}", gap=14)
    if v.get("boilerplate"):
        P.text("Texto corporativo", "subtitle", 13, "voice.boilerplate.h", bold=True)
        P.text(v["boilerplate"], "body", 10, "voice.boilerplate", gap=14, italic=True)


def _logo_main(P: _Pages) -> None:
    lg = BM.logos_by_variant(P.b, "principal")[0] if BM.logos_by_variant(P.b, "principal") else P.b["logos"][0]
    h = P.cw * 0.6
    P.rect(P.x0, P.y, P.cw, h, _bg_for(P.b, lg["background"]), "logo.bg", stroke=LINE, stroke_w=_pt(P.doc, 0.7))
    _logo(P, lg, P.x0 + P.cw * 0.12, P.y + h * 0.12, P.cw * 0.76, h * 0.76, "logo.main")
    P.y += h + _pt(P.doc, 14)
    P.text(f"{lg['asset'].get('name', '')} · {BM.LOGO_VARIANTS[lg['variant']]} · {BM.BACKGROUNDS[lg['background']]}",
           "body", 9, "logo.caption", color=MUTED)
    if lg.get("notes"):
        P.text(lg["notes"], "body", 10.5, "logo.notes")


def _variants(P: _Pages) -> None:
    cols, gap = 2, _pt(P.doc, 14)
    cw = (P.cw - gap) / cols
    ch = cw * 0.62
    for n, lg in enumerate(P.b["logos"]):
        if n % cols == 0:
            P.need(ch + _pt(P.doc, 40))
            row_y = P.y
        x = P.x0 + (n % cols) * (cw + gap)
        k = f"variants.{lg['id']}"
        P.rect(x, row_y, cw, ch, _bg_for(P.b, lg["background"]), k + ".bg", stroke=LINE, stroke_w=_pt(P.doc, 0.7))
        _logo(P, lg, x + cw * 0.1, row_y + ch * 0.1, cw * 0.8, ch * 0.8, k + ".logo")
        cap = P.text_el(f"{BM.LOGO_VARIANTS[lg['variant']]} · {BM.BACKGROUNDS[lg['background']]}", "body", 9,
                        x=x, w=cw, y=row_y + ch + _pt(P.doc, 4), color=MUTED)
        P.add(cap, k + ".caption")
        if n % cols == cols - 1 or n == len(P.b["logos"]) - 1:
            P.y = row_y + ch + _pt(P.doc, 30)


def _protection(P: _Pages) -> None:
    for lg in P.b["logos"]:
        cs, mn = lg["clear_space"], lg["min"]
        if not (cs.get("value") or mn.get("mm") or mn.get("px")):
            continue
        k = f"protection.{lg['id']}"
        box = P.cw * 0.42
        P.need(box + _pt(P.doc, 70))
        top = P.y
        a = _aspect(lg["asset"])
        lw = box * 0.6
        lh = lw / a
        pad = {"pct": min(lw, lh) * cs["value"] / 100.0, "mm": _pt(P.doc, cs["value"] * 72 / 25.4),
               "x": lh * 0.25 * cs["value"]}.get(cs.get("unit"), 0.0)
        ox, oy = P.x0 + (box - lw) / 2, top + (box - lh) / 2
        if pad:
            P.rect(ox - pad, oy - pad, lw + 2 * pad, lh + 2 * pad, P.accent + "18", k + ".zone", stroke=P.accent,
                   stroke_w=_pt(P.doc, 0.8))
        _logo(P, lg, ox, oy, lw, lh, k + ".logo")
        lines = [f"{lg['asset'].get('name', '')} ({BM.LOGO_VARIANTS[lg['variant']]})"]
        if cs.get("value"):
            lines.append(f"Área de protección: {coma(cs['value']):g} {BM.CLEAR_UNITS[cs['unit']]} alrededor, sin textos "
                         "ni otros elementos.")
        if mn.get("mm"):
            lines.append(f"Tamaño mínimo impreso: {coma(mn['mm']):g} mm de ancho.")
        if mn.get("px"):
            lines.append(f"Tamaño mínimo en pantalla: {coma(mn['px']):g} px de ancho.")
        P.add(P.text_el("\n".join(lines), "body", 10, x=P.x0 + box + _pt(P.doc, 16),
                        w=P.cw - box - _pt(P.doc, 16), y=top), k + ".text")
        P.y = top + box + _pt(P.doc, 24)


MISUSES = (("stretch", "✗ No deformar el logotipo"), ("rotate", "✗ No girarlo"),
           ("contrast", "✗ No ponerlo sin contraste suficiente"), ("small", "✗ No usarlo por debajo del mínimo"),
           ("crowd", "✗ No invadir su área de protección"), ("recolor", "✗ No cambiar sus colores ni añadir efectos"))


def _misuse(P: _Pages) -> None:
    lg = (BM.logos_by_variant(P.b, "principal") or P.b["logos"])[0]
    pal = BM.palette(P.b)
    cols, gap = 3, _pt(P.doc, 12)
    cw = (P.cw - 2 * gap) / cols
    ch = cw * 0.8
    for n, (kind, label) in enumerate(MISUSES):
        if n % cols == 0:
            P.need(ch + _pt(P.doc, 46))
            row_y = P.y
        x = P.x0 + (n % cols) * (cw + gap)
        k = f"misuse.{kind}"
        bg = {"contrast": C.tint(pal[0], 70) if pal else "#C8C8C8"}.get(kind, "#FFFFFF")
        P.rect(x, row_y, cw, ch, bg, k + ".bg", stroke=LINE, stroke_w=_pt(P.doc, 0.7))
        ix, iy, iw, ih = x + cw * 0.15, row_y + ch * 0.2, cw * 0.7, ch * 0.6
        a = _aspect(lg["asset"])
        lw, lh = (iw, iw / a) if iw / a <= ih else (ih * a, ih)
        extra: dict = {}
        if kind == "stretch":
            extra["size"] = (lw, lh * 0.55)
        elif kind == "rotate":
            extra["rot"] = 18.0
        elif kind == "small":
            extra["size"] = (lw * 0.18, lh * 0.18)
        elif kind == "recolor":
            extra["opacity"] = 0.45
        _logo(P, lg, ix, iy, iw, ih, k + ".logo", **extra)
        if kind == "crowd":
            P.add(P.text_el("TEXTO PEGADO", "body", 8, x=x + cw * 0.18, w=cw * 0.64, y=iy + ih * 0.42,
                            bold=True, color=DARK, align="center"), k + ".crowd")
        P.add(P.text_el("✗", "title", 16, x=x + cw - _pt(P.doc, 22), w=_pt(P.doc, 18),
                        y=row_y + _pt(P.doc, 4), color=BAD, bold=True), k + ".mark")
        P.add(P.text_el(label, "body", 8.5, x=x, w=cw, y=row_y + ch + _pt(P.doc, 4), color=BAD), k + ".label")
        if n % cols == cols - 1 or n == len(MISUSES) - 1:
            P.y = row_y + ch + _pt(P.doc, 32)


def _color_lines(c: dict) -> str:
    d = C.describe(c["hex"])
    out = [f"{BM.COLOR_ROLES[c['role']]}", f"HEX {c['hex']}", f"RGB {d['rgb'][0]} {d['rgb'][1]} {d['rgb'][2]}"]
    out.append(C.cmyk_label(c["cmyk"]) if c.get("cmyk") else "CMYK: sin definir")
    for r in c.get("refs") or []:
        ok = "verificada" if r.get("verified") else "sin verificar"
        out.append(f"{r.get('system', '')} {r.get('code', '')} ({ok})")
    if c.get("uses"):
        out.append(c["uses"])
    return "\n".join(out)


def _colors(P: _Pages) -> None:
    cols, gap = 3, _pt(P.doc, 12)
    cw = (P.cw - 2 * gap) / cols
    sh = cw * 0.62
    for n, c in enumerate(P.b["colors"]):
        if n % cols == 0:
            P.need(sh + _pt(P.doc, 150))
            row_y = P.y
            row_h = 0.0
        x = P.x0 + (n % cols) * (cw + gap)
        k = f"colors.{c['id']}"
        P.rect(x, row_y, cw, sh, c["hex"], k + ".swatch", stroke=LINE, stroke_w=_pt(P.doc, 0.5))
        name = P.text_el(c["name"], "subtitle", 11, x=x, w=cw, y=row_y + sh + _pt(P.doc, 6), bold=True)
        P.add(name, k + ".name")
        info = P.text_el(_color_lines(c), "body", 8.5, x=x, w=cw, y=name["y"] + name["h"] + _pt(P.doc, 2),
                         color=MUTED)
        P.add(info, k + ".info")
        row_h = max(row_h, info["y"] + info["h"] - row_y)
        if n % cols == cols - 1 or n == len(P.b["colors"]) - 1:
            P.y = row_y + row_h + _pt(P.doc, 24)
    P.text(NOTE_COLOR, "body", 8.5, "colors.note", color=MUTED, italic=True)


def _tints(P: _Pages) -> None:
    for c in P.b["colors"]:
        if not c["tints"] and c["role"] not in ("primary", "secondary"):
            continue
        k = f"tints.{c['id']}"
        P.need(_pt(P.doc, 110))
        P.text(c["name"], "subtitle", 11, k + ".name", bold=True, gap=4)
        steps = [100] + list(c["tints"])
        w = P.cw / max(len(steps), 5)
        for j, t in enumerate(steps):
            P.rect(P.x0 + j * w, P.y, w, _pt(P.doc, 40), C.tint(c["hex"], t), f"{k}.t{t}")
            P.add(P.text_el(f"{t} %", "body", 7.5, x=P.x0 + j * w, w=w, y=P.y + _pt(P.doc, 42), color=MUTED,
                            align="center"), f"{k}.t{t}.label")
        P.y += _pt(P.doc, 58)
        d = C.describe(c["hex"])
        P.text(f"Texto blanco encima: {coma(d['on_white']):g}:1 ({C.wcag(d['on_white']) or 'no apto para texto'})   ·   "
               f"texto negro encima: {coma(d['on_black']):g}:1 ({C.wcag(d['on_black']) or 'no apto para texto'})",
               "body", 8.5, k + ".contrast", color=MUTED, gap=16)


def _typefaces(P: _Pages) -> None:
    for f in P.b["typography"]["families"]:
        k = f"type.{f['id']}"
        P.need(_pt(P.doc, 150))
        P.text("Aa", "title", 54, k + ".aa", font=f["family"], gap=2)
        P.text(f["family"], "subtitle", 14, k + ".name", font=f["family"], bold=True, gap=2)
        lic = BM.FONT_LICENSES[f["license"]]
        P.text(f"{BM.FONT_ROLES[f['role']]} · pesos {', '.join(str(w) for w in f['weights'])} · licencia: {lic}",
               "body", 9, k + ".meta", color=MUTED, font="Segoe UI")
        P.text("ABCDEFGHIJKLMNÑOPQRSTUVWXYZ\nabcdefghijklmnñopqrstuvwxyz\n0123456789 ¿?¡!&@€", "body", 11,
               k + ".abc", font=f["family"], gap=20)


def _hierarchy(P: _Pages) -> None:
    sample = P.b["identity"].get("tagline") or P.b["name"]
    for lv in P.b["typography"]["hierarchy"]:
        fam = BM.family(P.b, lv["family"])
        k = f"hierarchy.{lv['id']}"
        P.text(f"{lv['name']} — {fam['family'] if fam else '—'} {lv['weight']} · {coma(lv['size_pt']):g} pt · "
               f"interlineado {coma(lv['leading']):g}" + (f" · {lv['uses']}" if lv["uses"] else ""), "body", 8.5,
               k + ".spec", color=MUTED, font="Segoe UI", gap=2)
        P.text(sample, "title" if lv["id"] in ("titulo", "subtitulo") else "body", min(lv["size_pt"], 48),
               k + ".sample", font=fam["family"] if fam else None, bold=lv["weight"] >= 600,
               line=lv["leading"], spacing=lv["tracking"] / 1000.0, gap=18)


def _resources(P: _Pages) -> None:
    by_cat: dict[str, list] = {}
    for r in P.b["assets"]:
        if r["status"] in ("approved", "published"):
            by_cat.setdefault(r["category"], []).append(r)
    for cat, rs in by_cat.items():
        P.text(BM.ASSET_CATEGORIES[cat], "subtitle", 12, f"resources.{cat}.h", bold=True, gap=4)
        P.text("\n".join(f"• {r['asset'].get('name', '')}" + (f" (v{r['version']})" if r["version"] else "")
                         + (f" · {BM.SUPPORTS[r['support']]}" if r["support"] else "") for r in rs),
               "body", 10, f"resources.{cat}", gap=14)


def _rules(P: _Pages) -> None:
    P.text(P.b.get("notes", ""), "body", 10.5, "rules.notes")


def _has(b: dict, sid: str) -> bool:
    i, v = b["identity"], b["voice"]
    return {
        "intro": bool(i.get("description") or i.get("story") or i.get("tagline")),
        "purpose": bool(i.get("mission") or i.get("vision") or i.get("values")),
        "voice": bool(i.get("personality") or v.get("tone") or v.get("messages") or v.get("terms")
                      or v.get("prefer") or v.get("avoid") or v.get("boilerplate")),
        "logo": bool(b["logos"]), "variants": len(b["logos"]) > 1,
        "protection": any(lg["clear_space"].get("value") or lg["min"].get("mm") or lg["min"].get("px")
                          for lg in b["logos"]),
        "misuse": bool(b["logos"]), "colors": bool(b["colors"]),
        "tints": any(c["tints"] or c["role"] in ("primary", "secondary") for c in b["colors"]),
        "type": bool(b["typography"]["families"]), "hierarchy": bool(b["typography"]["families"]),
        "resources": any(r["status"] in ("approved", "published") for r in b["assets"]),
        "rules": bool(b.get("notes")),
    }.get(sid, True)


SECTIONS = (("cover", "Portada", _cover), ("index", "Índice", _index), ("intro", "La marca", _intro),
            ("purpose", "Misión, visión y valores", _purpose), ("voice", "Personalidad y voz", _voice),
            ("logo", "Logotipo", _logo_main), ("variants", "Variantes del logotipo", _variants),
            ("protection", "Área de protección y tamaño mínimo", _protection),
            ("misuse", "Usos incorrectos", _misuse), ("colors", "Paleta de color", _colors),
            ("tints", "Tintes y contraste", _tints), ("type", "Tipografía", _typefaces),
            ("hierarchy", "Jerarquía tipográfica", _hierarchy), ("resources", "Recursos de la marca", _resources),
            ("rules", "Normas de uso", _rules))
SECTION_TITLES = {s[0]: s[1] for s in SECTIONS}
DEFAULT_SECTIONS = tuple(s[0] for s in SECTIONS)


# ------------------------------------------------------------------ generar
def _footer(doc: dict, b: dict) -> None:
    m = doc["masters"][0] if doc["masters"] else None
    if m is None or any(e.get("bg_key") == "master.footer" for e in m["elements"]):
        return
    ml, _, mr, mb = doc["layout"]["margins"]
    el = G.text_el({"w": doc["w"], "h": doc["h"]}, f"{b['name']} · Manual de marca · {{pagina}}", "body",
                   x=ml, y=doc["h"] - mb, w=doc["w"] - ml - mr, size=round(_pt(doc, 8), 1),
                   font=BM.fonts_for(b)["body"] or "Segoe UI", color=MUTED, align="right")
    el["bg_key"] = "master.footer"
    el["bg_sig"] = _sig(el)
    m["elements"].append(el)


def _section_pages(doc: dict, b: dict, sid: str) -> list[dict]:
    if not _has(b, sid):
        return []
    fn = next(s[2] for s in SECTIONS if s[0] == sid)
    P = _Pages(doc, b, sid, SECTION_TITLES[sid])
    fn(P)
    return P.pages


def _fill_index(doc: dict) -> None:
    first: dict[str, int] = {}
    for i, pg in enumerate(doc["pages"]):
        sid = pg.get("brand_section")
        if sid and sid not in first and sid not in ("cover", "index"):
            first[sid] = i
    text = "\n".join(f"{SECTION_TITLES.get(sid, sid)}  ·  {i + int(doc['layout'].get('number_from', 1))}"
                     for sid, i in first.items())
    for pg in doc["pages"]:
        for el in pg["elements"]:
            if el.get("bg_key") == "index.list" and not edited(el):
                el["text"] = text or "—"
                el["h"] = G.text_height(el)
                el["bg_sig"] = _sig(el)


def _generate_pages(doc: dict, b: dict, sections) -> dict[str, list[dict]]:
    return {sid: _section_pages(doc, b, sid) for sid in sections if sid in SECTION_TITLES}


def build(b: dict, sections=DEFAULT_SECTIONS, name: str | None = None) -> dict:
    """Documento de Flow nuevo con el manual de la marca."""
    import flow_model as FM
    from brand_core.apply import apply_flow
    doc = FM.new_document(name or f"Manual de marca · {b['name']}", preset_name=PRESET)
    doc["layout"]["spreads"] = False
    _footer(doc, b)
    gen = _generate_pages(doc, b, sections)
    doc["pages"] = [pg for sid in sections for pg in gen.get(sid, [])] or doc["pages"]
    _fill_index(doc)
    doc["brand_manual"] = {"brand": b["id"], "revision": b.get("revision", 1), "sections": list(sections),
                           "generated": time.time()}
    apply_flow(doc, b, fonts=False)      # deja doc["brand"] = referencia con la huella (Flow avisa si cambia)
    return doc


# ------------------------------------------------------------------ regenerar sin pisar
DERIVED_KEYS = {"index.list"}      # se calculan al final (números de página): no cuentan como cambio de la marca


def _merge_page(old: dict | None, new: dict | None, rep: dict) -> dict | None:
    """Página nueva con lo de la vieja que hay que conservar: editados a mano y añadidos a mano."""
    if old is None:
        rep["added_pages"] += 1
        return new
    keep_user = [e for e in old["elements"] if not e.get("bg_key")]
    kept = {e["bg_key"]: e for e in old["elements"] if edited(e)}
    old_gen = {e["bg_key"]: e["bg_sig"] for e in old["elements"] if e.get("bg_key") and not edited(e)}
    if new is None:
        if keep_user or kept:      # la sección ya no da esta página, pero tiene trabajo a mano: se queda
            out = dict(old, elements=[*kept.values(), *keep_user])
            rep["kept"] += len(kept)
            return out
        rep["removed_pages"] += 1
        return None
    els = []
    for e in new["elements"]:
        k = e["bg_key"]
        if k in kept:
            els.append(kept.pop(k))
            rep["kept"] += 1
        else:
            if old_gen.get(k) != e["bg_sig"] and k not in DERIVED_KEYS:
                rep["changed"] += 1
            els.append(e)
    rep["changed"] += sum(1 for k in old_gen if k not in {e["bg_key"] for e in new["elements"]}
                          and k not in DERIVED_KEYS)
    els += list(kept.values())                # editados a mano cuyo dato ya no existe: no se tiran
    rep["kept"] += len(kept)
    out = dict(new, id=old["id"], notes=old.get("notes", ""), master=old.get("master", new.get("master")),
               elements=els + keep_user)
    return out


def update(doc: dict, b: dict, sections=None) -> dict:
    """Pone el manual al día con la marca **en el propio dict** (quien llama guarda antes una versión). Devuelve el
    informe por sección: {sid: {"title", "status", "changed", "kept", "added_pages", "removed_pages"}}."""
    from brand_core.apply import apply_flow
    meta = doc.get("brand_manual") or {}
    sections = list(sections or meta.get("sections") or DEFAULT_SECTIONS)
    _footer(doc, b)
    gen = _generate_pages(doc, b, sections)
    by_sec: dict[str, list[dict]] = {}
    tail: dict[str, list[dict]] = {}          # páginas añadidas a mano, detrás de la sección que tenían delante
    anchor = ""
    for pg in doc["pages"]:
        sid = pg.get("brand_section")
        if sid:
            by_sec.setdefault(sid, []).append(pg)
            anchor = sid
        else:
            tail.setdefault(anchor, []).append(pg)
    report: dict[str, dict] = {}
    pages = list(tail.pop("", []))
    for sid in list(dict.fromkeys([*sections, *by_sec])):
        olds, news = by_sec.get(sid, []), gen.get(sid, [])
        rep = {"title": SECTION_TITLES.get(sid, sid), "changed": 0, "kept": 0, "added_pages": 0,
               "removed_pages": 0}
        for k in range(max(len(olds), len(news))):
            pg = _merge_page(olds[k] if k < len(olds) else None, news[k] if k < len(news) else None, rep)
            if pg is not None:
                pages.append(pg)
        pages += tail.pop(sid, [])
        if not olds and news:
            rep["status"] = "new"
        elif olds and not news and not rep["kept"]:
            rep["status"] = "removed"
        elif rep["changed"] or rep["added_pages"] or rep["removed_pages"]:
            rep["status"] = "changed"
        else:
            rep["status"] = "same"
        if olds or news:
            report[sid] = rep
    for rest in tail.values():
        pages += rest
    doc["pages"] = pages or doc["pages"]
    _fill_index(doc)
    doc["brand_manual"] = dict(meta, brand=b["id"], revision=b.get("revision", 1), sections=sections,
                               generated=time.time())
    apply_flow(doc, b, fonts=False)
    return report


def changes(doc: dict, b: dict, sections=None) -> dict:
    """Lo que haría `update`, sin tocar el documento."""
    return update(copy.deepcopy(doc), b, sections)


STATUS_TEXT = {"new": "se añadiría", "removed": "se quitaría", "changed": "cambiaría", "same": "sin cambios"}


def n_of(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def changes_text(report: dict) -> str:
    rows = []
    for rep in report.values():
        if rep["status"] == "same" and not rep["kept"]:
            continue
        s = f"• {rep['title']}: {STATUS_TEXT[rep['status']]}"
        extra = []
        if rep["changed"] and rep["status"] == "changed":
            extra.append(n_of(rep["changed"], "elemento"))
        if rep["added_pages"] and rep["status"] != "new":
            extra.append("+" + n_of(rep["added_pages"], "página"))
        if rep["removed_pages"] and rep["status"] != "removed":
            extra.append("−" + n_of(rep["removed_pages"], "página"))
        if rep["kept"]:
            extra.append("se conserva 1 cambio hecho a mano" if rep["kept"] == 1 else
                         f"se conservan {rep['kept']} cambios hechos a mano")
        rows.append(s + (f" ({', '.join(extra)})" if extra else ""))
    return "\n".join(rows) or "El manual ya está al día con la marca."


# ------------------------------------------------------------------ manuales de una marca (en disco)
# lo que no cambia el manual: sus propios datos de gestión
_OLD_NOT_CONTENT = ("guidelines", "applications", "revision", "modified", "created", "status", "rules")
_NOT_CONTENT = _OLD_NOT_CONTENT + ("portal", "inherit", "_inherited", "_from", "_sig")


def brand_hash(b: dict, skip=_NOT_CONTENT) -> str:
    """Huella del contenido de la marca que sale en el manual (guardar la marca, preparar un paquete o compartirla sin
    cambiarlo no la mueve)."""
    d = {k: v for k, v in b.items() if k not in skip}
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def entries(b: dict) -> list[dict]:
    return [g for g in b.get("guidelines") or [] if isinstance(g, dict) and g.get("doc")]


def entry(b: dict, gid: str) -> dict | None:
    return next((g for g in entries(b) if g.get("id") == gid), None)


def create_manual(cfg: str, b: dict, sections=DEFAULT_SECTIONS, name: str | None = None) -> dict:
    """Genera el manual, lo guarda como documento de Flow y lo apunta en la marca (quien llama guarda la marca)."""
    import flow_store as FS
    doc = build(b, sections, name)
    path = FS.save(cfg, doc, version=False)
    FS.snapshot(cfg, doc, label=f"Generado con la revisión {b.get('revision', 1)} de la marca")
    g = {"id": doc["id"], "doc": path, "name": doc["name"], "brand_revision": b.get("revision", 1),
         "brand_hash": brand_hash(b), "status": "draft", "sections": list(sections), "created": time.time(),
         "approved_version": ""}
    b.setdefault("guidelines", []).append(g)
    return g


def load_manual(g: dict) -> dict | None:
    import flow_store as FS
    try:
        return FS.read(g["doc"])
    except (OSError, ValueError):
        return None


def state(g: dict, b: dict) -> str:
    """«missing» (no está el archivo), «outdated» (la marca cambió después) o «current»."""
    if not os.path.isfile(g.get("doc", "")):
        return "missing"
    if g.get("brand_hash"):
        return "current" if g["brand_hash"] in (brand_hash(b), brand_hash(b, _OLD_NOT_CONTENT)) else "outdated"
    return "outdated" if int(g.get("brand_revision", 0)) < int(b.get("revision", 1)) else "current"


def update_manual(cfg: str, g: dict, b: dict, sections=None) -> dict:
    """Guarda una versión con nombre del manual tal como está, lo pone al día y lo deja en borrador (si estaba
    aprobado, la versión aprobada queda guardada en `approved_version`). Devuelve el informe."""
    import flow_store as FS
    doc = load_manual(g)
    if doc is None:
        raise ValueError("No se encuentra el documento del manual.")
    was = BM.STATUSES.get(g.get("status", "draft"), "")
    snap = FS.snapshot(cfg, doc, label=f"Manual {was.lower()} · revisión {g.get('brand_revision', '?')} de la marca")
    if g.get("status") in ("approved", "published") and snap:
        g["approved_version"] = snap
    rep = update(doc, b, sections or g.get("sections"))
    FS.save(cfg, doc, g["doc"], version=False)
    g.update(brand_revision=b.get("revision", 1), brand_hash=brand_hash(b), status="draft",
             sections=doc["brand_manual"]["sections"], updated=time.time())
    return rep


PRINT_ONLY = {"bleed", "no_bleed", "safe_area", "icc", "icc_pdf", "spot", "thin_line"}


def screen_profile() -> dict:
    """El manual para leerlo o mandarlo: colores de pantalla, sin marcas de corte y sin lo que solo pide una imprenta."""
    import production as PR
    p = PR.generic_profile()
    p.update(id="pantalla", name="Pantalla", color="rgb", bleed_mm=0.0, safe_mm=0.0, min_dpi=72, rec_dpi=96, min_line_pt=0.0)
    p["export"] = dict(p["export"], marks=False)
    return p


def export_pdf(g: dict, path: str, cache=None, profile: dict | None = None, target: str = "print") -> tuple[dict, list[dict]]:
    """PDF del manual con el motor de imprenta de siempre; `target` "screen" = para leerlo en pantalla. Devuelve
    (inspección del PDF, incidencias del preflight)."""
    import production as PR
    doc = load_manual(g)
    if doc is None:
        raise ValueError("No se encuentra el documento del manual.")
    cache = cache or G.ImageCache()
    screen = profile is None and target == "screen"
    profile = profile or (screen_profile() if screen else PR.generic_profile())
    issues = PR.preflight(doc, profile, cache, "pdf")
    if screen:
        issues = [i for i in issues if i["code"] not in PRINT_ONLY]
    return PR.export_print_pdf(doc, path, cache, profile), issues
