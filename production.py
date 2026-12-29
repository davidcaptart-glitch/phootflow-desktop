"""Motor de producción para imprenta y fabricación (compartido: FLOW, Graphics, Vector, Studio, Edits).

Qué hace y qué NO hace (sin rodeos, porque de esto depende que una imprenta acepte el archivo):

- Medidas físicas exactas (mm, cm, m, in, pt), documentos a escala (vallas 1:10), sangrado, zona segura,
  marcas de corte y de plegado, capas técnicas (corte, hendido, perforado, taladros, guías) y lomo/cubierta de
  álbumes calculados con el papel y la encuadernación DEL FABRICANTE (sin ellos no se calcula).
- Perfiles de fabricante (`Profiles`): formatos, medidas, sangrado, zona segura, perfil ICC, resolución, escala,
  línea de corte, acabados y exportación. El perfil «Genérico» NO es la especificación de nadie: el preflight
  avisa de que hay que configurar la del fabricante.
- Preflight (`preflight`): errores, avisos y recomendaciones. Nunca cambia el diseño para arreglar nada.
- Exportación: PDF de imprenta (vectorial, fotos a la resolución del perfil, fuentes incrustadas por Qt, marcas,
  TrimBox/BleedBox añadidas con una actualización incremental), capas técnicas aparte en PDF (tinta plana con el
  nombre del perfil, p. ej. «CutContour», y una capa PDF por tipo), SVG y DXF (mm), TIFF/JPEG con conversión ICC
  real (LittleCMS de Pillow) y paquete ZIP con informe. `inspect_pdf` comprueba lo exportado (estructura, tablas
  xref, páginas, cajas y fuentes incrustadas).
- PDF/X-4 y PDF/X-1a: NO. Exigen OutputIntent y una validación independiente (p. ej. callas pdfToolbox o
  Acrobat Preflight) que este equipo no tiene; no se etiqueta como PDF/X lo que no se ha validado. Tampoco se
  generan archivos de máquina CNC: el DXF/SVG de corte es geometría para el taller, que añade lo de su máquina.
"""
from __future__ import annotations

import copy
import io
import json
import math
import os
import trash
import re
import time
import zipfile

import flow_model as FM
import graphics_engine as G

# unidades, niveles y lo que no depende de Flow: production_core (lo usan también los workspaces)
from production_core import (ERROR, INFO, LEVELS, MM_PER_IN, PT_PER_MM, UNITS, WARNING,  # noqa: F401
                             from_mm, summary, to_mm)
import production_core as PC
from textos import coma
NOFILL = "#00000000"   # «sin relleno» de Graphics


def has_fill(el: dict) -> bool:
    f = el.get("fill") or ""
    return bool(f) and not (len(f) == 9 and f.endswith("00"))
# capas técnicas: nombre, color de pantalla, guion, nombre de tinta plana por defecto
TECH = {"cut": ("Corte", "#E5007E", None, "CutContour"),
        "crease": ("Hendido", "#00A0E9", [4, 2], "Crease"),
        "perf": ("Perforado", "#F39800", [1, 1.5], "Perforation"),
        "drill": ("Taladro", "#8F00FF", None, "Drill"),
        "fold": ("Plegado", "#00B050", [3, 2], "Fold"),
        "guide": ("Guía técnica", "#7F7F7F", [1, 1], "Guide"),
        "die": ("Troquel", "#D4145A", None, "DieCut"),
        "hem": ("Dobladillo", "#0071BC", [6, 3], "Hem"),
        "eyelet": ("Ojal", "#5B3A29", None, "Eyelet")}
# Acabados de gran formato: valores de partida, nunca universales (los decide el taller en su perfil, `signage`).
SIGNAGE_DEFAULTS = {"hem_mm": 30.0, "eyelet_d_mm": 12.0, "eyelet_inset_mm": 25.0, "eyelet_every_mm": 500.0}

# ------------------------------------------------------------------ unidades

def px_to_mm(doc: dict, px: float) -> float:
    return G.px_to_mm(px, doc.get("dpi", G.PRINT_DPI))


def mm_to_px(doc: dict, mm: float) -> float:
    return G.mm_to_px(mm, doc.get("dpi", G.PRINT_DPI))


# ------------------------------------------------------------------ catálogo de productos
# Medidas HABITUALES como punto de partida (ancho, alto en mm; sangrado y zona segura orientativos; pliegues como
# fracciones del ancho). Lo que manda es el perfil del fabricante: el preflight compara con él, no con esto.
CATEGORIES = {
    "Impresión comercial": [
        ("Tarjeta de visita 85×55", 85, 55, 3, 4, []), ("Tarjeta de visita 90×50", 90, 50, 3, 4, []),
        ("Invitación A6", 105, 148, 3, 5, []), ("Invitación 15×15", 150, 150, 3, 5, []),
        ("Flyer A5", 148, 210, 3, 5, []), ("Flyer A4", 210, 297, 3, 5, []),
        ("Díptico A4 (abierto)", 297, 210, 3, 5, [0.5]), ("Tríptico A4 (abierto)", 297, 210, 3, 5, [1 / 3, 2 / 3]),
        ("Carta de menú A4", 210, 297, 3, 5, []), ("Hoja de carta A4", 210, 297, 3, 8, []),
        ("Sobre DL", 220, 110, 3, 5, []), ("Carpeta A4 (abierta)", 470, 320, 3, 8, [0.5]),
        ("Diploma A4 horizontal", 297, 210, 3, 8, []), ("Póster A3", 297, 420, 3, 8, []),
        ("Póster 50×70", 500, 700, 3, 10, []), ("Póster A4", 210, 297, 3, 5, []), ("Póster A2", 420, 594, 3, 10, []),
        ("Póster A1", 594, 841, 3, 10, []), ("Póster A0", 841, 1189, 3, 15, []),
        ("Póster 70×100", 700, 1000, 3, 15, [])],
    "Gran formato": [
        ("Valla 8×3 m", 8000, 3000, 50, 200, []), ("Lona PVC 300×100", 3000, 1000, 30, 50, []),
        ("Panel 100×70", 1000, 700, 5, 15, []), ("Roll-up 85×200", 850, 2000, 5, 30, []),
        ("Rótulo 200×50", 2000, 500, 10, 30, []), ("Vinilo de escaparate 100×150", 1000, 1500, 5, 20, []),
        ("Mural 300×250", 3000, 2500, 20, 50, []), ("Vinilo de suelo 60×60", 600, 600, 5, 20, []),
        ("Photocall 300×220", 3000, 2200, 20, 50, []), ("Mupi 118,5×175", 1185, 1750, 5, 30, [])],
    "Editorial": [
        ("Fotolibro 30×30", 300, 300, 3, 15, []), ("Álbum 30×20", 300, 200, 3, 12, []),
        ("Revista A4", 210, 297, 3, 10, []), ("Libro 15×23", 150, 230, 3, 15, []),
        ("Catálogo A4 horizontal", 297, 210, 3, 10, []), ("Informe corporativo A4", 210, 297, 3, 12, [])],
    "Packaging": [
        ("Etiqueta 100×70", 100, 70, 2, 3, []), ("Pegatina Ø 50", 50, 50, 2, 3, []),
        ("Faja 250×60", 250, 60, 2, 3, []), ("Etiqueta colgante 50×90", 50, 90, 2, 3, []),
        ("Caja (troquel a medida)", 400, 300, 3, 3, [])],
    "Textil y merchandising": [
        ("Camiseta: pecho 30×40", 300, 400, 0, 0, []), ("Bolsa tote 30×30", 300, 300, 0, 0, []),
        ("Gorra 10×5", 100, 50, 0, 0, []), ("Bordado 9×9", 90, 90, 0, 0, [])],
    "Espacios y exposición": [
        ("Stand: trasera 300×250", 3000, 2500, 20, 50, []), ("Señal direccional 60×20", 600, 200, 3, 10, []),
        ("Expositor PLV 60×160", 600, 1600, 5, 20, []), ("Panel de interiorismo 120×240", 1200, 2400, 10, 30, [])],
}


# Grupos que se ven al crear (Flow: «Cartelería» y «Rotulación y gran formato»). Solo nombres de CATEGORIES: los
# productos siguen en su categoría de siempre; esto los saca a la vista, no los duplica.
SIGN_GROUPS = {
    "Cartelería": ["Póster A4", "Póster A3", "Póster A2", "Póster A1", "Póster A0", "Póster 50×70",
                   "Póster 70×100", "Mupi 118,5×175"],
    "Rotulación y gran formato": ["Lona PVC 300×100", "Valla 8×3 m", "Roll-up 85×200", "Photocall 300×220",
                                  "Panel 100×70", "Rótulo 200×50", "Vinilo de escaparate 100×150",
                                  "Vinilo de suelo 60×60", "Mural 300×250", "Stand: trasera 300×250",
                                  "Señal direccional 60×20", "Expositor PLV 60×160",
                                  "Panel de interiorismo 120×240"],
}
# Medidas que no son una norma (ISO A, 50×70, 70×100): cambian con el taller o el soporte. Se marcan como
# orientativas y se pueden cambiar al crear; lo que manda es la especificación de tu taller (su perfil).
ORIENTATIVE = {
    "Mupi 118,5×175": "el visible y el total cambian con el soporte (118,5×175, 120×176…)",
    "Lona PVC 300×100": "la lona se hace a la medida que pidas",
    "Valla 8×3 m": "8×3 m es la habitual; hay de 4×3 y otras",
    "Roll-up 85×200": "80, 85, 100 o 120 de ancho y 200 a 220 de alto según la estructura",
    "Photocall 300×220": "depende de la estructura",
    "Panel 100×70": "a la medida del soporte",
    "Rótulo 200×50": "a la medida de la fachada",
    "Vinilo de escaparate 100×150": "a la medida del cristal",
    "Vinilo de suelo 60×60": "a la medida que pidas",
    "Mural 300×250": "a la medida de la pared",
    "Stand: trasera 300×250": "depende de la estructura del stand",
    "Señal direccional 60×20": "a la medida del soporte",
    "Expositor PLV 60×160": "depende del expositor",
    "Panel de interiorismo 120×240": "a la medida del panel",
}
LARGE_MM = 2000.0    # con un lado mayor se propone trabajar a escala 1:10


def sign_products(group: str) -> list[dict]:
    """Los productos de un grupo de SIGN_GROUPS: {name, category, w_mm, h_mm, bleed_mm, safe_mm, orientative
    (texto o ""), scale (la propuesta: 10 en gran formato o si un lado pasa de LARGE_MM)}."""
    out = []
    for name in SIGN_GROUPS[group]:
        cat, (pname, w, h, bleed, safe, _folds) = product(name)
        out.append({"name": pname, "category": cat, "w_mm": float(w), "h_mm": float(h), "bleed_mm": float(bleed),
                    "safe_mm": float(safe), "orientative": ORIENTATIVE.get(pname, ""),
                    "scale": 10.0 if cat == "Gran formato" or max(w, h) > LARGE_MM else 1.0})
    return out


def product(name: str):
    for cat, items in CATEGORIES.items():
        for it in items:
            if it[0] == name:
                return cat, it
    raise KeyError(name)


def new_print_document(product_name: str, unit: str = "mm", scale: float = 1.0, pages: int = 1,
                       name: str = "", w_mm: float | None = None, h_mm: float | None = None) -> dict:
    """Documento FLOW con la medida física de un producto (a `scale`: 10 = se diseña a 1:10). `w_mm`/`h_mm`
    cambian la medida (las orientativas se ajustan al crear); la del catálogo queda en `production.nominal_mm`."""
    cat, (pname, w0, h0, bleed, safe, folds) = product(product_name)
    w = float(w_mm) if w_mm else w0
    h = float(h_mm) if h_mm else h0
    kind = FM.MULTIPAGE
    doc = FM.new_document(name or pname, kind, w=w / scale, h=h / scale, unit="mm", pages=pages)
    doc["layout"]["bleed"] = round(G.mm_to_px(bleed / scale), 2)
    doc["layout"]["margins"] = [round(G.mm_to_px(safe / scale), 2)] * 4
    doc["layout"]["spreads"] = cat == "Editorial"
    doc["production"] = new_spec(category=cat, product=pname, scale=scale, bleed_mm=bleed, safe_mm=safe,
                                 display_unit=unit)
    if (w, h) != (w0, h0):
        doc["production"]["nominal_mm"] = [w0, h0]
    if pname in ORIENTATIVE:
        doc["production"]["orientative"] = ORIENTATIVE[pname]
    for f in folds:
        for i in range(len(doc["pages"])):
            add_tech_line(doc, i, "fold", "v", G.mm_to_px(f * w / scale))
    return doc


