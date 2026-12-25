"""Piezas de dibujo de los estilos de pack (D-409), genéricas: cualquier estilo las usa con datos, sin código.

Cada función devuelve elementos de GRAPHICS (vectores editables y textos), dentro de su caja en píxeles de la pieza:

- `rays`: rayos desde un punto (el cromo antiguo), recortados a su caja.
- `dots`: trama de puntos que crecen hacia un lado.
- `confetti`: papelitos de colores, siempre en el mismo sitio (semilla).
- `grid`: una lista (la alineación) como cromos o camisetas en una rejilla, con dorsal y nombre.
- `figure`: un niño o niña dibujado (dibujo propio del pack) con la camiseta del club y su dorsal; tres posturas.

Las figuras y camisetas conservan su proporción en cualquier medida (post, historia, cartel): se apoyan abajo y al
centro de su caja.
"""
from __future__ import annotations

import math
import random

import graphics_engine as G
from packs import styles as ST

SKIN = ("#F2C9A0", "#8D5524", "#E3A877", "#C68B59")
HAIR = ("#5A3A1E", "#1C1C1C", "#D9A441", "#3B2A1A")


def _d(points, close=True) -> str:
    if not points:
        return ""
    s = "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in points)
    return s + (" Z" if close else "")


def _circle(cx, cy, r, n=24):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def _ellipse(cx, cy, rx, ry, a0=0.0, a1=2 * math.pi, n=24):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * k / n), cy + ry * math.sin(a0 + (a1 - a0) * k / n))
            for k in range(n + 1)]


def _capsule(p, q, r, n=10):
    """Un trazo grueso con las puntas redondas (brazos y piernas)."""
    (x1, y1), (x2, y2) = p, q
    a = math.atan2(y2 - y1, x2 - x1)
    pts = [(x2 + r * math.cos(a - math.pi / 2 + math.pi * k / n), y2 + r * math.sin(a - math.pi / 2 + math.pi * k / n))
           for k in range(n + 1)]
    pts += [(x1 + r * math.cos(a + math.pi / 2 + math.pi * k / n), y1 + r * math.sin(a + math.pi / 2 + math.pi * k / n))
            for k in range(n + 1)]
    return pts


def _clip(poly, x0, y0, x1, y1):
    """Sutherland–Hodgman contra un rectángulo."""
    def cut(pts, inside, inter):
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
        return out

    def ix(xv):
        return lambda a, b: (xv, a[1] + (b[1] - a[1]) * (xv - a[0]) / ((b[0] - a[0]) or 1e-9))

    def iy(yv):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (yv - a[1]) / ((b[1] - a[1]) or 1e-9), yv)
    for inside, inter in ((lambda p: p[0] >= x0, ix(x0)), (lambda p: p[0] <= x1, ix(x1)),
                          (lambda p: p[1] >= y0, iy(y0)), (lambda p: p[1] <= y1, iy(y1))):
        poly = cut(poly, inside, inter)
        if not poly:
            break
    return poly


def _vector(x, y, w, h, paths) -> dict:
    return G.base_el("vector", x, y, w, h, viewbox=[w, h],
                     paths=[dict(p, rule="nonzero") for p in paths if p.get("d")])


def _fit(x, y, w, h, aspect, anchor="bottom"):
    """La caja más grande de esa proporción (ancho/alto) dentro de la dada, abajo y al centro."""
    if w / max(h, 1e-6) > aspect:
        nw, nh = h * aspect, h
    else:
        nw, nh = w, w / aspect
    ny = y + h - nh if anchor == "bottom" else y + (h - nh) / 2
    return x + (w - nw) / 2, ny, nw, nh


