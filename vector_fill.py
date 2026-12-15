"""VECTOR: relleno inteligente (sin Qt), como el bote de los programas de cómic: un clic dentro de una zona rodeada
de líneas crea un trazado relleno con su forma, aunque las líneas no lleguen a cerrar (cierre de huecos). Código
propio.

Cómo: las líneas (trazos de pincel y todo lo que tiene trazo) se rasterizan en la mesa de trabajo del clic a
`MAX_PX` px como mucho; se engordan la mitad del hueco que se quiere cerrar; la zona del clic se busca en lo que
queda libre y se vuelve a engordar lo mismo (más un poco) para que llegue hasta debajo de las líneas sin pasar al
otro lado; su contorno (con agujeros) se ajusta a curvas y vuelve a coordenadas del documento. Los rellenos que
hace el bote (`node["bucket"]`) no cuentan como líneas: clicar en uno lo vuelve a pintar.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

import vector_brush as VB
import vector_geom as VG
import vector_model as VM

MAX_PX = 2000  # lado mayor del raster de trabajo
SHIFT = 4  # subpíxel de OpenCV al dibujar (1/16 px)


def _sample_sub(sub: dict, step: float) -> np.ndarray:
    pts = []
    for seg in VG.segments(sub):
        L = sum(math.dist(seg[i], seg[i + 1]) for i in range(3))
        k = max(2, min(400, int(L / max(step, 1e-9)) + 1))
        for t in np.linspace(0, 1, k)[(1 if pts else 0):]:
            pts.append(VG.cubic_point(seg, float(t)))
    if not pts and sub["nodes"]:
        pts = [tuple(sub["nodes"][0]["p"])]
    return np.asarray(pts, float).reshape(-1, 2)


def line_art(doc: dict, layer: str | None = None):
    """Lo que hace de contorno, en el mundo: [(«poly», polígono relleno) | («line», polilínea, grosor, cerrada)]."""
    out = []

    def rec(n, m):
        if not n.get("visible", True):
            return
        mm = VG.mul(m, n.get("transform", VM.IDENTITY))
        t = n.get("type")
        if t == "group":
            for c in n.get("children", ()):
                rec(c, mm)
            return
        if n.get("bucket") or t in ("image", "raster"):
            return
        if t == "brush":
            for poly in VB.outline(n.get("pts") or [], float(n.get("size", 1.0)), n.get("brush")):
                out.append(("poly", VG.apply_pts(mm, poly)))
            return
        st = n.get("style") or {}
        if not st.get("stroke") or st.get("stroke_w", 0) <= 0:
            return
        w = float(st["stroke_w"]) * (VB.scale_of(mm) or 1.0)
        for sub in VG.transform_subs(VG.shape_subs(n), mm):
            out.append(("line", _sample_sub(sub, 1.0), w, bool(sub.get("closed"))))

    for lay in VM.layers(doc):
        if layer and lay["id"] != layer:
            continue
        rec(lay, list(VM.IDENTITY))
    return out


def area_of(doc: dict, x: float, y: float, art=None):
    """Rectángulo de trabajo: la mesa de trabajo bajo el punto; fuera de ellas, la caja de las líneas."""
    for a in doc.get("artboards", ()):
        if a["x"] <= x <= a["x"] + a["w"] and a["y"] <= y <= a["y"] + a["h"]:
            return a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
    art = art if art is not None else line_art(doc)
    box = None
    for item in art:
        P = item[1]
        if len(P):
            box = VG.union(box, (float(P[:, 0].min()), float(P[:, 1].min()), float(P[:, 0].max()),
                                 float(P[:, 1].max())))
    return box


def _raster(art, box, s: float, pad: int) -> np.ndarray:
    x0, y0, x1, y1 = box
    W, H = int(math.ceil((x1 - x0) * s)) + 2 * pad, int(math.ceil((y1 - y0) * s)) + 2 * pad
    m = np.zeros((H, W), np.uint8)
    f = 1 << SHIFT

    def px(P):
        return np.round(((P - (x0, y0)) * s + pad) * f).astype(np.int32)

    for item in art:
        if item[0] == "poly":
            cv2.fillPoly(m, [px(item[1])], 255, cv2.LINE_8, SHIFT)
        else:
            _k, P, w, closed = item
            th = max(1, int(round(w * s)))
            cv2.polylines(m, [px(P)], closed, 255, th, cv2.LINE_8, SHIFT)
    return m


def _grow(mask: np.ndarray, r: float) -> np.ndarray:
    """Engordar r píxeles con la transformada de distancia (cuesta lo mismo con cualquier radio)."""
    if r <= 0:
        return mask.copy()
    d = cv2.distanceTransform(np.where(mask > 0, 0, 255).astype(np.uint8), cv2.DIST_L2, 5)
    return np.where(d <= r, 255, 0).astype(np.uint8)


def fill_region(doc: dict, x: float, y: float, gap: float = 0.0, layer: str | None = None,
                max_px: int = MAX_PX, tol_px: float = 0.9):
    """Zona rellenable bajo (x, y) en el mundo → (subtrazados en el mundo, toca el borde) o None si el clic cae
    sobre una línea o no hay nada. `gap` = hueco que se cierra, en unidades del documento."""
    art = line_art(doc, layer)
    box = area_of(doc, x, y, art)
    if box is None:
        return None
    w, h = box[2] - box[0], box[3] - box[1]
    if w <= 0 or h <= 0:
        return None
    s = min(max_px / max(w, h), 16.0)
    pad = 2
    lines = _raster(art, box, s, pad)
    gr = gap * s / 2
    closed = _grow(lines, gr)
    sx, sy = int((x - box[0]) * s) + pad, int((y - box[1]) * s) + pad
    H, W = lines.shape
    if not (0 <= sx < W and 0 <= sy < H):
        return None
    free = np.zeros_like(lines)
    free[pad:H - pad, pad:W - pad] = 255
    free[closed > 0] = 0
    if not free[sy, sx]:
        if lines[sy, sx]:  # justo encima de una línea: nada
            return None
        # en la franja que cierra los huecos: el punto libre más cercano
        r = int(math.ceil(gr)) + 3
        ya, yb, xa, xb = max(0, sy - r), min(H, sy + r + 1), max(0, sx - r), min(W, sx + r + 1)
        ys, xs = np.nonzero(free[ya:yb, xa:xb])
        if not len(ys):
            return None
        k = int(np.argmin((ys + ya - sy) ** 2 + (xs + xa - sx) ** 2))
        sy, sx = int(ys[k] + ya), int(xs[k] + xa)
    _n, lab = cv2.connectedComponents(free, connectivity=4)
    region = (lab == lab[sy, sx]).astype(np.uint8) * 255
    border = bool(region[pad, :].any() or region[H - pad - 1, :].any() or region[:, pad].any()
                  or region[:, W - pad - 1].any())
    region = _grow(region, gr + 2) & (region | closed)  # hasta debajo de la línea, sin cruzarla
    region[:pad, :] = 0
    region[H - pad:, :] = 0
    region[:, :pad] = 0
    region[:, W - pad:] = 0
    contours, _hier = cv2.findContours(region, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    subs = []
    for c in contours:
        if abs(cv2.contourArea(c)) < 6:
            continue
        P = c.reshape(-1, 2).astype(float)
        if len(P) >= 6:  # sin la escalera de los píxeles
            k = 2
            P = sum(np.roll(P, i, axis=0) for i in range(-k, k + 1)) / (2 * k + 1)
        P = (P - pad + 0.5) / s + (box[0], box[1])
        fit = VG.fit_curve(np.vstack([P, P[:1]]), tol_px / s, closed=True)
        if fit and len(fit[0]["nodes"]) >= 3:
            subs.append(fit[0])
    return (subs, border) if subs else None


def make_fill(subs_world: list[dict], color, layer_matrix) -> dict:
    """Nodo del relleno (en coordenadas de la capa)."""
    st = VM.style(fill=color, stroke=None, stroke_w=0.0, fill_rule="evenodd")
    n = VM.path(VG.transform_subs(subs_world, VG.inv(layer_matrix)), st, "Relleno")
    n["bucket"] = True
    return n