def new_spec(**kw) -> dict:
    s = {"category": "", "product": "", "scale": 1.0, "bleed_mm": 3.0, "safe_mm": 5.0, "display_unit": "mm",
         "profile": GENERIC_ID, "color": "cmyk", "icc": "", "spots": [], "extend_bleed": False}
    s.update(kw)
    return s


def spec(doc: dict) -> dict:
    if "production" not in doc:
        doc["production"] = new_spec(bleed_mm=round(px_to_mm(doc, doc["layout"].get("bleed", 0)), 2),
                                     safe_mm=round(px_to_mm(doc, min(doc["layout"]["margins"])), 2))
    return doc["production"]


def trim_mm(doc: dict, i: int = 0, real: bool = True) -> tuple[float, float]:
    """Medida final (corte) de la página i en mm; `real` multiplica por la escala del documento."""
    w, h = FM.page_size(doc, doc["pages"][i])
    k = float(spec(doc).get("scale", 1.0)) if real else 1.0
    return px_to_mm(doc, w) * k, px_to_mm(doc, h) * k


# ------------------------------------------------------------------ capas técnicas
# Son elementos de la página con `tech` (cut/crease/perf/drill/fold/guide): formas o trazados sin relleno que no
# se imprimen con el arte; salen en su capa / archivo aparte.

def tech_style(kind: str, doc: dict) -> dict:
    name, col, dash, _ = TECH[kind]
    return {"fill": NOFILL, "stroke": col, "stroke_w": max(1.0, mm_to_px(doc, 0.25)), "dash": dash or [],
            "name": name, "locked": False}


def add_tech_line(doc: dict, i: int, kind: str, axis: str, pos_px: float) -> dict:
    """Línea técnica a lo alto (axis «v», en x = pos) o a lo ancho («h», en y = pos) de toda la página."""
    w, h = FM.page_size(doc, doc["pages"][i])
    st = tech_style(kind, doc)
    sw = st["stroke_w"]
    if axis == "v":
        el = G.base_el("shape", pos_px - sw / 2, 0.0, sw, h, shape="line", rot=90.0)
        el.update(x=pos_px - h / 2, y=h / 2 - sw / 2, w=h, h=sw)
    else:
        el = G.base_el("shape", 0.0, pos_px - sw / 2, w, sw, shape="line")
    el.update(st, tech=kind)
    return FM.add_element(doc, i, el)


def add_tech_shape(doc: dict, i: int, kind: str, shape: str, x: float, y: float, w: float, h: float,
                   radius: float = 0.0) -> dict:
    """Contorno técnico rectangular (con esquinas redondeadas) o elíptico; taladros = círculos."""
    el = G.base_el("shape", x, y, w, h, shape=shape, radius=radius)
    el.update(tech_style(kind, doc), tech=kind)
    return FM.add_element(doc, i, el)


def tech_elements(doc: dict, i: int, kinds=None) -> list[dict]:
    return [e for e in FM.flat_elements(doc, i) if e.get("tech") and (kinds is None or e["tech"] in kinds)]


def artwork_elements(doc: dict, i: int) -> list[dict]:
    return [e for e in FM.flat_elements(doc, i) if not e.get("tech")]


def cut_contour_from_image(doc: dict, i: int, el: dict, cache, offset_mm: float = 2.0) -> dict | None:
    """Contorno de corte alrededor de lo opaco de una imagen con transparencia (pegatinas troqueladas), a
    `offset_mm` de la figura. Crea un trazado técnico «cut» nuevo; la imagen no se toca."""
    import numpy as np
    from PySide6.QtGui import QImage
    rec = doc.get("assets", {}).get(el.get("asset") or "")
    path = (rec or {}).get("path") or el.get("path")
    if not path or not os.path.exists(path):
        return None
    qi = cache.get(path, 1024)
    if qi is None or not qi.hasAlphaChannel():
        return None
    qi = qi.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(qi.constBits(), np.uint8).reshape(qi.height(), qi.bytesPerLine() // 4, 4)[:, :qi.width(), 3]
    sx, sy = el["w"] / qi.width(), el["h"] / qi.height()
    off = max(1, int(round(mm_to_px(doc, offset_mm) / max(sx, 1e-6))))
    subs = []
    for c in PC.alpha_outline(a, off):
        nodes = []
        for x, y in c:
            q = [float(x) * sx, float(y) * sy]
            nodes.append({"p": q, "i": list(q), "o": list(q)})
        subs.append({"nodes": nodes, "closed": True})
    if not subs:
        return None
    pe = G.path_el(FM.page_view(doc, i), subs, fill=NOFILL, stroke=TECH["cut"][1], stroke_w=mm_to_px(doc, 0.25))
    # el trazado viene en coordenadas de la imagen: se lleva a su sitio en la página
    pe["x"] += el["x"]
    pe["y"] += el["y"]
    pe.update(tech="cut", name="Contorno de corte", rot=el.get("rot", 0.0))
    return FM.add_element(doc, i, pe)


# ------------------------------------------------------------------ perfiles de fabricante

GENERIC_ID = "generico"
# Ajustes de paños de gran formato del taller (ver panel_plan, más abajo)
PANEL_DEFAULTS = {"roll_mm": None, "overlap_mm": None, "overlap_print": "both", "excess_mm": 0.0,
                  "direction": "auto"}


def generic_profile() -> dict:
    return {"id": GENERIC_ID, "name": "Genérico (no es la especificación de ningún fabricante)", "builtin": True,
            "formats": ["pdf", "tiff", "jpg", "png", "svg", "dxf"], "sizes_mm": [], "size_tolerance_mm": 0.5,
            "bleed_mm": 3.0, "safe_mm": 3.0, "color": "cmyk", "icc": "", "min_dpi": 150, "rec_dpi": 300,
            "scale": 1.0, "page_multiple": 1, "max_pages": 0,
            "cut": {"required": False, "spot": "CutContour", "stroke_pt": 0.25, "delivery": "separate_file"},
            "finishing": [], "export": {"pdf_res": 300, "marks": True, "jpeg_quality": 95, "outline_text": False},
            "paper": {"name": "", "leaf_mm": 0.0}, "binding": {"type": "", "extra_mm": 0.0, "wrap_mm": 0.0,
                                                               "hinge_mm": 0.0, "board_mm": 0.0},
            "panels": dict(PANEL_DEFAULTS), "spots": {}, "signage": dict(SIGNAGE_DEFAULTS),
            "dtf": {},      # lo que el taller ha dicho de DTF (dtf/profile.py); vacío = nada
            "transparency": "allow", "min_text_pt": 6.0, "min_line_pt": 0.25, "references": [], "notes": ""}


PROFILE_KEYS = set(generic_profile())


class Profiles:
    """Perfiles en `%APPDATA%\\PhootFlow\\flow\\fabricantes\\<id>.json` (+ carpeta con sus referencias)."""

    def __init__(self, cfg_dir: str):
        self.dir = os.path.join(cfg_dir, "flow", "fabricantes")
        os.makedirs(self.dir, exist_ok=True)

    def all(self) -> list[dict]:
        """Los que imprimen: un taller que solo pliega chapa (`only` = «sheet», `forms.shops`) no sale en las listas de imprenta."""
        return [p for p in self.every() if p.get("only", "") == ""]

    def every(self) -> list[dict]:
        out = [generic_profile()]
        for n in sorted(os.listdir(self.dir)):
            if n.endswith(".json"):
                try:
                    out.append(self.load(n[:-5]))
                except (OSError, ValueError):
                    pass
        return out

    def load(self, pid: str) -> dict:
        if pid == GENERIC_ID:
            return generic_profile()
        with open(os.path.join(self.dir, pid + ".json"), encoding="utf-8") as f:
            p = json.load(f)
        return normalize_profile(p)

    def get(self, pid: str) -> dict:
        try:
            return self.load(pid)
        except (OSError, ValueError):
            return generic_profile()

    def save(self, p: dict) -> dict:
        p = normalize_profile(p)
        if p.get("builtin"):
            raise ValueError("El perfil genérico no se modifica: crea uno para tu fabricante")
        if not p.get("id") or p["id"] == GENERIC_ID:
            p["id"] = "f" + FM.new_id()
        tmp = os.path.join(self.dir, p["id"] + ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(self.dir, p["id"] + ".json"))
        return p

    def delete(self, pid: str) -> None:
        if pid != GENERIC_ID:
            try:
                trash.remove(os.path.join(self.dir, pid + ".json"))
            except OSError:
                pass

    def import_reference(self, p: dict, path: str) -> dict:
        """Guarda una plantilla o ficha técnica del fabricante (PDF, SVG, DXF, imagen) junto al perfil, como
        referencia: se puede poner debajo del diseño (no se imprime) y consultar."""
        import shutil
        p = self.save(p) if not p.get("id") or p.get("id") == GENERIC_ID else p
        d = os.path.join(self.dir, p["id"])
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, os.path.basename(path))
        shutil.copy2(path, dst)
        ref = {"path": dst, "name": os.path.basename(path), "added": time.time()}
        if dst.lower().endswith(".pdf"):
            try:
                ref["pages_mm"] = [[round(w / PT_PER_MM, 2), round(h / PT_PER_MM, 2)]
                                   for w, h in inspect_pdf(dst)["page_sizes_pt"]]
            except (OSError, ValueError):
                pass
        p["references"] = [r for r in p.get("references", []) if r.get("path") != dst] + [ref]
        return self.save(p)


def normalize_profile(p: dict) -> dict:
    base = generic_profile()
    base.update({"builtin": False, "name": "Fabricante"})
    out = copy.deepcopy(base)
    for k, v in p.items():
        if k in ("cut", "export", "paper", "binding", "panels", "spots", "signage", "dtf") and isinstance(v, dict):
            out[k].update(v)
        else:
            out[k] = v
    if p.get("id") == GENERIC_ID:
        out["builtin"] = True
    return out


# ------------------------------------------------------------------ álbumes: lomo y cubierta

def spine_mm(profile: dict, pages: int) -> float:
    """Lomo = hojas × grosor de hoja del papel del fabricante + lo que añade su encuadernación (tapas, cola).
    Sin el grosor del fabricante no se calcula: no hay un valor universal."""
    leaf = float(profile.get("paper", {}).get("leaf_mm") or 0.0)
    if leaf <= 0:
        raise ValueError("El perfil del fabricante no tiene el grosor de hoja del papel (paper.leaf_mm)")
    sheets = math.ceil(max(0, pages) / 2)
    b = profile.get("binding", {})
    return round(sheets * leaf + float(b.get("extra_mm") or 0.0) + 2 * float(b.get("board_mm") or 0.0), 2)


def cover_layout(profile: dict, page_w_mm: float, page_h_mm: float, pages: int) -> dict:
    """Medidas de la cubierta abierta (contra + lomo + portada) con el doblez de tapa y las bisagras del
    fabricante: {w, h, spine, wrap, hinge, x_spine0, x_spine1} en mm."""
    sp = spine_mm(profile, pages)
    b = profile.get("binding", {})
    wrap, hinge = float(b.get("wrap_mm") or 0.0), float(b.get("hinge_mm") or 0.0)
    w = 2 * (page_w_mm + hinge + wrap) + sp
    h = page_h_mm + 2 * wrap
    x0 = wrap + page_w_mm + hinge
    return {"w": round(w, 2), "h": round(h, 2), "spine": sp, "wrap": wrap, "hinge": hinge,
            "x_spine0": round(x0, 2), "x_spine1": round(x0 + sp, 2)}