# ------------------------------------------------------------------ rayos, trama, confeti
def rays(x, y, w, h, L, pal) -> list[dict]:
    cx, cy = L.get("center", [0.5, 0.5])
    cx, cy = cx * w, cy * h
    n = int(L.get("count", 22))
    R = math.hypot(w, h) * 1.2
    paths = []
    for i in range(n):
        a0 = 2 * math.pi * i / n + math.radians(float(L.get("turn", 0)))
        a1 = a0 + math.pi / n
        tri = [(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)), (cx + R * math.cos(a1), cy + R * math.sin(a1))]
        paths.append({"fill": ST.color(pal, L.get("color"), "#FFFFFF"), "d": _d(_clip(tri, 0, 0, w, h))})
    out = [G.base_el("shape", x, y, w, h, shape="rect", fill=ST.color(pal, L.get("fill"), "#000000"),
                     stroke="#00000000", stroke_w=0, radius=0)]
    return out + [_vector(x, y, w, h, paths)]


def dots(x, y, w, h, L, pal) -> list[dict]:
    step = float(L.get("step", 0.02)) * max(w, h) or 8
    big = float(L.get("max", 0.42)) * step
    side = L.get("toward", "bottom")
    paths, ys = [], 0.0
    while ys < h + step:
        xs = (step / 2) if int(ys / step) % 2 else 0.0
        while xs < w + step:
            t = {"bottom": ys / h, "top": 1 - ys / h, "right": xs / w, "left": 1 - xs / w}.get(side, 0.5)
            r = big * max(0.0, min(1.0, t))
            if r > 0.4:
                pts = _clip(_circle(xs, ys, r, 10), 0, 0, w, h)
                if pts:
                    paths.append(_d(pts))
            xs += step
        ys += step
    return [_vector(x, y, w, h, [{"fill": ST.color(pal, L.get("color"), "#000000"), "d": " ".join(paths)}])]


def confetti(x, y, w, h, L, pal) -> list[dict]:
    """Confeti repartido por la caja; nunca encima de lo que hay que leer o ver (`_avoid`: cajas en px de la
    página, las pone el pintor con los textos, nombres, figuras y escudos de la pieza)."""
    rnd = random.Random(int(L.get("seed", 7)))
    avoid = L.get("_avoid") or []
    cols = [ST.color(pal, c, "#FFFFFF") for c in (L.get("colors") or ["accent"])]
    s = float(L.get("piece", 0.012)) * max(w, h)
    by = {c: [] for c in cols}
    for i in range(int(L.get("count", 40))):
        cx, cy = rnd.uniform(0, w), rnd.uniform(0, h)
        a = rnd.uniform(0, math.pi)
        if any(ax - s <= x + cx <= ax + aw + s and ay - s <= y + cy <= ay + ah + s for ax, ay, aw, ah in avoid):
            continue
        hw, hh = s, s * rnd.uniform(0.35, 0.6)
        pts = [(cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a))
               for px, py in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
        by[cols[i % len(cols)]].append(_d(pts))
    return [_vector(x, y, w, h, [{"fill": c, "d": " ".join(v)} for c, v in by.items()])]


# ------------------------------------------------------------------ camiseta y figura
def _shirt(ox, oy, w, h):
    """Una camiseta en la caja (ox, oy, w, h), proporción 1:0.9."""
    def p(u, v):
        return ox + u * w, oy + v * h
    return [p(.30, 0), p(.42, .06), p(.58, .06), p(.70, 0), p(1, .18), p(.88, .42), p(.78, .36), p(.78, 1),
            p(.22, 1), p(.22, .36), p(.12, .42), p(0, .18)]


def _text_el(x, y, w, h, text, st, pal, font, color, size, align="center", minpx=0.0):
    size = max(size, minpx)
    from packs import render as PR
    f = PR._font(st, font)
    return G.base_el("text", x, y, w, h, text=str(text), font=f["family"], size=round(size, 1),
                     bold=bool(f.get("bold")), italic=bool(f.get("italic")), color=ST.color(pal, color, "#000000"),
                     align=align, line=1.0, spacing=0, upper=False)


