"""SIGNAGE STUDIO · Dibujo de las caras del vehículo (sin Qt): miniatura/vista previa y plantilla SVG a 1:1.

Lee solo la ficha ya construida (caras, paneles, zonas y juntas en mm, `signage.catalog`/`parametric`), así que vale
igual para un paramétrico que para un modelo importado cuando lo haya.

- `face_image(v, cara, ancho)` → BGRA uint8 (OpenCV, sobremuestreado ×2): paneles, juntas, cristales, zonas no
  imprimibles y obstáculos. `thumbnail(v)` = el lateral izquierdo.
- `face_svg(v, cara)` → plantilla en **mm reales** (`width="…mm"`), con capas `contorno`, `paneles`, `juntas`, `zonas`
  y `aviso`. Si la cara no tiene precisión de producción, la plantilla lo dice en grande: es para diseñar y
  presentar, no para cortar ni imprimir.
"""
from __future__ import annotations

from xml.sax.saxutils import escape

import cv2
import numpy as np

from signage import catalog as C

# colores (RGB) por tipo; en la imagen se pasan a BGRA
COL = {
    "bg_outline": (233, 236, 242), "panel": (246, 247, 250), "panel_off": (200, 204, 212),
    "selected": (245, 13, 138), "panel_edge": (154, 163, 184), "gap": (58, 66, 86), "outline": (27, 33, 51),
    "glass": (159, 195, 230), "no_print": (242, 160, 160), "no_print_edge": (208, 69, 69),
    "restricted": (242, 193, 78), "wheel": (42, 47, 58), "obstacle": (120, 127, 140),
}
ZONE_LABEL = {"glass": "Cristal", "no_print": "No imprimible", "restricted": "Con restricciones",
              "obstacle": "Obstáculo", "safe": "Margen de seguridad"}


def _bgra(rgb, a=255):
    return (rgb[2], rgb[1], rgb[0], a)