def add_cover(doc: dict, profile: dict) -> int:
    """Página de cubierta al principio, con su tamaño propio y las líneas de lomo y bisagra en capa técnica."""
    pw, ph = trim_mm(doc, 0, real=False)
    inner = len(doc["pages"])
    lay = cover_layout(profile, pw, ph, inner)
    i = FM.add_page(doc, 0, master_id=None)
    pg = doc["pages"][i]
    pg["w"], pg["h"], pg["name"], pg["cover"] = mm_to_px(doc, lay["w"]), mm_to_px(doc, lay["h"]), "Cubierta", True
    for x in (lay["x_spine0"], lay["x_spine1"]):
        add_tech_line(doc, i, "fold", "v", mm_to_px(doc, x))
    if lay["wrap"]:
        for x in (lay["wrap"], lay["w"] - lay["wrap"]):
            add_tech_line(doc, i, "guide", "v", mm_to_px(doc, x))
        for y in (lay["wrap"], lay["h"] - lay["wrap"]):
            add_tech_line(doc, i, "guide", "h", mm_to_px(doc, y))
    spec(doc)["cover"] = lay
    return i


# ------------------------------------------------------------------ preflight

def _issue(level, code, msg, page=None, el=None) -> dict:
    return {"level": level, "code": code, "message": msg, "page": page, "element": el}


def installed_fonts() -> set[str]:
    try:
        from PySide6.QtGui import QFontDatabase
        return {f.lower() for f in QFontDatabase.families()}
    except Exception:
        return set()


def icc_info(path: str) -> dict:
    """{ok, space ('CMYK'/'RGB'…), name, error} de un perfil ICC."""
    try:
        from PIL import ImageCms
        prof = ImageCms.getOpenProfile(path)
        space = prof.profile.xcolor_space.strip()
        return {"ok": True, "space": space, "name": ImageCms.getProfileDescription(prof).strip(), "error": ""}
    except Exception as e:
        return {"ok": False, "space": "", "name": "", "error": str(e)}


def effective_dpi(doc: dict, el: dict, cache) -> float | None:
    """Resolución efectiva de una foto a su tamaño REAL impreso (con la escala del documento)."""
    path = el.get("path")
    if el.get("type") != "image" or not path or not os.path.exists(path):
        return None
    iw, ih = cache.full_size(path)
    if not iw:
        return None
    x, y, cw, ch = G.cover_box(iw, ih, el["w"], el["h"], el.get("zoom", 1.0))
    real_mm = px_to_mm(doc, el["w"]) * float(spec(doc).get("scale", 1.0))
    return cw / max(real_mm / MM_PER_IN, 1e-6)


def preflight(doc: dict, profile: dict, cache, target: str = "pdf", fonts: set | None = None) -> list[dict]:
    """Revisa el documento contra el perfil. Devuelve incidencias (error/warning/info); no modifica nada."""
    import flow_assets as FA
    sp = spec(doc)
    out: list[dict] = []
    if profile.get("id") == GENERIC_ID:
        out.append(_issue(INFO, "profile", "Se está usando el perfil genérico: configura las especificaciones de "
                                           "tu fabricante (sangrado, perfil ICC, resolución, corte) antes de enviar."))
    if target not in profile.get("formats", []):
        out.append(_issue(ERROR, "format", f"El fabricante no acepta «{target.upper()}» "
                                           f"(acepta: {', '.join(profile.get('formats', [])).upper()})."))
    # escala
    if profile.get("id") != GENERIC_ID and abs(float(sp.get("scale", 1)) - float(profile.get("scale", 1))) > 1e-6:
        out.append(_issue(ERROR, "scale", f"El documento está a escala 1:{coma(sp.get('scale', 1)):g} y el fabricante "
                                          f"pide 1:{coma(profile.get('scale', 1)):g}."))
    # páginas
    n = len(doc["pages"])
    body = [i for i, pg in enumerate(doc["pages"]) if not pg.get("cover")]
    mult = int(profile.get("page_multiple") or 1)
    if mult > 1 and len(body) % mult:
        out.append(_issue(ERROR, "pages", f"{len(body)} páginas interiores: el fabricante pide múltiplos de {mult}."))
    if profile.get("max_pages") and len(body) > int(profile["max_pages"]):
        out.append(_issue(ERROR, "pages", f"{len(body)} páginas: el máximo del fabricante es {profile['max_pages']}."))
    sizes = {tuple(round(v, 1) for v in trim_mm(doc, i)) for i in body}
    if len(sizes) > 1:
        out.append(_issue(ERROR, "page_size", "Las páginas interiores no miden todas lo mismo: "
                                              + ", ".join(f"{coma(w):g}×{coma(h):g} mm" for w, h in sorted(sizes))))
    tol = float(profile.get("size_tolerance_mm", 0.5))
    if profile.get("sizes_mm"):
        for i in range(n):
            w, h = trim_mm(doc, i)
            if doc["pages"][i].get("cover"):
                continue
            if not any(abs(w - a) <= tol and abs(h - b) <= tol for a, b in profile["sizes_mm"]):
                out.append(_issue(ERROR, "dimensions", f"Página {i + 1}: {coma(w):.1f}×{coma(h):.1f} mm no es una medida del "
                                                       f"fabricante ({'; '.join(f'{a:g}×{b:g}' for a, b in profile['sizes_mm'])})", i))
    # sangrado y zona segura
    bleed_mm = px_to_mm(doc, doc["layout"].get("bleed", 0.0)) * float(sp.get("scale", 1))
    need_bleed = float(profile.get("bleed_mm", 0.0))
    if need_bleed > 0 and bleed_mm + 0.05 < need_bleed:   # 0,05 mm: redondeo de mm → px → mm
        out.append(_issue(ERROR, "bleed", f"Sangrado de {coma(bleed_mm):.1f} mm; el fabricante pide {coma(need_bleed):g} mm."))
    safe_px = mm_to_px(doc, float(profile.get("safe_mm", 0.0)) / float(sp.get("scale", 1)))
    fonts = installed_fonts() if fonts is None else {f.lower() for f in fonts}
    links = FA.check_links(doc)
    for aid, st in links.items():
        name = doc["assets"][aid].get("name", aid)
        if st == "missing":
            out.append(_issue(ERROR, "link_missing", f"Falta el archivo enlazado «{name}»."))
        else:
            out.append(_issue(WARNING, "link_modified", f"«{name}» ha cambiado en su módulo desde que se colocó: "
                                                        "actualiza el vínculo o revisa la página."))
    min_dpi, rec_dpi = float(profile.get("min_dpi", 150)), float(profile.get("rec_dpi", 300))
    cmyk = profile.get("color") == "cmyk"
    trans_rule = profile.get("transparency", "allow")
    for i in range(n):
        pg = doc["pages"][i]
        w, h = FM.page_size(doc, pg)
        bpx = doc["layout"].get("bleed", 0.0)
        if not artwork_elements(doc, i):
            out.append(_issue(INFO, "empty", f"Página {i + 1} vacía.", i))
        for el in artwork_elements(doc, i):
            if el.get("hidden"):
                continue
            x0, y0, x1, y1 = G.bbox(el)
            nm = G.layer_name(el) if el.get("type") else el.get("id")
            if x1 <= -bpx or y1 <= -bpx or x0 >= w + bpx or y0 >= h + bpx:
                out.append(_issue(WARNING, "outside", f"Página {i + 1}: «{nm}» está fuera de la página y del "
                                                      "sangrado (no se imprimirá).", i, el["id"]))
                continue
            full_bleed = el.get("type") in ("image", "shape") and x0 <= 0.5 and y0 <= 0.5 and x1 >= w - 0.5 and y1 >= h - 0.5
            touches = [abs(x0) < 0.5, abs(y0) < 0.5, abs(x1 - w) < 0.5, abs(y1 - h) < 0.5]
            if need_bleed > 0 and any(touches) and el.get("type") in ("image", "shape"):
                out.append(_issue(WARNING, "no_bleed", f"Página {i + 1}: «{nm}» llega justo al borde de corte y no "
                                                       "entra en el sangrado: quedaría un filo blanco al cortar.", i, el["id"]))
            elif not full_bleed and el.get("type") in ("text", "qr", "vector", "path") and safe_px > 0 and \
                    (x0 < safe_px or y0 < safe_px or x1 > w - safe_px or y1 > h - safe_px) and \
                    not (x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h):
                out.append(_issue(WARNING, "safe_area", f"Página {i + 1}: «{nm}» invade la zona de seguridad "
                                                        f"({coma(profile.get('safe_mm', 0)):g} mm del corte).", i, el["id"]))
            if el.get("type") == "image" and not FR_is_vector(doc, el):
                dpi = effective_dpi(doc, el, cache)
                if dpi is not None and dpi < min_dpi:
                    out.append(_issue(ERROR, "dpi", f"Página {i + 1}: «{nm}» a {dpi:.0f} ppp reales "
                                                    f"(recomendado {coma(rec_dpi):g}, mínimo {coma(min_dpi):g}).", i, el["id"]))
                elif dpi is not None and dpi < rec_dpi:
                    out.append(_issue(WARNING, "dpi", f"Página {i + 1}: «{nm}» a {dpi:.0f} ppp reales "
                                                      f"(recomendado {coma(rec_dpi):g}, mínimo {coma(min_dpi):g}).", i, el["id"]))
            if el.get("type") == "text":
                fam = (el.get("font") or "").lower()
                if fonts and fam and fam not in fonts:
                    out.append(_issue(ERROR, "font_missing", f"Página {i + 1}: falta la fuente «{el.get('font')}» "
                                                             "en este equipo.", i, el["id"]))
                size_pt = px_to_mm(doc, float(el.get("size", 12))) * float(sp.get("scale", 1)) * PT_PER_MM
                if size_pt < float(profile.get("min_text_pt", 6)):
                    out.append(_issue(WARNING, "small_text", f"Página {i + 1}: texto de {coma(size_pt):.1f} pt (mínimo "
                                                             f"aconsejado {coma(profile.get('min_text_pt', 6)):g} pt).", i, el["id"]))
            sw = float(el.get("stroke_w") or 0.0)
            if el.get("type") == "shape" and el.get("stroke") and sw > 0:
                sw_pt = px_to_mm(doc, sw) * float(sp.get("scale", 1)) * PT_PER_MM
                if sw_pt < float(profile.get("min_line_pt", 0.25)):
                    out.append(_issue(WARNING, "thin_line", f"Página {i + 1}: línea de {coma(sw_pt):.2f} pt, puede no "
                                                            "imprimirse.", i, el["id"]))
            if float(el.get("opacity", 1.0)) < 0.999 or el.get("tfx") or el.get("shadow") or \
                    (el.get("path") or "").lower().endswith((".png", ".webp", ".gif")):
                lvl = WARNING if trans_rule == "flatten" else INFO
                out.append(_issue(lvl, "transparency", f"Página {i + 1}: «{nm}» usa transparencia o efectos; "
                                                       "revisa la prueba de color del fabricante.", i, el["id"]))
        # capas técnicas
        cuts = tech_elements(doc, i, ("cut",))
        for c in cuts:
            if c.get("type") == "shape" and c.get("shape") == "line":
                out.append(_issue(ERROR, "cut_open", f"Página {i + 1}: la línea de corte «{G.layer_name(c)}» es "
                                                     "abierta; un contorno de corte debe ser cerrado.", i, c["id"]))
            if has_fill(c):
                out.append(_issue(WARNING, "cut_fill", f"Página {i + 1}: el contorno de corte tiene relleno; "
                                                       "debe ser solo trazo.", i, c["id"]))
            x0, y0, x1, y1 = G.bbox(c)
            if x0 < -bpx - 0.5 or y0 < -bpx - 0.5 or x1 > w + bpx + 0.5 or y1 > h + bpx + 0.5:
                out.append(_issue(ERROR, "cut_outside", f"Página {i + 1}: el contorno de corte se sale del "
                                                        "documento.", i, c["id"]))
        if profile.get("cut", {}).get("required") and not cuts:
            out.append(_issue(ERROR, "cut_missing", f"Página {i + 1}: el fabricante necesita un contorno de corte "
                                                    f"(«{profile['cut'].get('spot', 'CutContour')}»).", i))
    # color
    if cmyk:
        icc = sp.get("icc") or profile.get("icc")
        if not icc:
            out.append(_issue(WARNING, "icc", "El fabricante imprime en CMYK y no hay perfil ICC: el PDF irá en "
                                              "CMYK con la conversión simple de Qt (pide su perfil, p. ej. FOGRA39/51)."))
        else:
            info = icc_info(icc)
            if not info["ok"]:
                out.append(_issue(ERROR, "icc", f"No se puede leer el perfil ICC «{os.path.basename(icc)}»: "
                                                f"{info['error']}"))
            elif info["space"] != "CMYK":
                out.append(_issue(ERROR, "icc", f"El perfil «{info['name']}» es {info['space']}, no CMYK."))
            elif target == "pdf":
                out.append(_issue(INFO, "icc_pdf", f"El PDF se convierte con «{info['name']}»: colores, degradados "
                                                   "y fotos; los grises y el negro del texto quedan en solo K, y "
                                                   "lleva el perfil como OutputIntent (no es PDF/X)."))
    for s in sp.get("spots", []):
        if target in ("jpg", "png", "tiff"):
            out.append(_issue(WARNING, "spot", f"La tinta plana «{s.get('name')}» se pierde en un archivo de imagen."))
    for story in (doc.get("stories") or {}).values():     # texto que no cabe en sus marcos (flow_text)
        if story.get("overflow"):
            last = next(((i, e["id"]) for i, pg in enumerate(doc["pages"]) for e in pg["elements"]
                         if story.get("frames") and e.get("id") == story["frames"][-1]), (None, None))
            out.append(_issue(ERROR, "overset", f"Texto desbordado: «{story.get('text', '')[:40].strip()}…» no "
                                                "cabe en sus marcos (Texto › Continuar en páginas nuevas, o "
                                                "enlaza otro marco).", last[0], last[1]))
    out += signage_issues(doc, profile, cache)
    order = {ERROR: 0, WARNING: 1, INFO: 2}
    return sorted(out, key=lambda r: (order[r["level"]], r["page"] if r["page"] is not None else -1))