def grid(x, y, w, h, rows, L, pal, st, crest_el=None) -> list[dict]:
    """La alineación como rejilla: «shape» card (cromo con el nombre en una banda) o shirt (camiseta)."""
    items = list(rows or [])[: int(L.get("max", 30))]
    cols = max(1, int(L.get("cols", 3)))
    n = len(items) + (1 if crest_el is not None else 0)
    if not n:
        return []
    nrows = math.ceil(n / cols)
    gap = float(L.get("gap", 0.02)) * w
    cw = (w - gap * (cols - 1)) / cols
    ch = (h - gap * (nrows - 1)) / nrows
    fills = L.get("fills") or ["accent"]
    out = []
    shape = L.get("shape", "card")
    for k in range(n):
        r, c = divmod(k, cols)
        in_row = min(cols, n - r * cols)
        off = (cols - in_row) * (cw + gap) / 2 if L.get("center_last", True) else 0
        cx, cy = x + off + c * (cw + gap), y + r * (ch + gap)
        if k == len(items):                                   # la última casilla: el escudo
            bx, by, bw, bh = _fit(cx, cy, cw, ch, 1.0, "center")
            fill = ST.color(pal, fills[k % len(fills)], "#000000")
            if shape == "card":
                out.append(G.base_el("shape", cx, cy, cw, ch, shape="rect", fill=fill,
                                     stroke=ST.color(pal, L.get("stroke"), "#00000000"),
                                     stroke_w=float(L.get("stroke_w", 0)) * w, radius=float(L.get("radius", 0)) * w))
            crest_el(bx + bw * .2, by + bh * .12, bw * .6, bh * .6, out)
            continue
        it = items[k] if isinstance(items[k], dict) else {"label": str(items[k]), "number": ""}
        num, lab = str(it.get("number", "")), str(it.get("label", ""))
        if L.get("upper"):
            lab = lab.upper()
        if shape == "shirt":
            sx, sy, sw, sh = _fit(cx, cy, cw, ch * 0.78, 1 / 0.9, "center")
            out.append(_vector(sx, sy, sw, sh, [
                {"fill": ST.color(pal, fills[k % len(fills)], "#000000"),
                 "d": _d([(px - sx, py - sy) for px, py in _shirt(sx, sy, sw, sh)]),
                 "stroke": ST.color(pal, L.get("stroke"), "#FFFFFF"), "stroke_w": float(L.get("stroke_w", 0)) * w}]))
            out.append(_text_el(sx, sy + sh * .3, sw, sh * .6, num, st, pal, L.get("number_font", "display"),
                                L.get("number_color", "ink"), sw * float(L.get("number_size", 0.36))))
            out.append(_text_el(cx, cy + ch * .8, cw, ch * .2, lab, st, pal, L.get("font", "text"),
                                L.get("color", "ink"), cw * float(L.get("label_size", 0.13)), minpx=float(L.get("_min", 0))))
        else:
            out.append(G.base_el("shape", cx, cy, cw, ch, shape="rect",
                                 fill=ST.color(pal, fills[k % len(fills)], "#000000"),
                                 stroke=ST.color(pal, L.get("stroke"), "#00000000"),
                                 stroke_w=float(L.get("stroke_w", 0)) * w, radius=float(L.get("radius", 0)) * w))
            band = float(L.get("band", 0.24))
            if band:
                out.append(G.base_el("shape", cx, cy + ch * (1 - band), cw, ch * band, shape="rect",
                                     fill=ST.color(pal, L.get("band_fill"), "#FFFFFF"), stroke="#00000000",
                                     stroke_w=0, radius=0))
            out.append(_text_el(cx, cy + ch * .02, cw, ch * (1 - band), num, st, pal, L.get("number_font", "display"),
                                L.get("number_color", "ink"), cw * float(L.get("number_size", 0.42))))
            out.append(_text_el(cx, cy + ch * (1 - band) + ch * .02, cw, ch * band, lab, st, pal, L.get("font", "text"),
                                L.get("color", "ink"), cw * float(L.get("label_size", 0.13)), minpx=float(L.get("_min", 0))))
    return out