def face_image(v: dict, face: str, width: int = 640, pad: int = 12, selected: str | None = None) -> np.ndarray:
    """La cara dibujada a `width` px (alto proporcional), fondo transparente."""
    f = v["faces"].get(face)
    if not f:
        return np.zeros((max(1, width // 3), width, 4), np.uint8)
    u0, v0, u1, v1 = f["rect_mm"]
    ss = 2                                               # sobremuestreo para bordes suaves
    s = (width - 2 * pad) / max(1.0, u1 - u0) * ss
    W, H = width * ss, int(round((v1 - v0) * s + 2 * pad * ss))
    img = np.zeros((H, W, 4), np.uint8)

    def pts(poly):
        a = np.asarray(poly, np.float64)
        return np.stack([pad * ss + (a[:, 0] - u0) * s, pad * ss + (v1 - a[:, 1]) * s], 1).round().astype(np.int32)

    lw = max(1, ss)
    cv2.fillPoly(img, [pts(f["outline_mm"])], _bgra(COL["bg_outline"]), cv2.LINE_AA)
    for pid, p in v["panels"].items():
        if p.get("face") != face:
            continue
        col = COL["selected"] if pid == selected else COL["panel"] if p.get("printable", True) else COL["panel_off"]
        cv2.fillPoly(img, [pts(p["poly_mm"])], _bgra(col, 90 if pid == selected else 255), cv2.LINE_AA)
        cv2.polylines(img, [pts(p["poly_mm"])], True, _bgra(COL["panel_edge"]), lw, cv2.LINE_AA)
    for z in v["zones"]:
        if z.get("face") != face:
            continue
        k = z.get("kind")
        if k == "glass":
            cv2.fillPoly(img, [pts(z["poly_mm"])], _bgra(COL["glass"]), cv2.LINE_AA)
        elif k in ("no_print", "restricted"):
            cv2.fillPoly(img, [pts(z["poly_mm"])], _bgra(COL[k]), cv2.LINE_AA)
            cv2.polylines(img, [pts(z["poly_mm"])], True, _bgra(COL["no_print_edge"] if k == "no_print"
                                                                 else COL["restricted"]), lw, cv2.LINE_AA)
        elif k == "obstacle":
            cv2.fillPoly(img, [pts(z["poly_mm"])], _bgra(COL["wheel"] if z.get("role") == "wheel"
                                                         else COL["obstacle"]), cv2.LINE_AA)
    for gp in v.get("gaps", []):
        if gp.get("face") == face:
            cv2.polylines(img, [pts(gp["line_mm"])], False, _bgra(COL["gap"]), lw * 2, cv2.LINE_AA)
    cv2.polylines(img, [pts(f["outline_mm"])], True, _bgra(COL["outline"]), lw * 2, cv2.LINE_AA)
    return cv2.resize(img, (width, max(1, H // ss)), interpolation=cv2.INTER_AREA)


def thumbnail(v: dict, width: int = 320) -> np.ndarray:
    face = "left" if "left" in v["faces"] else next(iter(v["faces"]), None)
    return face_image(v, face, width, pad=6) if face else np.zeros((width // 3, width, 4), np.uint8)


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % rgb


def _path(poly, closed=True) -> str:
    d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{-y:.1f}" for i, (x, y) in enumerate(poly))
    return d + (" Z" if closed else "")


def face_svg(v: dict, face: str) -> str:
    """Plantilla de una cara en mm reales (1 unidad = 1 mm, y hacia arriba = arriba del vehículo)."""
    f = v["faces"][face]
    u0, v0, u1, v1 = f["rect_mm"]
    m = 50.0                                              # margen alrededor, en mm
    w, h = u1 - u0 + 2 * m, v1 - v0 + 2 * m
    level = C.face_precision(v, face)
    ready = C.production_ready(level)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}mm" height="{h:.1f}mm" '
           f'viewBox="{u0 - m:.1f} {-v1 - m:.1f} {w:.1f} {h:.1f}" '
           f'data-pf-vehicle="{escape(v["id"])}" data-pf-face="{face}" data-pf-model-version="{v["model_version"]}" '
           f'data-pf-sha256="{v["sha256"]}" data-pf-precision="{level}">',
           f'<title>{escape(v["name"])} · {escape(C.FACES[face])}</title>',
           f'<desc>Plantilla de {escape(C.FACES[face].lower())} en milímetros reales. Precisión: '
           f'{escape(C.precision_label(level))}.</desc>',
           f'<g id="contorno"><path d="{_path(f["outline_mm"])}" fill="{_hex(COL["bg_outline"])}" '
           f'stroke="{_hex(COL["outline"])}" stroke-width="3"/></g>', '<g id="paneles">']
    for pid, p in v["panels"].items():
        if p.get("face") == face:
            out.append(f'<path id="panel-{escape(pid)}" data-name="{escape(p.get("name", pid))}" '
                       f'data-printable="{str(p.get("printable", True)).lower()}" d="{_path(p["poly_mm"])}" '
                       f'fill="{_hex(COL["panel"] if p.get("printable", True) else COL["panel_off"])}" '
                       f'stroke="{_hex(COL["panel_edge"])}" stroke-width="1.5"/>')
    out.append('</g><g id="juntas">')
    for gp in v.get("gaps", []):
        if gp.get("face") == face:
            out.append(f'<path data-between="{escape(" / ".join(gp.get("between", [])))}" '
                       f'd="{_path(gp["line_mm"], False)}" fill="none" stroke="{_hex(COL["gap"])}" stroke-width="4"/>')
    out.append('</g><g id="zonas">')
    for z in v["zones"]:
        if z.get("face") != face:
            continue
        k = z.get("kind")
        fill = (COL["wheel"] if z.get("role") == "wheel" else COL.get(k, COL["obstacle"]))
        stroke = f' stroke="{_hex(COL["no_print_edge"])}" stroke-width="2"' if k == "no_print" else ""
        out.append(f'<path id="zona-{escape(z["id"])}" data-kind="{escape(k or "")}" '
                   f'data-name="{escape(z.get("name", ""))}" d="{_path(z["poly_mm"])}" fill="{_hex(fill)}"{stroke}>'
                   f'<title>{escape(z.get("name", ""))} · {escape(ZONE_LABEL.get(k, k or ""))}</title></path>')
    out.append('</g><g id="aviso">')
    note = (f"{v['name']} · {C.FACES[face]} · escala 1:1 en mm" if ready else
            "PLANTILLA ORIENTATIVA — NO APTA PARA PRODUCCIÓN: mide el vehículo real antes de imprimir o cortar")
    size = max(20.0, min(60.0, (u1 - u0) / 60))
    out.append(f'<text x="{u0:.1f}" y="{-v1 - m / 3:.1f}" font-family="Segoe UI, Arial, sans-serif" '
               f'font-size="{size:.1f}" fill="{_hex(COL["no_print_edge"] if not ready else COL["outline"])}">'
               f'{escape(note)}</text>')
    out.append("</g></svg>")
    return "\n".join(out) + "\n"