# ------------------------------------------------------------------ gran formato: distancia de lectura
# Cifras de partida con su origen (las dice el preflight); la última palabra es del taller.
ACUITY_PPI_IN = 3438.0     # agudeza visual normal (1 minuto de arco): el ojo separa ≈ 3438 / distancia en pulgadas
LETTER_MM_PER_M = 8.3      # regla habitual de rotulación: 1 pulgada de alto de letra por cada 10 pies (≈ 8,3 mm/m)
CAP_HEIGHT = 0.7           # alto de la mayúscula ≈ 70 % del cuerpo de la letra


def view_distance_m(doc: dict) -> float | None:
    """Distancia a la que se mira la pieza (m), si el documento la dice (`spec(doc)["view_m"]`)."""
    v = spec(doc).get("view_m")
    try:
        return float(v) if v and float(v) > 0 else None
    except (TypeError, ValueError):
        return None


def distance_ppi(view_m: float) -> float:
    """Resolución que el ojo separa a esa distancia (ppp a tamaño real)."""
    return ACUITY_PPI_IN / (view_m * 1000 / MM_PER_IN)


def distance_letter_mm(view_m: float) -> float:
    """Alto de mayúscula con el que se lee bien a esa distancia (mm)."""
    return LETTER_MM_PER_M * view_m


def signage_issues(doc: dict, profile: dict, cache) -> list[dict]:
    """Avisos de gran formato: fotos y texto según la distancia de lectura (si el documento la dice) y lo que cae
    en el doblez de un dobladillo. Solo avisa; nunca cambia nada."""
    out: list[dict] = []
    sc = float(spec(doc).get("scale", 1) or 1)
    vm = view_distance_m(doc)
    if vm:
        need, letter = distance_ppi(vm), distance_letter_mm(vm)
        out.append(_issue(INFO, "view_distance",
                          f"Se mira a {coma(vm):g} m: a esa distancia el ojo distingue unos {need:.0f} ppp (agudeza visual "
                          f"normal, 1 minuto de arco) y se lee bien una mayúscula de {letter:.0f} mm (regla habitual "
                          f"de rotulación: 1 pulgada por cada 10 pies). Son cifras de partida: manda lo que diga tu "
                          f"taller."))
    for i in range(len(doc["pages"])):
        hems = tech_elements(doc, i, ("hem",))
        w, h = FM.page_size(doc, doc["pages"][i])
        for el in artwork_elements(doc, i):
            nm = el.get("name") or el.get("text", "")[:20] or el.get("type")
            if vm and el.get("type") == "image" and not FR_is_vector(doc, el):
                dpi = effective_dpi(doc, el, cache)
                if dpi is not None and dpi < need:
                    out.append(_issue(WARNING, "view_dpi",
                                      f"Página {i + 1}: «{nm}» a {dpi:.0f} ppp reales; a {coma(vm):g} m el ojo distingue "
                                      f"≈ {need:.0f} ppp y se notará (cifra de la agudeza visual; manda tu taller).",
                                      i, el["id"]))
            if vm and el.get("type") == "text":
                cap = px_to_mm(doc, float(el.get("size", 12))) * sc * CAP_HEIGHT
                if cap < letter:
                    out.append(_issue(WARNING, "view_text",
                                      f"Página {i + 1}: «{nm}» con mayúsculas de ≈ {cap:.0f} mm; a {coma(vm):g} m se leen "
                                      f"bien desde ≈ {letter:.0f} mm (regla habitual de rotulación; manda tu taller).",
                                      i, el["id"]))
            if hems and el.get("type") in ("text", "vector", "path", "qr", "image"):
                x0, y0, x1, y1 = el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]
                for hm in hems:
                    side = hm.get("hem_side")
                    d = mm_to_px(doc, float(hm.get("hem_mm", 0)) / sc)
                    if not side or d <= 0:
                        continue
                    hit = {"t": y0 < d, "b": y1 > h - d, "l": x0 < d, "r": x1 > w - d}[side]
                    if hit and el.get("type") != "image":
                        out.append(_issue(WARNING, "hem", f"Página {i + 1}: «{nm}» cae en el doblez del dobladillo "
                                                          f"({coma(hm.get('hem_mm', 0)):g} mm): no se verá.", i, el["id"]))
                        break
    return out


def FR_is_vector(doc: dict, el: dict) -> bool:
    rec = doc.get("assets", {}).get(el.get("asset") or "")
    return bool(rec) and rec.get("kind") in ("vector", "design")


def report_text(doc: dict, profile: dict, issues: list[dict]) -> str:
    s = summary(issues)
    lines = [f"Preflight · {doc.get('name', '')}", f"Perfil: {profile.get('name')}",
             f"Fecha: {time.strftime('%Y-%m-%d %H:%M')}",
             f"{s[ERROR]} errores, {s[WARNING]} avisos, {s[INFO]} recomendaciones", ""]
    for it in issues:
        lines.append(f"[{LEVELS[it['level']]}] {it['message']}")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ exportación: PDF de imprenta

EXPORTS = {"pdf": "PDF de imprenta (alta resolución, con TrimBox/BleedBox)",
           "pdfx4": "PDF/X-4 — no disponible: requiere OutputIntent y validación independiente",
           "pdfx1a": "PDF/X-1a — no disponible: requiere OutputIntent y validación independiente",
           "svg": "SVG", "eps": "EPS (capas técnicas)", "tiff": "TIFF", "png": "PNG", "jpg": "JPEG",
           "dxf": "DXF (capas técnicas, mm)", "zip": "Paquete de producción (ZIP)"}
AVAILABLE = {"pdf", "svg", "eps", "tiff", "png", "jpg", "dxf", "zip"}


# ------------------------------------------------------------------ paños (gran formato)
# Común a FLOW y SIGNAGE (sin Qt): una pieza más ancha que el rollo se parte en paños iguales. Todo en mm reales.
# Lo pone el taller en su perfil (`profile["panels"]`), y el documento puede cambiarlo (`spec(doc)["panels"]`):
#   roll_mm      ancho útil de impresión del rollo (None = sin decir: no se parte nada)
#   overlap_mm   solape entre paños vecinos
#   overlap_print "both" = el solape lleva la imagen en los dos paños; "one" = solo en el de encima (el de debajo
#                deja esa franja sin tinta)
#   excess_mm    material de más alrededor de cada paño para colocarlo (entra en el ancho útil)
#   direction    "auto" (los menos paños), "v" (tiras verticales: se parte el ancho) o "h" (se parte el alto)
PANEL_SLUG_MM = 12.0     # margen fuera del paño para su número y sus marcas (nunca dentro del área útil)


def panel_settings(profile: dict, doc: dict | None = None) -> dict:
    """Los ajustes de paños en vigor: los del perfil del taller y encima los del documento."""
    out = dict(PANEL_DEFAULTS)
    out.update({k: v for k, v in (profile.get("panels") or {}).items() if k in PANEL_DEFAULTS})
    if doc is not None:
        out.update({k: v for k, v in (spec(doc).get("panels") or {}).items() if k in PANEL_DEFAULTS})
    return out


def panel_plan(w_mm: float, h_mm: float, settings: dict, bleed_mm: float = 0.0) -> dict:
    """Reparte una pieza de `w_mm`×`h_mm` (el corte, en mm reales) en paños.

    → {"ok", "reason", "direction" v|h, "count", "panels": [{n, label, x, y, w, h (lo que se imprime: con el
    sangrado de fuera, el solape y el material de más, respecto a la esquina del corte), "blank" (franja sin tinta
    con overlap_print «one», o None), "join_before"/"join_after" (posición de la unión en el eje partido)}],
    "notes"}. Paños iguales; sin el ancho del rollo no se parte (ok False y el motivo)."""
    st = dict(PANEL_DEFAULTS, **{k: v for k, v in settings.items() if k in PANEL_DEFAULTS})
    roll, ov = st.get("roll_mm"), float(st.get("overlap_mm") or 0.0)
    ex = float(st.get("excess_mm") or 0.0)
    out = {"ok": False, "reason": "", "direction": "", "count": 0, "panels": [], "notes": []}
    if not roll:
        out["reason"] = "Falta el ancho útil del rollo: ponlo en el perfil de tu taller (lo decide el taller)."
        return out
    useful = float(roll) - 2 * ex
    if useful <= ov:
        out["reason"] = (f"El solape ({coma(ov):g} mm) y el material de más ({coma(ex):g} mm por lado) no caben en el ancho "
                         f"útil del rollo ({coma(float(roll)):g} mm).")
        return out
    full_w, full_h = w_mm + 2 * bleed_mm, h_mm + 2 * bleed_mm

    def count(length):
        return 1 if length <= useful + 1e-6 else math.ceil((length - ov) / (useful - ov) - 1e-9)
    d = st.get("direction") or "auto"
    if d == "auto":
        nv, nh = count(full_w), count(full_h)
        d = "v" if nv <= nh else "h"
    L = full_w if d == "v" else full_h
    n = count(L)
    P = (L + (n - 1) * ov) / n if n > 1 else L          # ancho de cada paño (sin el material de más)
    panels = []
    for k in range(n):
        a = -bleed_mm + k * (P - ov)
        lo, hi = a - ex, a + P + ex
        blank = None
        if st.get("overlap_print") == "one" and k < n - 1:
            blank = (a + P - ov, a + P)                  # lo tapa el paño siguiente
        if d == "v":
            rect = (lo, -bleed_mm - ex, hi - lo, full_h + 2 * ex)
        else:
            rect = (-bleed_mm - ex, lo, full_w + 2 * ex, hi - lo)
        panels.append({"n": k + 1, "label": f"{k + 1}/{n}", "x": rect[0], "y": rect[1], "w": rect[2],
                       "h": rect[3], "blank": blank, "join_before": a + ov if k else None,
                       "join_after": a + P - ov if k < n - 1 else None})
    out.update(ok=True, direction=d, count=n, panels=panels, piece_mm=P)
    if n == 1:
        out["notes"].append("Cabe en un solo paño.")
    else:
        out["notes"].append(f"{n} paños de {P:.0f} mm{' + ' + format(2 * ex, 'g') + ' mm de más' if ex else ''} "
                            f"({'tiras verticales' if d == 'v' else 'tiras horizontales'}), solape de {coma(ov):g} mm "
                            + ("con imagen en los dos paños." if st.get('overlap_print') != 'one'
                               else "con imagen solo en el de encima."))
    return out