def figure(x, y, w, h, number, L, pal, st) -> list[dict]:
    """Un niño o niña dibujado, de 100 × 160, con la camiseta del club y el dorsal. `pose`: cheer (brazos arriba),
    stand (manos en la cintura) o kick (chutando, con el balón). `variant` cambia la piel, el pelo y el peinado."""
    fx, fy, fw, fh = _fit(x, y, w, h, 100 / 160)
    k = fw / 100

    def P(u, v):
        return (u * k, v * k)
    var = int(L.get("variant", 0))
    skin, hair = SKIN[var % len(SKIN)], HAIR[var % len(HAIR)]
    shirt = ST.color(pal, L.get("shirt", "accent"), "#F5C518")
    shorts = ST.color(pal, L.get("shorts", "ink"), "#1E3FA8")
    pose = L.get("pose", "cheer")
    paths = []

    def add(fill, pts):
        paths.append({"fill": fill, "d": _d(pts)})
    # piernas, calcetines y zapatillas
    legs = [((40, 112), (36, 146)), ((60, 112), (64, 146))]
    if pose == "kick":
        legs = [((40, 112), (36, 146)), ((60, 112), (80, 136))]
    for p, q in legs:
        add(skin, [P(*a) for a in _capsule(p, q, 6.5)])
        add("#FFFFFF", [P(*a) for a in _capsule(q, (q[0] + (q[0] - p[0]) * .12, q[1] + 3), 6.8)])
        add("#22232A", [P(*a) for a in _ellipse(q[0] + 2, q[1] + 8, 9, 5)])
    if pose == "kick":
        add("#FFFFFF", [P(*a) for a in _circle(90, 148, 7.5)])
        add("#22232A", [P(*a) for a in _circle(90, 148, 3)])
    # brazos
    arms = {"cheer": [((30, 72), (16, 44)), ((70, 72), (84, 44))],
            "stand": [((30, 72), (20, 94)), ((70, 72), (80, 94))],
            "kick": [((30, 72), (14, 88)), ((70, 72), (86, 60))]}[pose if pose in ("cheer", "stand", "kick") else "cheer"]
    for p, q in arms:
        add(skin, [P(*a) for a in _capsule(p, q, 6)])
    # pantalón y camiseta
    add(shorts, [P(30, 100), P(70, 100), P(73, 118), P(52, 118), P(50, 110), P(48, 118), P(27, 118)])
    add(shirt, [P(34, 64), P(66, 64), P(78, 74), P(72, 84), P(68, 80), P(68, 104), P(32, 104), P(32, 80),
                P(28, 84), P(22, 74)])
    # cabeza, pelo y cara
    add(skin, [P(*a) for a in _circle(50, 40, 21)])
    if var % 2:
        add(hair, [P(*a) for a in _ellipse(50, 34, 23, 17, math.pi, 2 * math.pi)] + [P(73, 34), P(27, 34)])
        add(hair, [P(*a) for a in _circle(29, 44, 6)])
        add(hair, [P(*a) for a in _circle(71, 44, 6)])
    else:
        add(hair, [P(*a) for a in _ellipse(50, 33, 22, 15, math.pi, 2 * math.pi)] + [P(70, 30), P(56, 26),
                                                                                    P(44, 30), P(30, 30)])
    add("#2A2A33", [P(*a) for a in _circle(42, 42, 2.6)])
    add("#2A2A33", [P(*a) for a in _circle(58, 42, 2.6)])
    add("#F28C8C", [P(*a) for a in _circle(36, 49, 3.6)])
    add("#F28C8C", [P(*a) for a in _circle(64, 49, 3.6)])
    add("#7A2E2E", [P(*a) for a in _ellipse(50, 49, 8, 6, 0, math.pi)])
    out = [_vector(fx, fy, fw, fh, paths)]
    if str(number):
        out.append(_text_el(fx + fw * .3, fy + fh * .43, fw * .4, fh * .14, str(number), st, pal,
                            L.get("number_font", "display"), L.get("number_color", "ink"), fw * .2))
    return out
