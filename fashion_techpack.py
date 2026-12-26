"""FASHION: ficha técnica en PDF de una prenda para el taller, según la técnica de estampado (sin ventanas).

Una ficha = un PDF A4 con:
1. Portada: proyecto, prenda, modelo, talla, tela (ficha del material), color por pieza, lavado y, si se dan, las
   imágenes de frente y espalda.
2. Medidas por talla (cm), con la talla elegida marcada.
3. Una página por zona de impresión (las de `fashion_dtf.zones`, las mismas que «Enviar a DTF»): la pieza dibujada a
   escala con el arte en su sitio, la zona marcada y acotada (distancia al escote y al centro), tamaño, colores,
   resolución y lo que la técnica pide de esa zona.
4. Notas de producción de la técnica y los avisos de toda la prenda.

Las comprobaciones son **orientativas**: avisan de lo que suele dar problemas con cada técnica (poca resolución para
DTF, demasiados colores para serigrafía, texto demasiado fino para bordado, tela que no admite sublimación). Las
puntadas del bordado son una estimación por superficie, no un picado.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen,
                           QPolygonF)

import fashion_design as DZ
import fashion_doc as FD
import fashion_dtf as FX
import fashion_garments as FG
import fashion_materials as MA
import fashion_pattern as P
from textos import coma

TECHNIQUES = {
    "dtf": {"name": "DTF (transfer de film)",
            "notes": ["Imprimir a 300 ppp a tamaño real; las zonas van como PNG con transparencia (y SVG/PDF si son "
                      "vectoriales).",
                      "Base blanca bajo los colores en prendas oscuras; en prendas blancas puede ir sin blanco.",
                      "Planchado orientativo: 150–160 °C, 10–15 s, presión media; despegar en frío o en caliente según "
                      "el film.",
                      "Los degradados y las fotos salen bien; evitar trazos de menos de 0,5 mm."]},
    "screen": {"name": "Serigrafía",
               "notes": ["Un fotolito y una pantalla por color; los colores se dan en la ficha de cada zona.",
                         "En prendas oscuras, base blanca (un color más).",
                         "Fotos y degradados: cuatricromía o separación simulada con trama; pedir prueba.",
                         "Trazo mínimo orientativo 0,3–0,5 mm según la malla."]},
    "embroidery": {"name": "Bordado",
                   "notes": ["Un hilo por color; las puntadas son una estimación por superficie (≈ 3 puntadas/mm² de "
                             "relleno), el picado las da exactas.",
                             "Bastidor habitual de hasta 30 × 35 cm por zona.",
                             "Texto de al menos 5 mm de alto y trazos de al menos 1 mm; las fotos no se bordan.",
                             "En punto fino, entretela por detrás."]},
    "sublimation": {"name": "Sublimación",
                    "notes": ["Solo en tejido de poliéster (o con mucho poliéster) y de color blanco o muy claro: la "
                              "tinta no cubre, tiñe.",
                              "Imprimir en espejo sobre papel de sublimación; planchado orientativo 190–200 °C, 45–60 s.",
                              "Admite fotos, degradados y estampados de pieza completa."]},
}
EMB_DENSITY = 3.0          # puntadas por mm² de relleno (estimación)
EMB_HOOP = (300.0, 350.0)  # mm
EMB_MIN_TEXT = 5.0         # mm de alto
SCREEN_MAX_COLORS = 6
DTF_MIN_DPI = 300.0
PAGE = (210.0, 297.0)      # A4 en mm
MARGIN = 15.0
DPI = 300


# ------------------------------------------------------------------ datos

def layer_colors(L: dict) -> list[str]:
    """Colores planos de una capa (los de una imagen no se cuentan: es «a todo color»)."""
    keys = {"shape": ("color", "color2") if L.get("grad", "none") != "none" else ("color",),
            "pattern": ("color", "color2"), "text": ("color", "outline", "outline2"), "trim": ("color", "color2")}
    if L["type"] == "stripes":
        cols = list(L.get("colors") or [])
    else:
        cols = [L.get(k) for k in keys.get(L["type"], ())]
    if L["type"] == "text":
        cols = [L.get("color")] + [c for c, w in ((L.get("outline"), L.get("outline_w")),
                                                    (L.get("outline2"), L.get("outline2_w"))) if c and w]
    if L["type"] == "trim" and L.get("motif", "solid") == "solid":
        cols = [L.get("color")]
    return [c.upper() for c in cols if isinstance(c, str) and c.startswith("#")]


def zone_info(g: dict, z: dict, technique: str, garment_color: str) -> dict:
    """Colores, imágenes, resolución y avisos de una zona para la técnica."""
    ls = [L for L in DZ.layers(g) if L["id"] in z["layers"]]
    colors = []
    for L in ls:
        for c in layer_colors(L):
            if c not in colors:
                colors.append(c)
    photos = [L for L in ls if L["type"] == "image" and not DZ.is_vector(L)]
    grads = [L for L in ls if L.get("grad", "none") != "none" or (L["type"] == "pattern" and L.get("pattern") == "camo")]
    w, h = z["bbox"][2] - z["bbox"][0], z["bbox"][3] - z["bbox"][1]
    dpi = FX.zone_min_dpi(g, z)
    warn = []
    extra = {}
    if technique == "dtf":
        if dpi is not None and dpi < DTF_MIN_DPI:
            warn.append(f"Resolución de {dpi:.0f} ppp a este tamaño: para DTF conviene {DTF_MIN_DPI:.0f} ppp.")
    elif technique == "screen":
        n = len(colors) + (1 if _dark(garment_color) and colors else 0)
        extra["screens"] = n
        if photos or grads:
            warn.append("Lleva fotos o degradados: hará falta cuatricromía o separación simulada.")
        if n > SCREEN_MAX_COLORS:
            warn.append(f"{n} pantallas: más de {SCREEN_MAX_COLORS} encarece mucho; reducir colores.")
    elif technique == "embroidery":
        if photos:
            warn.append("Las fotos no se pueden bordar: vectorizar o simplificar a pocos colores.")
        if w > EMB_HOOP[0] or h > EMB_HOOP[1]:
            warn.append(f"{coma(w / 10):.1f} × {coma(h / 10):.1f} cm no cabe en un bastidor habitual "
                        f"({EMB_HOOP[0] / 10:.0f} × {EMB_HOOP[1] / 10:.0f} cm).")
        for L in ls:
            if L["type"] == "text" and DZ.height_mm(L) < EMB_MIN_TEXT:
                warn.append(f"El texto «{L.get('text', '')[:20]}» mide {coma(DZ.height_mm(L)):.1f} mm de alto: "
                            f"menos de {EMB_MIN_TEXT:.0f} mm no se lee bordado.")
        extra["stitches"] = int(round(coverage_mm2(g, z) * EMB_DENSITY, -2))
    elif technique == "sublimation":
        pass                                       # la tela se comprueba una vez para toda la prenda
    return {"colors": colors, "photos": len(photos), "gradients": len(grads), "dpi": dpi, "size": (w, h),
            "warn": warn, **extra}


def coverage_mm2(g: dict, z: dict) -> float:
    """Superficie con tinta de la zona (mm²), medida en la composición a 25 ppp."""
    zz = dict(z, bbox=list(z["bbox"]))
    pieces = g.get("_pieces")
    piece = next((p for p in pieces if p["id"] == z["piece"]), None) if pieces else None
    if piece is None:
        return 0.0
    img = FX.render_zone(g, piece, zz, 25.0)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width(), 3]
    px_mm = 25.0 / 25.4
    return float((a > 128).sum()) / (px_mm * px_mm)


def _dark(hexc: str) -> bool:
    return QColor(hexc or "#FFFFFF").lightness() < 128


def garment_warnings(g: dict, defn: dict, technique: str) -> list[str]:
    out = []
    base = MA.resolve(g, defn, "front")
    if technique == "sublimation":
        if "polyester" not in base["material"] and base["material"] not in ("sport_knit", "sport_mesh", "technical"):
            out.append(f"La tela es {MA.material(base['material'])['name'].lower()}: la sublimación pide poliéster.")
        if QColor(base["color"]).lightness() < 200:
            out.append("La prenda no es blanca ni muy clara: la sublimación no cubre, solo tiñe.")
    if technique == "dtf" and _dark(base["color"]):
        out.append("Prenda oscura: los diseños necesitan base blanca.")
    return out


def summary(doc: dict, g: dict, defn: dict, technique: str, pieces: list | None = None) -> dict:
    """Todo lo que va en la ficha, sin pintar nada (para la ventana y las pruebas)."""
    if technique not in TECHNIQUES:
        raise ValueError(f"técnica desconocida «{technique}»")
    pieces = pieces or FD.garment_pieces(g, defn)
    g["_pieces"] = pieces
    try:
        base = MA.resolve(g, defn, "front")
        zs = FX.inked(g, pieces)                    # las mismas medidas que salen en DTF
        by = {p["id"]: p for p in pieces}
        zinfo = []
        for z in zs:
            t = FX.zone_tech(g, z) or technique     # la técnica elegida para ese arte manda (L["tech"])
            info = zone_info(g, z, t, base["color"])
            info.update(zone=z, technique=t, where=FX.describe_position(z, by[z["piece"]]),
                        position=FX.position(z, by[z["piece"]]))
            zinfo.append(info)
    finally:
        g.pop("_pieces", None)
    used = list(dict.fromkeys([technique] + [i["technique"] for i in zinfo]))
    if zinfo and technique not in [i["technique"] for i in zinfo]:
        used.remove(technique)
    return {"technique": technique, "techniques": used, "name": " + ".join(TECHNIQUES[t]["name"] for t in used),
            "project": doc.get("name", ""),
            "garment": g["name"], "model": defn.get("name", defn["id"]), "size": g["size"],
            "material": base["material"], "color": base["color"], "wash": (g.get("wash") or {}).get("id", "none"),
            "zones": zinfo, "warnings": [w for t in used for w in garment_warnings(g, defn, t)]
            + [f"{i['zone']['name']}: {w}" for i in zinfo for w in i["warn"]]
            + [f"Falta la imagen de «{n}»: no sale en la ficha." for n in DZ.missing_art(g)]
            + [f"El original de «{n}» ha cambiado: la ficha lleva la copia de antes." for n in DZ.changed_art(g)]}


# ------------------------------------------------------------------ PDF

class _Page:
    """Pintor en mm sobre una página A4 del PdfWriter (las fuentes en puntos, como siempre)."""

    def __init__(self, p: QPainter):
        self.p = p
        self.k = DPI / 25.4
        self.y = MARGIN

    def mm(self, x: float) -> float:
        return x * self.k

    def text(self, x, y, s, size=9.0, bold=False, color="#111111", w=None, align=Qt.AlignLeft) -> float:
        f = QFont("Arial")
        f.setPixelSize(max(1, int(round(size * DPI / 72))))   # puntos a la resolución de la página, en PDF y en imagen
        f.setBold(bold)
        self.p.setFont(f)
        self.p.setPen(QColor(color))
        w = w if w is not None else PAGE[0] - MARGIN - x
        r = QRectF(self.mm(x), self.mm(y), self.mm(w), self.mm(200))
        br = self.p.boundingRect(r, int(align) | Qt.TextWordWrap, s)
        self.p.drawText(r, int(align) | Qt.TextWordWrap, s)
        return br.height() / self.k

    def para(self, s, size=9.0, bold=False, color="#111111", gap=1.5, x=MARGIN) -> None:
        self.y += self.text(x, self.y, s, size, bold, color) + gap

    def rule(self) -> None:
        self.p.setPen(QPen(QColor("#BBBBBB"), self.mm(0.2)))
        self.p.drawLine(QPointF(self.mm(MARGIN), self.mm(self.y)), QPointF(self.mm(PAGE[0] - MARGIN), self.mm(self.y)))
        self.y += 3

    def swatch(self, x, y, c, size=4.0) -> None:
        self.p.setPen(QPen(QColor("#888888"), self.mm(0.15)))
        self.p.setBrush(QColor(c))
        self.p.drawRect(QRectF(self.mm(x), self.mm(y), self.mm(size), self.mm(size)))
        self.p.setBrush(Qt.NoBrush)


def _header(pg: _Page, s: dict, title: str) -> None:
    pg.y = MARGIN
    pg.text(MARGIN, pg.y, f"FICHA TÉCNICA · {s['name'].upper()}", 8, True, "#666666")
    pg.text(MARGIN, pg.y, f"{s['project']} · {s['garment']}", 8, False, "#666666", align=Qt.AlignRight)
    pg.y += 6
    pg.para(title, 16, True, gap=3)
    pg.rule()


def _draw_piece(pg: _Page, g: dict, piece: dict, box: QRectF, z: dict | None, color: str = "#F3F3F1") -> None:
    """La pieza a escala dentro de `box` (mm de la página), con su arte y la zona marcada y acotada."""
    x0, y0, x1, y1 = P.bbox(piece)
    sc = min(box.width() / (x1 - x0), box.height() / (y1 - y0))
    ox = box.x() + (box.width() - (x1 - x0) * sc) / 2
    oy = box.y() + (box.height() - (y1 - y0) * sc) / 2

    def to_page(pts):
        pts = np.asarray(pts, float).reshape(-1, 2)
        return np.c_[ox + (pts[:, 0] - x0) * sc, oy + (y1 - pts[:, 1]) * sc]

    p = pg.p
    o = to_page(P.outline(piece))
    poly = QPolygonF([QPointF(pg.mm(a), pg.mm(b)) for a, b in o])
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(poly)
    tex = DZ.render_piece(piece, DZ.layers(g), 3.0, g.get("_pieces"))
    if tex:
        img, (rx0, ry0, rx1, ry1) = tex
        tl = to_page([(rx0, ry1)])[0]
        p.drawImage(QRectF(pg.mm(tl[0]), pg.mm(tl[1]), pg.mm((rx1 - rx0) * sc), pg.mm((ry1 - ry0) * sc)), img)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#444444"), pg.mm(0.3)))
    p.drawPolygon(poly)
    if z is None:
        return
    zx0, zy0, zx1, zy1 = z["bbox"]
    a, b = to_page([(zx0, zy1)])[0], to_page([(zx1, zy0)])[0]
    p.setPen(QPen(QColor("#D0021B"), pg.mm(0.35), Qt.DashLine))
    p.drawRect(QRectF(pg.mm(a[0]), pg.mm(a[1]), pg.mm(b[0] - a[0]), pg.mm(b[1] - a[1])))
    # cotas: del escote (o del borde de arriba) al borde de arriba de la zona, y del centro de la pieza al de la zona
    pos = FX.position(z, piece)
    ref_y = zy1 + pos["below_mm"]
    cx = (zx0 + zx1) / 2
    p.setPen(QPen(QColor("#0B5FFF"), pg.mm(0.25)))
    t0, t1 = to_page([(cx, ref_y)])[0], to_page([(cx, zy1)])[0]
    p.drawLine(QPointF(pg.mm(t0[0]), pg.mm(t0[1])), QPointF(pg.mm(t1[0]), pg.mm(t1[1])))
    pg.text(t0[0] + 1.2, (t0[1] + t1[1]) / 2 - 2, f"{pos['below_mm'] / 10:.1f} cm".replace(".", ","), 7, True,
            "#0B5FFF", w=30)
    c0, c1 = to_page([(0.0, (zy0 + zy1) / 2)])[0], to_page([(cx, (zy0 + zy1) / 2)])[0]
    if abs(cx) >= 3:
        p.setPen(QPen(QColor("#0B5FFF"), pg.mm(0.25)))
        p.drawLine(QPointF(pg.mm(c0[0]), pg.mm(c0[1])), QPointF(pg.mm(c1[0]), pg.mm(c1[1])))
        pg.text(min(c0[0], c1[0]), c0[1] + 1, f"{abs(cx) / 10:.1f} cm".replace(".", ","), 7, True, "#0B5FFF", w=30)
    p.setPen(QPen(QColor("#999999"), pg.mm(0.15), Qt.DotLine))
    top, bot = to_page([(0.0, y1)])[0], to_page([(0.0, y0)])[0]
    if piece["id"] in ("front", "back"):
        p.drawLine(QPointF(pg.mm(top[0]), pg.mm(top[1])), QPointF(pg.mm(bot[0]), pg.mm(bot[1])))


def export(path: str, doc: dict, g: dict, defn: dict, technique: str, pieces: list | None = None,
           renders: list | None = None) -> dict:
    """Escribe la ficha en `path` (PDF) y devuelve el resumen (`summary`). `renders` = [(nombre, QImage)] opcional
    (frente y espalda) para la portada."""
    pieces = pieces or FD.garment_pieces(g, defn)
    s = summary(doc, g, defn, technique, pieces)
    buf = QBuffer()                                 # en memoria: un disco lleno no deja un PDF a medias
    buf.open(QIODevice.WriteOnly)
    pw = QPdfWriter(buf)
    pw.setResolution(DPI)
    pw.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    pw.setTitle(f"Ficha técnica · {s['garment']}")
    pw.setCreator("PhootFlow Fashion")
    p = QPainter(pw)
    try:
        _paint(p, pw.newPage, s, g, defn, technique, pieces, renders)
    finally:
        p.end()
    FX.write_file(path, bytes(buf.data()))
    return s


def preview(doc: dict, g: dict, defn: dict, technique: str, pieces: list | None = None, renders: list | None = None,
            width: int = 620) -> list[QImage]:
    """Las mismas páginas como imágenes de `width` px de ancho (para verlas en la ventana)."""
    pieces = pieces or FD.garment_pieces(g, defn)
    s = summary(doc, g, defn, technique, pieces)
    k = width / (PAGE[0] * DPI / 25.4)
    pages = []

    def new_image():
        img = QImage(width, int(round(width * PAGE[1] / PAGE[0])), QImage.Format_RGB32)
        img.fill(QColor("#FFFFFF"))
        pages.append(img)
        return img

    p = QPainter(new_image())
    p.scale(k, k)

    def next_page():
        p.end()
        p.begin(new_image())
        p.scale(k, k)
    try:
        _paint(p, next_page, s, g, defn, technique, pieces, renders)
    finally:
        p.end()
    return pages


def _paint(p: QPainter, new_page, s: dict, g: dict, defn: dict, technique: str, pieces: list, renders) -> None:
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    pg = _Page(p)
    g["_pieces"] = pieces
    try:
        # 1) portada
        _header(pg, s, s["garment"])
        rows = [("Proyecto", s["project"]), ("Modelo", s["model"]), ("Talla", s["size"]),
                ("Técnica", s["name"]), ("Fecha", time.strftime("%d/%m/%Y"))]
        for k, v in rows:
            pg.text(MARGIN, pg.y, k, 9, True, w=35)
            pg.text(MARGIN + 35, pg.y, v, 9)
            pg.y += 5
        pg.y += 2
        if renders:
            n = len(renders[:2])
            w = (PAGE[0] - 2 * MARGIN - 6 * (n - 1)) / n
            for i, (name, img) in enumerate(renders[:2]):
                h = w * img.height() / max(img.width(), 1)
                h = min(h, 95.0)
                ww = h * img.width() / max(img.height(), 1)
                x = MARGIN + i * (w + 6) + (w - ww) / 2
                p.drawImage(QRectF(pg.mm(x), pg.mm(pg.y), pg.mm(ww), pg.mm(h)), img)
                pg.text(MARGIN + i * (w + 6), pg.y + h + 1, name.capitalize(), 8, False, "#666666", w=w,
                        align=Qt.AlignHCenter)
            pg.y += 100
        pg.rule()
        pg.para("Tela", 11, True)
        pg.para(MA.material(s["material"])["name"], 9)
        for k, v in MA.tech_sheet(s["material"]):
            pg.text(MARGIN, pg.y, k, 8, True, w=35)
            pg.y += pg.text(MARGIN + 35, pg.y, v, 8) + 0.8
        pg.y += 2
        pg.para("Colores", 11, True)
        names = {pc["id"]: pc["name"] for pc in pieces}
        for pid in [pc["id"] for pc in pieces]:
            c = MA.resolve(g, defn, pid, next((pc.get("default_material") for pc in pieces if pc["id"] == pid), None))
            pg.swatch(MARGIN, pg.y, c["color"])
            pg.text(MARGIN + 6, pg.y, f"{names[pid]} · {c['color']} · {MA.material(c['material'])['name']}", 8)
            pg.y += 5
        if s["wash"] != "none":
            pg.para("Lavado: " + dict(FD.WASHES).get(s["wash"], s["wash"]), 9)
        # 2) medidas
        new_page()
        _header(pg, s, "Medidas por talla (cm)")
        table = FG.size_table(defn)
        keys = [(k, n) for k, n in FG.MEASURE_NAMES if k in table[0][1]]
        colw = (PAGE[0] - 2 * MARGIN - 62) / max(len(table), 1)
        pg.text(MARGIN, pg.y, "Medida", 8, True, w=62)
        for i, (size, _m) in enumerate(table):
            pg.text(MARGIN + 62 + i * colw, pg.y, size, 8, True, "#D0021B" if size == s["size"] else "#111111",
                    w=colw, align=Qt.AlignHCenter)
        pg.y += 6
        for k, n in keys:
            pg.text(MARGIN, pg.y, n, 8, w=62)
            for i, (size, m) in enumerate(table):
                pg.text(MARGIN + 62 + i * colw, pg.y, f"{m[k] / 10:.1f}".replace(".", ","), 8,
                        size == s["size"], w=colw, align=Qt.AlignHCenter)
            pg.y += 5
        pg.y += 4
        pg.para("Medidas de la prenda terminada, en plano. Tolerancia habitual ± 1 cm.", 8, color="#666666")
        # 3) zonas
        by = {pc["id"]: pc for pc in pieces}
        for info in s["zones"]:
            z = info["zone"]
            new_page()
            _header(pg, s, f"Zona: {z['name']}")
            pc = by[z["piece"]]
            _draw_piece(pg, g, pc, QRectF(MARGIN, pg.y, PAGE[0] - 2 * MARGIN, 140), z,
                        MA.resolve(g, defn, pc["id"], pc.get("default_material"))["color"])
            pg.y += 146
            w, h = info["size"]
            pg.para(f"Tamaño: {w / 10:.1f} × {h / 10:.1f} cm".replace(".", ","), 10, True)
            if len(s["techniques"]) > 1:
                pg.para("Técnica: " + TECHNIQUES[info["technique"]]["name"], 9, True)
            pg.para(info["where"], 9)
            pg.para("Capas: " + z.get("detail", ""), 9)
            if info["dpi"] is not None:
                pg.para(f"Resolución de las imágenes a este tamaño: {info['dpi']:.0f} ppp", 9)
            if info["colors"]:
                pg.text(MARGIN, pg.y, "Colores:", 9, True, w=20)
                x = MARGIN + 20
                for c in info["colors"][:12]:
                    pg.swatch(x, pg.y + 0.3, c)
                    pg.text(x + 5, pg.y, c, 7, w=18)
                    x += 24
                    if x > PAGE[0] - MARGIN - 24:
                        x = MARGIN + 20
                        pg.y += 5
                pg.y += 6
            if info["photos"]:
                pg.para(f"{info['photos']} imagen(es) a todo color.", 9)
            if "screens" in info:
                pg.para(f"Pantallas: {info['screens']}", 9, True)
            if "stitches" in info:
                pg.para(f"Puntadas estimadas: {info['stitches']:,}".replace(",", "."), 9, True)
            for wtxt in info["warn"]:
                pg.para("⚠ " + wtxt, 9, color="#B25E00")
        # 4) notas
        new_page()
        _header(pg, s, f"Producción: {s['name']}")
        for t in s["techniques"]:
            if len(s["techniques"]) > 1:
                pg.para(TECHNIQUES[t]["name"], 10, True)
            for n in TECHNIQUES[t]["notes"]:
                pg.para("• " + n, 9, gap=2.5)
        if s["warnings"]:
            pg.y += 3
            pg.para("Avisos", 11, True)
            for wtxt in s["warnings"]:
                pg.para("⚠ " + wtxt, 9, color="#B25E00", gap=2)
        pg.y += 4
        pg.para("Comprobaciones orientativas de PhootFlow: confirmar con el taller antes de producir.", 8,
                color="#666666")
    finally:
        g.pop("_pieces", None)