def _mirror(p, doc: dict, i: int) -> None:
    """Con `spec(doc)["mirror"]` (vinilo pegado por dentro del cristal) el arte sale reflejado de izquierda a
    derecha. Se llama con el pintor en px de la página y después de recortar."""
    if spec(doc).get("mirror"):
        p.translate(FM.page_size(doc, doc["pages"][i])[0], 0)
        p.scale(-1, 1)


# ------------------------------------------------------------------ acabados de gran formato

def signage_settings(profile: dict) -> dict:
    return dict(SIGNAGE_DEFAULTS, **{k: float(v) for k, v in (profile.get("signage") or {}).items()
                                     if k in SIGNAGE_DEFAULTS and v is not None})


def add_hem(doc: dict, i: int, hem_mm: float, sides: str = "tblr") -> list[dict]:
    """Dobladillo: una línea técnica «hem» a `hem_mm` del corte en cada lado de `sides` (t, b, l, r). Lo que quede
    entre la línea y el borde se dobla: el preflight avisa del texto o del logo que caiga ahí."""
    w, h = FM.page_size(doc, doc["pages"][i])
    d = mm_to_px(doc, hem_mm / float(spec(doc).get("scale", 1) or 1))
    out = []
    for sd in sides:
        if sd in "tb":
            e = add_tech_line(doc, i, "hem", "h", d if sd == "t" else h - d)
        elif sd in "lr":
            e = add_tech_line(doc, i, "hem", "v", d if sd == "l" else w - d)
        else:
            continue
        e["hem_side"], e["hem_mm"] = sd, float(hem_mm)
        out.append(e)
    return out


def eyelet_positions(w_mm: float, h_mm: float, inset_mm: float, every_mm: float, sides: str = "tblr"
                     ) -> list[tuple[float, float]]:
    """Centros de los ojales (mm reales, desde la esquina del corte): uno en cada esquina a `inset_mm` de los bordes
    y repartidos por igual en cada lado de `sides` sin pasar de `every_mm` entre dos. Sin repetir esquinas."""
    pts: list[tuple[float, float]] = []
    x0, y0, x1, y1 = inset_mm, inset_mm, w_mm - inset_mm, h_mm - inset_mm
    if x1 < x0 or y1 < y0:
        return []

    def along(a, b, fixed, horiz):
        n = max(1, math.ceil((b - a) / max(every_mm, 1e-6) - 1e-9))
        for k in range(n + 1):
            t = a + (b - a) * k / n
            pts.append((t, fixed) if horiz else (fixed, t))
    if "t" in sides:
        along(x0, x1, y0, True)
    if "b" in sides:
        along(x0, x1, y1, True)
    if "l" in sides:
        along(y0, y1, x0, False)
    if "r" in sides:
        along(y0, y1, x1, False)
    seen, out = set(), []
    for x, y in pts:
        key = (round(x, 3), round(y, 3))
        if key not in seen:
            seen.add(key)
            out.append((x, y))
    return out


def add_eyelets(doc: dict, i: int, d_mm: float, inset_mm: float, every_mm: float, sides: str = "tblr"
                ) -> list[dict]:
    """Ojales como círculos técnicos «eyelet» (mm reales; con escala se pasan al documento)."""
    sc = float(spec(doc).get("scale", 1) or 1)
    tw, th = trim_mm(doc, i, real=True)
    r = d_mm / 2
    out = []
    for cx, cy in eyelet_positions(tw, th, inset_mm, every_mm, sides):
        x, y = mm_to_px(doc, (cx - r) / sc), mm_to_px(doc, (cy - r) / sc)
        dd = mm_to_px(doc, d_mm / sc)
        out.append(add_tech_shape(doc, i, "eyelet", "ellipse", x, y, dd, dd))
    return out


def _slug_mm(marks: bool, bleed_mm: float) -> float:
    return bleed_mm + (8.0 if marks else 0.0)


def export_print_pdf(doc: dict, path: str, cache, profile: dict, pages: list[int] | None = None,
                     marks: bool | None = None, cmyk: bool | None = None, res: int | None = None,
                     outline_text: bool | None = None, progress=None) -> dict:
    """PDF de imprenta. `progress(hechas, total)` tras cada página: si devuelve False, se para sin dejar archivo (None). El arte sin las capas técnicas; páginas con su tamaño (la cubierta, la suya); sangrado
    del perfil; marcas de corte y de plegado fuera del corte. Devuelve la inspección del archivo escrito."""
    from PySide6.QtCore import QLineF, QMarginsF, QPointF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QColor, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen
    ex = profile.get("export", {})
    marks = ex.get("marks", True) if marks is None else marks
    cmyk = (profile.get("color") == "cmyk") if cmyk is None else cmyk
    res = int(res or ex.get("pdf_res", 300))
    outline_text = ex.get("outline_text", False) if outline_text is None else outline_text
    idx = list(range(len(doc["pages"]))) if pages is None else pages
    bleed_mm = px_to_mm(doc, doc["layout"].get("bleed", 0.0))
    slug = _slug_mm(marks, bleed_mm)
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(res)
    w.setCreator("PhootFlow Flow · motor de producción")
    w.setTitle(doc.get("name", ""))
    if cmyk and hasattr(w, "setColorModel"):
        w.setColorModel(QPdfWriter.ColorModel.CMYK)
    boxes = []
    p = None
    for n, i in enumerate(idx):
        if progress and progress(n, len(idx)) is False:
            if p is not None:
                p.end()
            del w
            try:
                os.remove(tmp)
            except OSError:
                pass
            return None
        tw, th = trim_mm(doc, i, real=False)
        pw, ph = tw + 2 * slug, th + 2 * slug
        lay = QPageLayout(QPageSize(QSizeF(pw, ph), QPageSize.Millimeter, "", QPageSize.ExactMatch),
                          QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
        if n == 0:
            w.setPageLayout(lay)
            p = QPainter(w)
        else:
            w.setPageLayout(lay)
            w.newPage()
        boxes.append((pw, ph, tw, th, slug, bleed_mm))
        dev_mm = res / MM_PER_IN
        k = res / doc.get("dpi", G.PRINT_DPI)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.save()
        p.translate(slug * dev_mm, slug * dev_mm)
        p.scale(k, k)
        bpx = doc["layout"].get("bleed", 0.0)
        p.setClipRect(QRectF(-bpx, -bpx, FM.page_size(doc, doc["pages"][i])[0] + 2 * bpx,
                             FM.page_size(doc, doc["pages"][i])[1] + 2 * bpx))
        _mirror(p, doc, i)
        els = artwork_elements(doc, i)
        if outline_text:
            els = [G.outline_text_el(e) if e.get("type") == "text" else e for e in els]
        if spec(doc).get("extend_bleed") and bpx > 0:   # solo si el usuario lo eligió
            els = G.bleed_elements(dict(FM.page_view(doc, i), elements=els), bpx)
        import flow_render as FR
        FR.paint_page(p, doc, i, cache, img_px=k, bleed=bpx, max_img=16000, elements=els)
        p.restore()
        if marks:
            pen = QPen(QColor(0, 0, 0), 0.25 / 72 * res)
            p.setPen(pen)
            off, ln = max(bleed_mm, 3.0), 5.0
            for cx in (slug, slug + tw):
                for cy in (slug, slug + th):
                    sx = -1 if cx == slug else 1
                    sy = -1 if cy == slug else 1
                    p.drawLine(QLineF(QPointF((cx + sx * off) * dev_mm, cy * dev_mm),
                                      QPointF((cx + sx * (off + ln)) * dev_mm, cy * dev_mm)))
                    p.drawLine(QLineF(QPointF(cx * dev_mm, (cy + sy * off) * dev_mm),
                                      QPointF(cx * dev_mm, (cy + sy * (off + ln)) * dev_mm)))
            # marcas de plegado/hendido: trazos discontinuos fuera del corte en cada línea técnica recta
            fold_pen = QPen(QColor(0, 0, 0), 0.25 / 72 * res, Qt.DashLine)
            p.setPen(fold_pen)
            for e in tech_elements(doc, i, ("fold", "crease")):
                if e.get("shape") != "line":
                    continue
                cxp, cyp = e["x"] + e["w"] / 2, e["y"] + e["h"] / 2
                vertical = abs(abs(e.get("rot", 0.0)) % 180 - 90) < 1
                if vertical:
                    x = slug + px_to_mm(doc, cxp)
                    for y0, y1 in ((slug - off - ln, slug - off), (slug + th + off, slug + th + off + ln)):
                        p.drawLine(QLineF(QPointF(x * dev_mm, y0 * dev_mm), QPointF(x * dev_mm, y1 * dev_mm)))
                else:
                    y = slug + px_to_mm(doc, cyp)
                    for x0, x1 in ((slug - off - ln, slug - off), (slug + tw + off, slug + tw + off + ln)):
                        p.drawLine(QLineF(QPointF(x0 * dev_mm, y * dev_mm), QPointF(x1 * dev_mm, y * dev_mm)))
            p.setPen(pen)
            f = p.font()
            f.setPixelSize(max(1, int(2.0 * dev_mm)))
            p.setFont(f)
            sc = float(spec(doc).get("scale", 1))
            info = (f"{doc.get('name', '')} · pág. {i + 1}/{len(doc['pages'])} · {coma(tw * sc):.1f}×{coma(th * sc):.1f} mm"
                    + (f" (a escala 1:{coma(sc):g})" if sc != 1 else "") + f" · sangrado {coma(bleed_mm * sc):g} mm · "
                    + ("CMYK" if cmyk else "RGB") + f" · {profile.get('name', '')}"
                    + (" · ESPEJO (vinilo por dentro del cristal)" if spec(doc).get("mirror") else ""))
            if slug - bleed_mm > 3:
                p.drawText(QRectF((slug + 6) * dev_mm, 0.5 * dev_mm, max(1.0, tw - 12) * dev_mm,
                                  (slug - bleed_mm - 1) * dev_mm), Qt.AlignLeft | Qt.AlignVCenter, info)
    if p is not None:
        p.end()
    pt = PT_PER_MM
    add_page_boxes(tmp, [((s - b) * pt, (s - b) * pt, (pw - s + b) * pt, (ph - s + b) * pt,
                          s * pt, s * pt, (pw - s) * pt, (ph - s) * pt) for pw, ph, tw, th, s, b in boxes])
    import pdf_cmyk as _PC
    _PC.fix_gradient_alpha(tmp)            # opacidad de los degradados (fallo de Qt), también en RGB
    icc = pdf_icc(doc, profile) if cmyk else ""
    note = ""
    if icc:   # colores, degradados y fotos con el perfil del fabricante; grises en solo K (pdf_cmyk)
        import pdf_cmyk
        note = pdf_cmyk.safe_apply(tmp, icc)
    os.replace(tmp, path)
    rep = inspect_pdf(path)
    rep["cmyk_note"] = note     # "" = con el perfil (o sin perfil); si no, el aviso: va con la fórmula
    return rep


def _stamp(p, text: str, r, mm: float) -> None:
    """`text` en diagonal y repetido por todo `r`; `mm` = lo que ocupa un milímetro real."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen
    f = QFont("Arial")
    f.setBold(True)
    f.setPixelSize(100)
    word = QPainterPath()
    word.addText(QPointF(0, 0), f, text)
    b = word.boundingRect()
    size = min(max(r.width(), r.height()) * .6, 1500 * mm)               # de largo, sobre el paño; como mucho 1,5 m
    k = size / max(b.width(), 1.0)
    p.save()
    p.setClipRect(r)
    p.setPen(QPen(QColor(255, 255, 255), max(1.0, 3 * mm) / k))
    p.setBrush(QColor(200, 30, 40))
    y, n = r.top(), 0
    while y < r.bottom() + size:
        x = r.left() - (size / 2 if n % 2 else 0)
        while x < r.right():
            p.save()
            p.translate(x, y)
            p.rotate(-20)
            p.scale(k, k)
            p.drawPath(word)
            p.restore()
            x += size * 1.25
        y, n = y + size * .45, n + 1
    p.restore()


def export_panels_pdf(doc: dict, i: int, path: str, cache, profile: dict, settings: dict | None = None,
                      cmyk: bool | None = None, res: int | None = None, mark: str = "") -> dict:
    """La página `i` partida en paños: una página del PDF por paño, a su tamaño (en mm del documento: a escala
    1:N, como el PDF de imprenta). Lo vectorial sigue en vector (mismo pintor); número, marcas de corte y de unión
    van fuera del paño (TrimBox = lo que se imprime). Con «one», la franja de debajo del solape queda sin tinta.
    `mark` = un texto repetido encima de cada paño y en su número («PRUEBA…»), para lo que no se puede fabricar.
    Devuelve la inspección + "plan" + "cmyk_note"; sin ancho de rollo no escribe nada (ok False y el motivo)."""
    from PySide6.QtCore import QLineF, QMarginsF, QPointF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QColor, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen
    st = settings if settings is not None else panel_settings(profile, doc)
    sc = float(spec(doc).get("scale", 1) or 1)
    tw, th = trim_mm(doc, i, real=False)
    bleed_mm = px_to_mm(doc, doc["layout"].get("bleed", 0.0))
    plan = panel_plan(tw * sc, th * sc, st, bleed_mm * sc)
    if not plan["ok"]:
        return {"ok": False, "errors": [plan["reason"]], "plan": plan, "pages": 0, "cmyk_note": ""}
    ex = profile.get("export", {})
    cmyk = (profile.get("color") == "cmyk") if cmyk is None else cmyk
    res = int(res or ex.get("pdf_res", 300))
    slug = PANEL_SLUG_MM / sc if sc > 1 else PANEL_SLUG_MM
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(res)
    w.setCreator("PhootFlow Flow · paños de gran formato")
    w.setTitle(doc.get("name", ""))
    if cmyk and hasattr(w, "setColorModel"):
        w.setColorModel(QPdfWriter.ColorModel.CMYK)
    dev_mm = res / MM_PER_IN
    k = res / doc.get("dpi", G.PRINT_DPI)
    mm_px = mm_to_px(doc, 1.0)
    bpx = doc["layout"].get("bleed", 0.0)
    boxes, p = [], None
    import flow_render as FR
    for n, pn in enumerate(plan["panels"]):
        x, y, pw_, ph_ = (v / sc for v in (pn["x"], pn["y"], pn["w"], pn["h"]))   # mm del documento
        pw, ph = pw_ + 2 * slug, ph_ + 2 * slug
        lay = QPageLayout(QPageSize(QSizeF(pw, ph), QPageSize.Millimeter, "", QPageSize.ExactMatch),
                          QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
        w.setPageLayout(lay)
        if n == 0:
            p = QPainter(w)
        else:
            w.newPage()
        boxes.append((pw, ph, slug))
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.save()
        p.translate((slug - x) * dev_mm, (slug - y) * dev_mm)
        p.scale(k, k)
        clip = QPainterPath()
        clip.addRect(QRectF(x * mm_px, y * mm_px, pw_ * mm_px, ph_ * mm_px))
        pg_w, pg_h = FM.page_size(doc, doc["pages"][i])
        art = QPainterPath()
        art.addRect(QRectF(-bpx, -bpx, pg_w + 2 * bpx, pg_h + 2 * bpx))
        clip = clip.intersected(art)
        if pn["blank"]:
            a, b = (v / sc * mm_px for v in pn["blank"])
            strip = QPainterPath()
            strip.addRect(QRectF(a, -1e7, b - a, 2e7) if plan["direction"] == "v" else QRectF(-1e7, a, 2e7, b - a))
            clip = clip.subtracted(strip)
        p.setClipPath(clip)
        _mirror(p, doc, i)
        FR.paint_page(p, doc, i, cache, img_px=k, bleed=bpx, max_img=16000, elements=artwork_elements(doc, i))
        p.restore()
        if mark:
            _stamp(p, mark, QRectF(slug * dev_mm, slug * dev_mm, pw_ * dev_mm, ph_ * dev_mm), dev_mm / max(sc, 1.0))
        # fuera del paño: marcas de corte, uniones y el número
        pen = QPen(QColor(0, 0, 0), 0.25 / 72 * res)
        p.setPen(pen)
        off, ln = 2.0 / max(sc, 1) if sc > 1 else 2.0, slug * 0.4
        x0, y0, x1, y1 = slug, slug, slug + pw_, slug + ph_
        for cx in (x0, x1):
            for cy in (y0, y1):
                sx = -1 if cx == x0 else 1
                sy = -1 if cy == y0 else 1
                p.drawLine(QLineF(QPointF((cx + sx * off) * dev_mm, cy * dev_mm),
                                  QPointF((cx + sx * (off + ln)) * dev_mm, cy * dev_mm)))
                p.drawLine(QLineF(QPointF(cx * dev_mm, (cy + sy * off) * dev_mm),
                                  QPointF(cx * dev_mm, (cy + sy * (off + ln)) * dev_mm)))
        p.setPen(QPen(QColor(0, 0, 0), 0.25 / 72 * res, Qt.DashLine))
        for j in ("join_before", "join_after"):     # dónde se monta el paño vecino
            if pn[j] is None:
                continue
            t = pn[j] / sc - (x if plan["direction"] == "v" else y) + slug
            if plan["direction"] == "v":
                for a, b in ((y0 - off - ln, y0 - off), (y1 + off, y1 + off + ln)):
                    p.drawLine(QLineF(QPointF(t * dev_mm, a * dev_mm), QPointF(t * dev_mm, b * dev_mm)))
            else:
                for a, b in ((x0 - off - ln, x0 - off), (x1 + off, x1 + off + ln)):
                    p.drawLine(QLineF(QPointF(a * dev_mm, t * dev_mm), QPointF(b * dev_mm, t * dev_mm)))
        p.setPen(pen)
        f = p.font()
        f.setPixelSize(max(1, int(min(slug * 0.35, 4.0) * dev_mm)))
        f.setBold(True)
        p.setFont(f)
        nb = [str(pn["n"] - 1)] if pn["n"] > 1 else []
        na = [str(pn["n"] + 1)] if pn["n"] < plan["count"] else []
        info = (f"PAÑO {pn['label']}" + (f"  ← {nb[0]}" if nb else "") + (f"  {na[0]} →" if na else "")
                + f"  ·  {doc.get('name', '')} · pág. {i + 1} · {pn['w']:.0f}×{pn['h']:.0f} mm"
                + (f" (a escala 1:{coma(sc):g})" if sc != 1 else "") + f" · solape {coma(float(st.get('overlap_mm') or 0)):g} mm"
                + (" · ESPEJO" if spec(doc).get("mirror") else ""))
        info = f"{mark}  ·  {info}" if mark else info
        p.drawText(QRectF((slug + off + ln) * dev_mm, 0, max(1.0, pw_ - 2 * (off + ln)) * dev_mm,
                          (slug - 1) * dev_mm), Qt.AlignLeft | Qt.AlignVCenter, info)
    if p is not None:
        p.end()
    pt = PT_PER_MM
    add_page_boxes(tmp, [(s * pt, s * pt, (pw - s) * pt, (ph - s) * pt, s * pt, s * pt, (pw - s) * pt,
                          (ph - s) * pt) for pw, ph, s in boxes])
    import pdf_cmyk as _PC
    _PC.fix_gradient_alpha(tmp)            # opacidad de los degradados (fallo de Qt), también en RGB
    icc = pdf_icc(doc, profile) if cmyk else ""
    note = ""
    if icc:
        import pdf_cmyk
        note = pdf_cmyk.safe_apply(tmp, icc)
    os.replace(tmp, path)
    rep = inspect_pdf(path)
    rep.update(plan=plan, cmyk_note=note)
    return rep


def pdf_icc(doc: dict, profile: dict) -> str:
    """El perfil CMYK con que sale el PDF: el del documento o el del fabricante, solo si es CMYK y se lee."""
    icc = spec(doc).get("icc") or profile.get("icc") or ""
    info = icc_info(icc) if icc else {}
    return icc if info.get("ok") and info.get("space") == "CMYK" else ""


# ------------------------------------------------------------------ PDF: cajas e inspección (sin librerías)

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")


def _xref(data: bytes) -> tuple[dict, dict, int]:
    """(objetos {num: offset}, trailer {clave: valor bruto}, offset del xref) de un PDF con tablas clásicas
    (las escribe Qt). Sigue las /Prev de las actualizaciones incrementales."""
    m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", data[-1024:])
    if not m:
        raise ValueError("PDF sin startxref al final")
    start = int(m.group(1))
    offs: dict = {}
    trailer: dict = {}
    pos = start
    seen = set()
    while pos is not None and pos not in seen:
        seen.add(pos)
        if data[pos:pos + 4] != b"xref":
            raise ValueError(f"No hay tabla xref en el desplazamiento {pos}")
        q = pos + 4
        tpos = data.index(b"trailer", q)
        body = data[q:tpos].split()
        k = 0
        while k < len(body):
            first, count = int(body[k]), int(body[k + 1])
            k += 2
            for j in range(count):
                off, _gen, typ = body[k], body[k + 1], body[k + 2]
                k += 3
                if typ == b"n" and (first + j) not in offs:
                    offs[first + j] = int(off)
        tend = data.index(b">>", data.index(b"<<", tpos))
        tdict = data[data.index(b"<<", tpos) + 2:tend]
        for key, val in re.findall(rb"/(\w+)\s+([^/]+)", tdict):
            trailer.setdefault(key.decode(), val.strip())
        prev = re.search(rb"/Prev\s+(\d+)", tdict)
        pos = int(prev.group(1)) if prev else None
    return offs, trailer, start


def _obj_dict(data: bytes, off: int) -> tuple[int, bytes]:
    m = _OBJ.match(data, off)
    if not m:
        raise ValueError(f"Objeto ilegible en {off}")
    end = data.index(b"endobj", m.end())
    return int(m.group(1)), data[m.end():end].strip()


def _pages(data: bytes, offs: dict) -> list[tuple[int, bytes]]:
    out = []
    for num, off in sorted(offs.items(), key=lambda t: t[1]):
        try:
            n, body = _obj_dict(data, off)
        except ValueError:
            continue
        if re.search(rb"/Type\s*/Page\b", body) and b"stream" not in body[:body.find(b">>") + 2 if b">>" in body else 0]:
            out.append((n, body))
    return out


def add_page_boxes(path: str, boxes: list[tuple]) -> None:
    """Añade /BleedBox y /TrimBox a cada página con una actualización incremental (el PDF original queda
    intacto delante). `boxes[i]` = (bx0, by0, bx1, by1, tx0, ty0, tx1, ty1) en puntos."""
    with open(path, "rb") as f:
        data = f.read()
    offs, trailer, start = _xref(data)
    pages = _pages(data, offs)
    if len(pages) != len(boxes):
        raise ValueError(f"El PDF tiene {len(pages)} páginas y se esperaban {len(boxes)}")
    out = io.BytesIO()
    out.write(data if data.endswith(b"\n") else data + b"\n")
    new_offs = {}
    for (num, body), b in zip(pages, boxes):
        body = re.sub(rb"/(TrimBox|BleedBox)\s*\[[^\]]*\]", b"", body)
        cut = body.rindex(b">>")
        extra = (f"\n/BleedBox [{b[0]:.3f} {b[1]:.3f} {b[2]:.3f} {b[3]:.3f}]"
                 f"\n/TrimBox [{b[4]:.3f} {b[5]:.3f} {b[6]:.3f} {b[7]:.3f}]\n").encode()
        new_offs[num] = out.tell()
        out.write(f"{num} 0 obj\n".encode() + body[:cut] + extra + body[cut:] + b"\nendobj\n")
    xpos = out.tell()
    out.write(b"xref\n")
    for num in sorted(new_offs):
        out.write(f"{num} 1\n{new_offs[num]:010d} 00000 n \n".encode())
    size = max(int(trailer.get("Size", b"0").split()[0]), max(offs) + 1)
    tr = [f"/Size {size}", f"/Prev {start}"]
    for k in ("Root", "Info"):
        if k in trailer:
            tr.append(f"/{k} {trailer[k].decode()}")
    out.write(("trailer\n<< " + " ".join(tr) + f" >>\nstartxref\n{xpos}\n%%EOF\n").encode())
    tmp = path + ".boxes"
    with open(tmp, "wb") as f:
        f.write(out.getvalue())
    os.replace(tmp, path)


def inspect_pdf(path: str) -> dict:
    """Comprueba un PDF escrito: cabecera, tablas xref (cada desplazamiento apunta a su objeto), páginas,
    MediaBox/TrimBox/BleedBox, fuentes incrustadas, tintas planas y capas. No valida PDF/X."""
    with open(path, "rb") as f:
        data = f.read()
    rep = {"path": path, "ok": False, "version": "", "pages": 0, "page_sizes_pt": [], "trim_pt": [], "bleed_pt": [],
           "fonts_embedded": 0, "fonts_not_embedded": 0, "spots": [], "layers": [], "errors": []}
    m = re.match(rb"%PDF-(\d\.\d)", data)
    if not m:
        rep["errors"].append("no empieza por %PDF-")
        return rep
    rep["version"] = m.group(1).decode()
    try:
        offs, trailer, _ = _xref(data)
    except ValueError as e:
        rep["errors"].append(str(e))
        return rep
    for num, off in offs.items():
        mm = _OBJ.match(data, off)
        if not mm or int(mm.group(1)) != num:
            rep["errors"].append(f"xref: el objeto {num} no está en {off}")
    if "Root" not in trailer:
        rep["errors"].append("trailer sin /Root")

    def box(body, name):
        b = re.search(rb"/" + name + rb"\s*\[\s*([-\d.\s]+)\]", body)
        if not b:
            return None
        v = [float(x) for x in b.group(1).split()]
        return v if len(v) == 4 else None

    for _, body in _pages(data, offs):
        mb = box(body, b"MediaBox")
        if mb:
            rep["page_sizes_pt"].append((round(mb[2] - mb[0], 3), round(mb[3] - mb[1], 3)))
        rep["trim_pt"].append(box(body, b"TrimBox"))
        rep["bleed_pt"].append(box(body, b"BleedBox"))
    rep["pages"] = len(rep["page_sizes_pt"])
    rep["fonts_embedded"] = len(re.findall(rb"/FontFile[23]?\s+\d+\s+0\s+R", data))
    descs = len(re.findall(rb"/Type\s*/FontDescriptor", data))
    rep["fonts_not_embedded"] = max(0, descs - rep["fonts_embedded"])
    rep["spots"] = sorted({s.decode() for s in re.findall(rb"/Separation\s*/([^\s/\[\]]+)", data)})
    rep["layers"] = sorted({s.decode("latin-1") for s in re.findall(rb"/Type\s*/OCG\s*/Name\s*\(([^)]*)\)", data)})
    if not rep["pages"]:
        rep["errors"].append("sin páginas")
    rep["ok"] = not rep["errors"]
    return rep


# ------------------------------------------------------------------ capas técnicas: PDF, SVG, DXF

def _tech_paths(doc: dict, i: int, kinds=None) -> list[tuple[str, list[list[tuple[float, float]]], bool]]:
    """(tipo, polilíneas en mm de la página, cerrado) de cada elemento técnico; las curvas se aplanan a
    0,05 mm. Coordenadas con y hacia abajo desde la esquina superior izquierda del CORTE."""
    from PySide6.QtGui import QTransform
    out = []
    s = px_to_mm(doc, 1.0)
    for e in tech_elements(doc, i, kinds):
        if e.get("shape") == "line":
            t = G.element_transform(e)
            a, b = t.map(0.0, e["h"] / 2), t.map(e["w"], e["h"] / 2)
            out.append((e["tech"], [[(a[0] * s, a[1] * s), (b[0] * s, b[1] * s)]], False))
            continue
        path = _outline_qpath(e)
        if path is None or path.isEmpty():
            continue
        polys = path.toSubpathPolygons(QTransform.fromScale(s, s))
        lines = [[(pt.x(), pt.y()) for pt in poly] for poly in polys if poly.size() > 1]
        out.append((e["tech"], lines, True))
    if spec(doc).get("mirror"):           # vinilo por dentro del cristal: el corte, con el arte
        tw = trim_mm(doc, i, real=False)[0]
        out = [(k, [[(tw - x, y) for x, y in ln] for ln in lines], c) for k, lines, c in out]
    return out


def _outline_qpath(e: dict):
    """Contorno de un elemento técnico en coordenadas de página. Los trazados («vector») se toman enteros
    aunque no tengan relleno (`G.element_qpath` salta los subtrazados sin relleno)."""
    from PySide6.QtGui import QPainterPath, QTransform
    if e.get("type") != "vector":
        return G.element_qpath(e)
    vw, vh = e.get("viewbox", [1, 1])
    p = QPainterPath()
    for sp in e.get("paths", []):
        p.addPath(G._qpath(sp["d"], sp.get("rule", "evenodd")))
    p = QTransform.fromScale(e["w"] / max(vw, 1e-6), e["h"] / max(vh, 1e-6)).map(p)
    return G.element_transform(e).map(p)


def _spot_name(profile: dict, kind: str) -> str:
    """Nombre de la tinta plana de cada capa técnica: el que pida el taller (`profile["spots"]`; el corte también en
    `profile["cut"]["spot"]`, p. ej. «CutContour»), si no el de siempre."""
    own = (profile.get("spots") or {}).get(kind)
    if own:
        return own
    if kind == "cut":
        return profile.get("cut", {}).get("spot") or TECH["cut"][3]
    return TECH[kind][3]


def spot_names(profile: dict) -> dict:
    return {k: _spot_name(profile, k) for k in TECH}


# color CMYK con el que se ve cada tinta plana
TECH_ALT = {"cut": "0 1 0 0", "crease": "1 0 0 0", "perf": "0 0.4 1 0", "drill": "0.5 1 0 0", "fold": "1 0 1 0",
            "guide": "0 0 0 0.5", "die": "0 1 0.3 0", "hem": "1 0.4 0 0", "eyelet": "0 0.5 0.7 0.6"}
# Los `write_tech_*` escriben trazados en mm de donde vengan ([(tipo, polilíneas, cerrado)], como `_tech_paths`): los
# usan las capas técnicas de Flow y el corte de las planchas DTF (`dtf/cut.py`).


def export_tech_pdf(doc: dict, i: int, path: str, profile: dict) -> dict:
    """PDF vectorial con SOLO las capas técnicas de la página i, al tamaño del corte + sangrado: una capa PDF
    (OCG) y una tinta plana (Separation, alternativa CMYK) por tipo, con el nombre del perfil (p. ej.
    «CutContour»). Así lo leen los RIP de corte que esperan esa tinta. Escrito a mano, sin librerías."""
    tw, th = trim_mm(doc, i, real=False)
    return write_tech_pdf(_tech_paths(doc, i), tw, th, path, profile, px_to_mm(doc, doc["layout"].get("bleed", 0.0)),
                          doc.get("name", ""))


def write_tech_pdf(paths: list, tw: float, th: float, path: str, profile: dict, b: float = 0.0, name: str = "",
                   app: str = "Flow") -> dict:
    """El PDF de `export_tech_pdf` con trazados en mm (`b` = sangrado alrededor de tw × th)."""
    W, H = (tw + 2 * b) * PT_PER_MM, (th + 2 * b) * PT_PER_MM
    stroke = float(profile.get("cut", {}).get("stroke_pt", 0.25))
    groups: dict = {}
    for kind, lines, closed in paths:
        groups.setdefault(kind, []).append((lines, closed))
    objs: list[bytes] = []

    def add(o: bytes) -> int:
        objs.append(o)
        return len(objs)

    kinds = list(groups)
    cs_ids, oc_ids = {}, {}
    for k in kinds:
        fn = add(f"<< /FunctionType 2 /Domain [0 1] /C0 [0 0 0 0] /C1 [{TECH_ALT[k]}] /N 1 >>".encode())
        spot = re.sub(r"[^A-Za-z0-9_-]", "", _spot_name(profile, k)) or k
        cs_ids[k] = add(f"[/Separation /{spot} /DeviceCMYK {fn} 0 R]".encode())
        oc_ids[k] = add(f"<< /Type /OCG /Name ({TECH[k][0]}) >>".encode())
    ops = [f"{stroke:.3f} w 1 J 1 j".encode()]
    for n, k in enumerate(kinds):
        ops.append(f"/OC /oc{n} BDC /cs{n} CS 1 SCN".encode())
        dash = TECH[k][2]
        ops.append((f"[{' '.join(f'{d * PT_PER_MM:.3f}' for d in dash)}] 0 d" if dash else "[] 0 d").encode())
        for lines, closed in groups[k]:
            for poly in lines:
                pts = [((x + b) * PT_PER_MM, H - (y + b) * PT_PER_MM) for x, y in poly]
                seg = [f"{pts[0][0]:.3f} {pts[0][1]:.3f} m"] + [f"{x:.3f} {y:.3f} l" for x, y in pts[1:]]
                ops.append((" ".join(seg) + (" h S" if closed else " S")).encode())
        ops.append(b"EMC")
    content = b"\n".join(ops)
    cid = add(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
    res_cs = " ".join(f"/cs{n} {cs_ids[k]} 0 R" for n, k in enumerate(kinds))
    res_oc = " ".join(f"/oc{n} {oc_ids[k]} 0 R" for n, k in enumerate(kinds))
    pages_id = len(objs) + 2
    page_id = add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {W:.3f} {H:.3f}] "
                  f"/TrimBox [{b * PT_PER_MM:.3f} {b * PT_PER_MM:.3f} {W - b * PT_PER_MM:.3f} {H - b * PT_PER_MM:.3f}] "
                  f"/BleedBox [0 0 {W:.3f} {H:.3f}] /Contents {cid} 0 R "
                  f"/Resources << /ColorSpace << {res_cs} >> /Properties << {res_oc} >> >> >>".encode())
    assert add(f"<< /Type /Pages /Kids [{page_id} 0 R] /Count 1 >>".encode()) == pages_id
    ocs = " ".join(f"{oc_ids[k]} 0 R" for k in kinds)
    root = add(f"<< /Type /Catalog /Pages {pages_id} 0 R /OCProperties << /OCGs [{ocs}] /D << /Order [{ocs}] "
               f"/ON [{ocs}] >> >> >>".encode())
    info = add(f"<< /Producer (PhootFlow {app}) /Title ({re.sub(r'[()]', '', name)} - capas tecnicas) >>"
               .encode("latin-1", "replace"))
    out = io.BytesIO()
    out.write(b"%PDF-1.6\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for n, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + o + b"\nendobj\n")
    x = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for o in offs:
        out.write(f"{o:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root {root} 0 R /Info {info} 0 R >>\nstartxref\n{x}\n%%EOF\n"
              .encode())
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(out.getvalue())
    os.replace(tmp, path)
    return inspect_pdf(path)


def export_tech_svg(doc: dict, i: int, path: str, profile: dict) -> str:
    """SVG en mm con un grupo por capa técnica (id = nombre de tinta del perfil), origen en el corte."""
    return write_tech_svg(_tech_paths(doc, i), *trim_mm(doc, i, real=False), path, profile)


def write_tech_svg(paths: list, tw: float, th: float, path: str, profile: dict) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{tw:.3f}mm" height="{th:.3f}mm" '
           f'viewBox="0 0 {tw:.3f} {th:.3f}">']
    groups: dict = {}
    for kind, lines, closed in paths:
        groups.setdefault(kind, []).append((lines, closed))
    stroke_mm = float(profile.get("cut", {}).get("stroke_pt", 0.25)) / PT_PER_MM
    for k, items in groups.items():
        dash = TECH[k][2]
        da = f' stroke-dasharray="{" ".join(str(d) for d in dash)}"' if dash else ""
        out.append(f'  <g id="{_spot_name(profile, k)}" fill="none" stroke="{TECH[k][1]}" '
                   f'stroke-width="{stroke_mm:.3f}"{da}>')
        for lines, closed in items:
            for poly in lines:
                d = "M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in poly) + (" Z" if closed else "")
                out.append(f'    <path d="{d}"/>')
        out.append("  </g>")
    out.append("</svg>")
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, path)
    return path


def export_tech_dxf(doc: dict, i: int, path: str, profile: dict) -> str:
    """DXF R12 en mm (y hacia arriba, origen en la esquina inferior izquierda del corte): una capa por tipo
    con el nombre de tinta del perfil. Taladros circulares como CIRCLE. Geometría para el taller: la máquina
    concreta añade sus herramientas, velocidades y orden de corte."""
    tw, th = trim_mm(doc, i, real=False)
    circles = []
    for e in tech_elements(doc, i, ("drill", "eyelet")):
        if e.get("shape") == "ellipse" and abs(e["w"] - e["h"]) < 0.5:
            cx, cy = px_to_mm(doc, e["x"] + e["w"] / 2), px_to_mm(doc, e["y"] + e["h"] / 2)
            circles.append((e["tech"], tw - cx if spec(doc).get("mirror") else cx, cy, px_to_mm(doc, e["w"]) / 2))
    return write_tech_dxf(_tech_paths(doc, i), tw, th, path, profile, circles)


def write_tech_dxf(paths: list, tw: float, th: float, path: str, profile: dict, circles=()) -> str:
    """El DXF de `export_tech_dxf` con trazados en mm; `circles` = [(tipo, cx, cy, radio)] (los trazados de taladros y
    ojales no se escriben: van como CIRCLE)."""
    import export_formats as EF
    aci = {"cut": 6, "crease": 5, "perf": 30, "drill": 200, "fold": 3, "guide": 8, "die": 1, "hem": 150,
           "eyelet": 34}
    layers = list(dict.fromkeys(k for k, _, _ in paths))
    L = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "9", "$INSUNITS", "70", "4",
         "9", "$EXTMIN", "10", "0", "20", "0", "9", "$EXTMAX", "10", f"{tw:.3f}", "20", f"{th:.3f}", "0", "ENDSEC",
         "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", str(len(layers))]
    for k in layers:
        L += ["0", "LAYER", "2", _spot_name(profile, k), "70", "0", "62", str(aci[k]), "6", "CONTINUOUS"]
    L += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for kind, cx, cy, radius in circles:
        L += ["0", "CIRCLE", "8", _spot_name(profile, kind), "10", f"{cx:.4f}", "20", f"{th - cy:.4f}",
              "30", "0", "40", f"{radius:.4f}"]
    for kind, lines, closed in paths:
        if kind in ("drill", "eyelet"):
            continue
        for poly in lines:
            if closed and len(poly) > 2 and poly[0] == poly[-1]:
                poly = poly[:-1]
            L += ["0", "POLYLINE", "8", _spot_name(profile, kind), "66", "1", "70", "1" if closed else "0",
                  "10", "0", "20", "0", "30", "0"]
            for x, y in poly:
                L += ["0", "VERTEX", "8", _spot_name(profile, kind), "10", f"{x:.4f}", "20", f"{th - y:.4f}", "30", "0"]
            L += ["0", "SEQEND", "8", _spot_name(profile, kind)]
    L += ["0", "ENDSEC", "0", "EOF"]
    EF._write(path, ("\n".join(L) + "\n").encode("ascii"))
    return path


def export_tech_eps(doc: dict, i: int, path: str, profile: dict) -> str:
    """EPS con las capas técnicas como trazos CMYK (EPS no tiene capas: cada tipo va comentado)."""
    tw, th = trim_mm(doc, i, real=False)
    W, H = tw * PT_PER_MM, th * PT_PER_MM
    L = ["%!PS-Adobe-3.0 EPSF-3.0", f"%%BoundingBox: 0 0 {math.ceil(W)} {math.ceil(H)}",
         f"%%HiResBoundingBox: 0 0 {W:.3f} {H:.3f}", "%%Creator: PhootFlow Flow", "%%EndComments",
         f"{float(profile.get('cut', {}).get('stroke_pt', 0.25)):.3f} setlinewidth 1 setlinejoin"]
    for kind, lines, closed in _tech_paths(doc, i):
        L.append(f"% capa: {_spot_name(profile, kind)}")
        L.append(f"{TECH_ALT[kind]} setcmykcolor")
        for poly in lines:
            pts = [(x * PT_PER_MM, H - y * PT_PER_MM) for x, y in poly]
            L.append(f"newpath {pts[0][0]:.3f} {pts[0][1]:.3f} moveto " +
                     " ".join(f"{x:.3f} {y:.3f} lineto" for x, y in pts[1:]) + (" closepath" if closed else "") + " stroke")
    L += ["showpage", "%%EOF"]
    import export_formats as EF
    EF._write(path, ("\n".join(L) + "\n").encode("ascii"))
    return path


# ------------------------------------------------------------------ raster con ICC

def save_icc_raster(arr, path: str, icc: str, dpi: float = 300.0, quality: int = 95,
                    intent: str = "relative") -> str:
    """RGB(A) uint8 → CMYK del perfil ICC del fabricante con LittleCMS (sRGB de origen, intención relativa con
    compensación de punto negro) y el perfil incrustado. TIFF (LZW) o JPEG."""
    import numpy as np
    from PIL import Image, ImageCms
    info = icc_info(icc)
    if not info["ok"] or info["space"] != "CMYK":
        raise ValueError(f"El perfil ICC no es CMYK: {info.get('error') or info.get('space')}")
    a = np.asarray(arr)
    if a.ndim == 3 and a.shape[2] == 4:   # sin transparencia en CMYK: sobre blanco
        al = a[..., 3:4].astype(np.float32) / 255.0
        a = (a[..., :3].astype(np.float32) * al + 255.0 * (1 - al)).round().astype(np.uint8)
    im = Image.fromarray(np.ascontiguousarray(a[..., :3]), "RGB")
    src = ImageCms.createProfile("sRGB")
    dst = ImageCms.getOpenProfile(icc)
    flags = ImageCms.Flags.BLACKPOINTCOMPENSATION if hasattr(ImageCms, "Flags") else 0x2000
    intents = {"perceptual": 0, "relative": 1, "saturation": 2, "absolute": 3}
    t = ImageCms.buildTransform(src, dst, "RGB", "CMYK", renderingIntent=intents[intent], flags=flags)
    out = ImageCms.applyTransform(im, t)
    with open(icc, "rb") as f:
        icc_bytes = f.read()
    ext = os.path.splitext(path)[1].lower()
    tmp = path + ".part"
    if ext in (".tif", ".tiff"):
        out.save(tmp, "TIFF", compression="tiff_lzw", dpi=(dpi, dpi), icc_profile=icc_bytes)
    elif ext in (".jpg", ".jpeg"):
        out.save(tmp, "JPEG", quality=quality, dpi=(round(dpi), round(dpi)), icc_profile=icc_bytes, subsampling=0)
    else:
        raise ValueError("Con perfil ICC CMYK solo TIFF o JPEG")
    os.replace(tmp, path)
    return path


def inspect_raster(path: str) -> dict:
    from PIL import Image
    with Image.open(path) as im:
        icc = im.info.get("icc_profile")
        name = ""
        if icc:
            try:
                from PIL import ImageCms
                name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).strip()
            except Exception:
                name = "?"
        dpi = im.info.get("dpi") or (0, 0)
        return {"mode": im.mode, "size": im.size, "dpi": tuple(round(float(v)) for v in dpi), "icc": name}


# ------------------------------------------------------------------ paquete de producción

def export_package(doc: dict, folder: str, cache, profile: dict, include_assets: bool = False,
                   formats=("pdf",)) -> dict:
    """Carpeta + ZIP para el fabricante: arte (PDF y/o TIFF/JPEG por página), capas técnicas (PDF con tintas
    planas, SVG y DXF) si las hay, informe de preflight, inspección de cada archivo, perfil usado y, si se pide,
    copia de los recursos enlazados. Si el preflight tiene errores se exporta igual, pero el informe lo dice."""
    os.makedirs(folder, exist_ok=True)
    base = re.sub(r'[\\/:*?"<>|]+', "_", doc.get("name") or "documento").strip() or "documento"
    issues = preflight(doc, profile, cache, "pdf" if "pdf" in formats else formats[0])
    files, checks = [], {}
    if "pdf" in formats:
        p = os.path.join(folder, base + ".pdf")
        checks[os.path.basename(p)] = export_print_pdf(doc, p, cache, profile)
        files.append(p)
    icc = spec(doc).get("icc") or profile.get("icc")
    for fmt in ("tiff", "jpg"):
        if fmt in formats:
            for i in range(len(doc["pages"])):
                p = os.path.join(folder, f"{base}_p{i + 1:03d}.{'tif' if fmt == 'tiff' else 'jpg'}")
                scale = profile.get("export", {}).get("pdf_res", 300) / doc.get("dpi", G.PRINT_DPI)
                import flow_render as FR
                FR.export_raster(dict(doc, pages=doc["pages"]), i, p, cache, scale=scale,
                                 cmyk=profile.get("color") == "cmyk", icc=icc if profile.get("color") == "cmyk" else "",
                                 quality=int(profile.get("export", {}).get("jpeg_quality", 95)))
                checks[os.path.basename(p)] = inspect_raster(p)
                files.append(p)
    for i in range(len(doc["pages"])):
        if tech_elements(doc, i):
            stem = os.path.join(folder, f"{base}_tecnico_p{i + 1:03d}")
            checks[os.path.basename(stem + ".pdf")] = export_tech_pdf(doc, i, stem + ".pdf", profile)
            files += [stem + ".pdf", export_tech_svg(doc, i, stem + ".svg", profile),
                      export_tech_dxf(doc, i, stem + ".dxf", profile)]
    rp = os.path.join(folder, "preflight.txt")
    with open(rp, "w", encoding="utf-8") as f:
        f.write(report_text(doc, profile, issues))
        f.write("\nArchivos comprobados:\n")
        for n, c in checks.items():
            f.write(f"- {n}: {json.dumps(c, ensure_ascii=False, default=str)}\n")
        f.write("\nNo es un PDF/X validado. Confirma con el fabricante la prueba y sus especificaciones.\n")
    files.append(rp)
    pp = os.path.join(folder, "perfil_fabricante.json")
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=1)
    files.append(pp)
    assets = []
    if include_assets:
        import shutil
        ad = os.path.join(folder, "recursos")
        os.makedirs(ad, exist_ok=True)
        for rec in doc.get("assets", {}).values():
            if os.path.exists(rec.get("path", "")):
                dst = os.path.join(ad, os.path.basename(rec["path"]))
                shutil.copy2(rec["path"], dst)
                assets.append(dst)
    zp = os.path.join(os.path.dirname(folder.rstrip("\\/")) or folder, base + "_produccion.zip")
    tmp = zp + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files + assets:
            z.write(p, os.path.relpath(p, folder))
    os.replace(tmp, zp)
    return {"zip": zp, "files": files + assets, "issues": issues, "checks": checks}
