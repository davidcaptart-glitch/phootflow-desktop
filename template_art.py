"""Dibujos propios de las plantillas de GRAPHICS (sin Qt): cada función devuelve un vector editable
{"viewbox": [w, h], "paths": [...]} hecho con números, nunca calcado de nada. Los colores llegan ya resueltos."""
from __future__ import annotations

import math

import numpy as np

NONE = "#00000000"


# ------------------------------------------------------------------ trazos
def _n(v) -> str:
    s = f"{float(v):.1f}"
    return s[:-2] if s.endswith(".0") else s


def poly(pts, close=True) -> str:
    return "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in pts) + ("Z" if close else "")


def smooth(pts, close=True, k=6.0) -> str:
    """Curva suave que pasa por los puntos (Catmull-Rom → Bézier)."""
    p = [np.asarray(q, float) for q in pts]
    n = len(p)
    out = [f"M{_n(p[0][0])} {_n(p[0][1])}"]
    for i in range(n if close else n - 1):
        a, b, c, d = (p[(i + j) % n] if close else p[min(max(i + j, 0), n - 1)] for j in (-1, 0, 1, 2))
        q, r = b + (c - a) / k, c - (d - b) / k
        out.append(f"C{_n(q[0])} {_n(q[1])} {_n(r[0])} {_n(r[1])} {_n(c[0])} {_n(c[1])}")
    return "".join(out) + ("Z" if close else "")


def circle(cx, cy, r, ry=None) -> str:
    ry = r if ry is None else ry
    k, j = r * .5523, ry * .5523
    return (f"M{_n(cx - r)} {_n(cy)}C{_n(cx - r)} {_n(cy - j)} {_n(cx - k)} {_n(cy - ry)} {_n(cx)} {_n(cy - ry)}"
            f"C{_n(cx + k)} {_n(cy - ry)} {_n(cx + r)} {_n(cy - j)} {_n(cx + r)} {_n(cy)}"
            f"C{_n(cx + r)} {_n(cy + j)} {_n(cx + k)} {_n(cy + ry)} {_n(cx)} {_n(cy + ry)}"
            f"C{_n(cx - k)} {_n(cy + ry)} {_n(cx - r)} {_n(cy + j)} {_n(cx - r)} {_n(cy)}Z")


def fill(d, c) -> dict:
    return {"fill": c, "d": d}


def line(d, c, w) -> dict:
    return {"fill": NONE, "d": d, "stroke": c, "stroke_w": round(w, 2)}


def _vec(w, h, paths) -> dict:
    return {"viewbox": [w, h], "paths": paths}


def _paper(make, color, depth=1.0) -> list:
    """Papel recortado: la figura y su sombra, blanda, en cuatro capas. `make(dx, dy)` da su trazado movido."""
    return [fill(make(4 * depth * i / 2, 7 * depth * i / 2), "#07124A" + a) for i, a in ((4, "12"), (3, "18"), (2, "20"), (1, "28"))] + \
        [fill(make(0, 0), color)]


def _move(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


# ------------------------------------------------------------------ pista
def lanes_one(colors, chalk, w=300, h=780, t=200) -> dict:
    """El «1»: una pista que entra por la izquierda y baja. Cada calle, una pieza de color."""
    n, s = len(colors), t / len(colors)
    paths = []
    cx, cy = w - t - 40, t + 40                                                              # centro de la curva
    right = 40.0

    def edge(r):
        a = np.linspace(-math.pi / 2, 0, 24)
        return [(-1200, cy - r)] + [(cx + r * math.cos(x), cy + r * math.sin(x)) for x in a] + [(cx + r, h)]
    for i, c in enumerate(colors):
        r0, r1 = right + i * s, right + (i + 1) * s
        paths.append(fill(poly(edge(r1) + edge(r0)[::-1]), c))
    for i in range(n + 1):
        paths.append(line(poly(edge(right + i * s), False), chalk, 3.2))
    paths.append(fill(poly([(w - t, h - 26), (w, h - 26), (w, h - 14), (w - t, h - 14)]), chalk))
    return _vec(w, h, paths)


def lanes_zero(colors, chalk, w=600, h=780, t=200) -> dict:
    """El «0»: la pista de atletismo entera, vista desde arriba."""
    n, s = len(colors), t / len(colors)

    def track(i):
        r = w / 2 - i
        a, b = np.linspace(math.pi, 2 * math.pi, 40), np.linspace(0, math.pi, 40)
        return poly([(w / 2 + r * math.cos(x), w / 2 + r * math.sin(x)) for x in a] +
                    [(w / 2 + r * math.cos(x), h - w / 2 + r * math.sin(x)) for x in b])
    paths = [line(track((i + .5) * s), c, s + .6) for i, c in enumerate(colors[::-1])]
    paths += [line(track(i * s), chalk, 3.2) for i in range(n + 1)]
    y = h / 2 + 40
    paths.append(fill(poly([(w - t, y), (w, y), (w, y + 12), (w - t, y + 12)]), chalk))      # la línea de salida
    return _vec(w, h, paths)


# ------------------------------------------------------------------ art déco
def fan(color, bg, w=1000, h=520, rays=15, inner=.36) -> dict:
    """Abanico de rayos que se abren desde abajo, a dos gruesos, con sus arcos."""
    cx, cy, r = w / 2, h, min(w / 2, h)
    paths = []
    step = math.pi / rays
    for i in range(rays):
        a = math.pi + (i + .5) * step
        half = step * .5
        for k, (r0, r1, f) in enumerate(((inner, 1.0, .50), (inner, .86, .16))):
            q = [(cx + r * d * math.cos(a + s * half * f), cy + r * d * math.sin(a + s * half * f)) for d, s in ((r0, -1), (r1, -1), (r1, 1), (r0, 1))]
            paths.append(fill(poly(q), bg if k else color))
        tip = (cx + r * .965 * math.cos(a + half), cy + r * .965 * math.sin(a + half))
        if i < rays - 1:
            paths.append(line(poly([(cx + r * inner * math.cos(a + half), cy + r * inner * math.sin(a + half)), tip], False), color, 2.4))
    for q, sw in ((inner, 7), (inner - .035, 2.4)):
        paths.append(line(poly([(cx + r * q * math.cos(x), cy + r * q * math.sin(x)) for x in np.linspace(math.pi, 2 * math.pi, 60)], False), color, sw))
    return _vec(w, h, paths)


def deco_frame(color, w=1000, h=1270, step=34) -> dict:
    """Marco de tres filetes con las esquinas escalonadas."""
    def stepped(i, s, n):
        c = [(i + s * (n - k), i + s * k) for k in range(n + 1)]
        tl = []
        for k in range(n):
            tl += [(c[k][0], c[k][1]), (c[k][0], c[k + 1][1])]
        tl = [(i + s * n, i)] + [q for q in tl[1:]] + [(i, i + s * n)]
        half = tl[::-1] + [(w - x, y) for x, y in tl]
        return half + [(w - x, h - y) for x, y in half]
    p = [line(poly(stepped(5, step, 3)), color, 7), line(poly(stepped(24, step, 3)), color, 2.2)]
    for sx in (0, 1):
        for sy in (0, 1):
            for r in (46, 34, 22):
                q = [(r * math.cos(a), r * math.sin(a)) for a in np.linspace(0, math.pi / 2, 16)]
                q = [(8 + x, 8 + y) for x, y in q]
                p.append(line(poly([(w - x if sx else x, h - y if sy else y) for x, y in q], False), color, 2.6 if r < 46 else 5))
    return _vec(w, h, p)


def scales(color, w=1000, h=170, n=10, rows=3) -> dict:
    """Escamas de abanico, en filas alternas."""
    r = w / n / 2
    p = []
    for j in range(rows):
        for i in range(n + (j % 2)):
            cx, cy = (i + (0 if j % 2 else .5)) * 2 * r, r + j * r * .92
            for q, sw in ((.96, 3.2), (.70, 2), (.44, 2)):
                a = np.linspace(math.pi, 2 * math.pi, 26)
                pts = [(cx + r * q * math.cos(x), cy + r * q * math.sin(x)) for x in a]
                pts = [(min(max(x, 0), w), y) for x, y in pts]
                p.append(line(poly(pts, False), color, sw))
    return _vec(w, h, p)


def divider(color, w=520, h=30) -> dict:
    y, c = h / 2, w / 2
    p = [line(poly([(0, y), (c - 34, y)], False), color, 2.4), line(poly([(c + 34, y), (w, y)], False), color, 2.4)]
    p += [fill(poly([(c + d, y - 12), (c + d + 9, y), (c + d, y + 12), (c + d - 9, y)]), color) for d in (-19, 0, 19)]
    return _vec(w, h, p)


# ------------------------------------------------------------------ papel recortado
def wave(color, w=1080, h=400, n=5, amp=30, phase=0.0, depth=1.2) -> dict:
    """Una ola de papel, de lado a lado: crestas en punta redondeada."""
    def make(dx, dy):
        s, out = w / n, []
        x = -s + phase * s
        out.append(f"M{_n(x + dx)} {_n(amp * 1.4 - dy)}")
        while x < w + s:
            y0 = amp * 1.4 - dy                                                              # la sombra, hacia arriba: la ola tapa lo de detrás
            out.append(f"C{_n(x + s * .22 + dx)} {_n(y0 + amp * 1.25)} {_n(x + s * .60 + dx)} {_n(y0 + amp * 1.25)} {_n(x + s * .86 + dx)} {_n(y0 - amp * .55)}"
                       f"C{_n(x + s * .90 + dx)} {_n(y0 - amp * .95)} {_n(x + s * .99 + dx)} {_n(y0 - amp * .75)} {_n(x + s + dx)} {_n(y0)}")
            x += s
        out.append(f"L{_n(x + dx)} {_n(h)}L{_n((phase - 1) * s + dx)} {_n(h)}Z")
        return "".join(out)
    return _vec(w, h, _paper(make, color, depth))


def whale(body, belly, dark, hat, hat2, spout, w=760, h=560) -> dict:
    """Una ballena de papel con gorro de fiesta y chorro de confeti."""
    top = [(58, 330), (70, 238), (140, 168), (250, 140), (370, 158), (470, 214), (545, 262), (606, 262), (640, 214), (636, 158),
           (596, 118), (610, 96), (662, 104), (690, 134), (712, 100), (752, 84), (758, 110), (734, 160), (706, 220), (690, 300),
           (650, 376), (570, 432), (450, 462), (300, 468), (160, 450), (84, 402)]
    low = [(60, 344), (130, 366), (240, 372), (360, 352), (470, 384), (540, 440), (450, 462), (300, 468), (160, 450), (84, 402)]
    fin = [(300, 372), (352, 388), (380, 440), (372, 506), (330, 520), (292, 478), (270, 420)]
    p = _paper(lambda x, y: smooth(_move(top, x, y)), body, 1.5)
    p.append(fill(smooth(low, k=7), belly))
    for i in range(4):                                                                       # los pliegues del vientre
        q = [(120 + 74 * i, 380 - 2 * i), (150 + 74 * i, 412 - i), (160 + 74 * i, 446 + i)]
        p.append(line(smooth(q, False), body, 5))
    p += _paper(lambda x, y: smooth(_move(fin, x, y)), body, .9)
    p.append(fill(circle(164, 292, 15), dark))
    p.append(fill(circle(169, 286, 5), belly))
    p.append(line(smooth([(76, 346), (116, 356), (150, 340)], False), dark, 6))
    p.append(fill(circle(206, 330, 21, 14), hat2))                                           # el mofletito
    cone = [(196, 152), (262, 6), (322, 146)]
    p += _paper(lambda x, y: poly(_move([(192, 156), (258, 6), (326, 150), (262, 160)], x, y)), hat, .7)
    a, b, c = (np.array(q, float) for q in cone)
    for f0, f1 in ((.22, .40), (.60, .78)):
        p.append(fill(poly([a + (b - a) * f0, a + (b - a) * f1, c + (b - c) * (f1 + .06), c + (b - c) * (f0 + .06)]), hat2))
    p.append(fill(circle(258, 8, 17), spout))
    return _vec(w, h, p)


def fish(color, eye, fin, w=150, h=96) -> dict:
    b = [(8, 48), (40, 14), (84, 12), (112, 40), (142, 14), (146, 48), (142, 82), (112, 56), (84, 84), (40, 82)]
    p = _paper(lambda x, y: smooth(_move(b, x, y)), color, .6)
    p.append(fill(smooth([(62, 50), (88, 38), (84, 64)]), fin))
    p.append(fill(circle(34, 42, 6), eye))
    return _vec(w, h, p)


def confetti(colors, w=1080, h=520, n=46, seed=3, keep=None) -> dict:
    """Confeti de papel: tiras, círculos y triángulos; `keep` = [x, y, w, h] sin nada (donde va el texto)."""
    r = np.random.default_rng(seed)
    p, put, tries = [], [], 0
    while len(put) < n and tries < 4000:
        tries += 1
        x, y = r.uniform(12, w - 12), r.uniform(12, h - 12)
        if keep and keep[0] < x < keep[0] + keep[2] and keep[1] < y < keep[1] + keep[3]:
            continue
        if any(math.hypot(x - a, y - b) < 58 for a, b in put):
            continue
        put.append((x, y))
        c, k, a, s = colors[len(put) % len(colors)], len(put) % 3, r.uniform(0, math.pi), r.uniform(.8, 1.25)
        if k == 0:
            p += [fill(circle(x + 2, y + 4, 9 * s), "#07124A28"), fill(circle(x, y, 9 * s), c)]
            continue
        q = [(-16, -5), (16, -5), (16, 5), (-16, 5)] if k == 1 else [(-12, 10), (12, 10), (0, -13)]
        q = [(x + s * (u * math.cos(a) - v * math.sin(a)), y + s * (u * math.sin(a) + v * math.cos(a))) for u, v in q]
        p += [fill(poly(_move(q, 2, 4)), "#07124A28"), fill(poly(q), c)]
    return _vec(w, h, p)


def bubbles(color, w=160, h=300) -> dict:
    return _vec(w, h, [line(circle(x, y, r), color, 5) for x, y, r in ((60, 250, 20), (104, 190, 13), (70, 130, 28), (120, 70, 16), (84, 24, 9))])


# ------------------------------------------------------------------ campo
def pitch(color, w=1080, h=1350, sw=5) -> dict:
    """Las líneas de medio campo, en grande, para salirse de la página."""
    p = [line(circle(w * .5, h * .5, w * .36), color, sw), line(poly([(0, h * .5), (w, h * .5)], False), color, sw),
         fill(circle(w * .5, h * .5, 11), color)]
    for s in (0, 1):
        y = [0, h * .17, h * .07] if not s else [h, h - h * .17, h - h * .07]
        p.append(line(poly([(w * .17, y[0]), (w * .17, y[1]), (w * .83, y[1]), (w * .83, y[0])], False), color, sw))
        p.append(line(poly([(w * .33, y[0]), (w * .33, y[2]), (w * .67, y[2]), (w * .67, y[0])], False), color, sw))
    return _vec(w, h, p)


# ------------------------------------------------------------------ deporte
def rows(color, w=968, h=600, n=8, sw=3) -> dict:
    """Filetes de una tabla: uno por fila y el de cierre."""
    return _vec(w, h, [line(poly([(0, h * i / n), (w, h * i / n)], False), color, sw) for i in range(n + 1)])


def rays(color, w=1080, h=1350, n=16, cx=.5, cy=.5, turn=0.0) -> dict:
    """Rayos que salen de un punto y llegan a los bordes."""
    r = 1.1 * math.hypot(max(cx, 1 - cx) * w, max(cy, 1 - cy) * h)
    x, y = cx * w, cy * h
    p = []
    for i in range(n):
        a0, a1 = (2 * math.pi * (i + q) / n + turn for q in (-.25, .25))
        p.append(_clip([(x, y), (x + r * math.cos(a0), y + r * math.sin(a0)), (x + r * math.cos(a1), y + r * math.sin(a1))], w, h))
    return _vec(w, h, [fill(poly(q), color) for q in p if len(q) > 2])


def _clip(pts, w, h):
    """El polígono, recortado a la página (Sutherland-Hodgman)."""
    for ax, lim, sign in ((0, 0, 1), (0, w, -1), (1, 0, 1), (1, h, -1)):
        out = []
        for i, b in enumerate(pts):
            a = pts[i - 1]
            ia, ib = sign * (a[ax] - lim) >= 0, sign * (b[ax] - lim) >= 0
            if ia != ib:
                t = (lim - a[ax]) / (b[ax] - a[ax])
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            if ib:
                out.append(b)
        pts = out
        if not pts:
            break
    return pts


def stripes(color, w=1080, h=1350, n=9, slant=.45, part=.5) -> dict:
    """Franjas inclinadas, recortadas a la página."""
    s, d = (w + h * slant) / n, h * slant
    p = [_clip([(i * s, 0), ((i + part) * s, 0), ((i + part) * s - d, h), (i * s - d, h)], w, h) for i in range(n + 1)]
    return _vec(w, h, [fill(poly(q), color) for q in p if len(q) > 2])


def basketball(color, seam, w=900, sw=14) -> dict:
    r = w / 2
    a = [(r + r * .985 * math.cos(t), r + r * .985 * math.sin(t)) for t in (-2.25, -.89, 2.25, .89)]
    left = [(a[0][0], a[0][1]), (r * .62, r * .62), (r * .74, r), (r * .62, r * 1.38), (a[2][0], a[2][1])]
    p = [fill(circle(r, r, r), color), line(poly([(r, 4), (r, w - 4)], False), seam, sw), line(poly([(4, r), (w - 4, r)], False), seam, sw)]
    p += [line(smooth(left, False), seam, sw), line(smooth([(w - x, y) for x, y in left], False), seam, sw)]
    return _vec(w, w, p)


def court3(color, w=1080, h=900, sw=8) -> dict:
    """Media cancha de baloncesto desde arriba, con el aro abajo."""
    c, r = w / 2, w * .43
    arc = [(c + r * math.cos(t), h - 60 + r * math.sin(t)) for t in np.linspace(math.pi, 2 * math.pi, 50)]
    key = w * .16
    p = [line(poly([(c - r, h)] + arc + [(c + r, h)], False), color, sw), line(poly([(c - key, h), (c - key, h * .56), (c + key, h * .56), (c + key, h)], False), color, sw)]
    p += [line(circle(c, h * .56, key), color, sw), line(circle(c, h - 80, 30), color, sw)]
    return _vec(w, h, p)


def stub(color, w=968, h=132, cut=250, r=16) -> dict:
    """Talón de entrada con las muescas donde se corta."""
    top = [(0, 0)] + [(cut - r * math.cos(t), r * math.sin(t)) for t in np.linspace(0, math.pi, 18)] + [(w, 0)]
    low = [(w, h)] + [(cut + r * math.cos(t), h - r * math.sin(t)) for t in np.linspace(0, math.pi, 18)] + [(0, h)]
    return _vec(w, h, [fill(poly(top + low), color)])


def dashes(color, w=4, h=100, n=9) -> dict:
    s = h / n
    return _vec(w, h, [fill(poly([(0, i * s + s * .2), (w, i * s + s * .2), (w, i * s + s * .75), (0, i * s + s * .75)]), color) for i in range(n)])


def flaps(color, seam, w=968, h=76, n=14, gap=6) -> dict:
    """Paletas de panel de estación: casillas con su bisagra."""
    s, p = (w + gap) / n, []
    for i in range(n):
        x = i * s
        p.append(fill(poly([(x, 0), (x + s - gap, 0), (x + s - gap, h), (x, h)]), color))
    p.append(fill(poly([(0, h / 2 - 1.5), (w, h / 2 - 1.5), (w, h / 2 + 1.5), (0, h / 2 + 1.5)]), seam))
    return _vec(w, h, p)


def camp(sky, sun, far, near, tent, tent2, light, ink, w=900) -> dict:
    """Escena redonda: sol, montes, pinos, una tienda y un balón."""
    r = w / 2
    disc = [(r + r * math.cos(t), r + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 120, endpoint=False)]

    def inside(pts):
        out = []                                                                             # lo que sale del círculo se lleva a su borde
        for x, y in pts:
            d = math.hypot(x - r, y - r)
            k = r / d if d > r else 1
            out.append((r + (x - r) * k, r + (y - r) * k))
        return out

    def land(top):
        b = [q for q in disc if q[1] > min(y for _, y in top) - 1]
        a = sorted(b, key=lambda q: math.atan2(q[1] - r, q[0] - r))
        lo = [q for q in a if q[1] > r * 1.02]
        return poly(inside(top) + lo)
    xs = np.linspace(0, w, 60)
    p = [fill(poly(disc), sky)]
    for i in range(12):
        t0, t1 = (2 * math.pi * (i + q) / 12 for q in (-.2, .2))
        p.append(fill(poly(inside([(r, r * .86), (r + 2 * r * math.cos(t0), r * .86 + 2 * r * math.sin(t0)), (r + 2 * r * math.cos(t1), r * .86 + 2 * r * math.sin(t1))])), sun + "55"))
    p.append(fill(circle(r, r * .86, r * .34), sun))
    p.append(fill(land([(x, r * (1.02 - .16 * math.sin(x / w * 7 + .6) - .07 * math.sin(x / w * 15))) for x in xs]), far))
    p.append(fill(land([(x, r * (1.28 - .05 * math.sin(x / w * 9))) for x in xs]), near))
    for x, y, q in ((.30, 1.34, 1.0), (.44, 1.27, .72), (1.62, 1.30, .85), (1.76, 1.36, 1.1)):
        X, Y, H = x * r, y * r, q * r * .46
        for k in range(3):
            hh, ww = H * (.42 + .02 * k), H * (.30 + .09 * k)
            top = Y - H + k * H * .22
            p.append(fill(poly([(X, top), (X + ww, top + hh), (X - ww, top + hh)]), ink))
        p.append(fill(poly([(X - 6, Y - H * .2), (X + 6, Y - H * .2), (X + 6, Y), (X - 6, Y)]), ink))
    X, Y = r * .98, r * 1.62
    p.append(fill(poly([(X - r * .46, Y), (X - r * .02, Y - r * .52), (X + r * .20, Y - r * .52), (X + r * .56, Y)]), tent2))
    p.append(fill(poly([(X - r * .46, Y), (X - r * .02, Y - r * .52), (X + r * .22, Y)]), tent))
    p.append(fill(poly([(X - r * .14, Y), (X - r * .03, Y - r * .34), (X + r * .05, Y)]), ink))
    p.append(fill(circle(r * 1.62, r * 1.56, r * .10), light))
    p.append(fill(poly([(r * 1.62 + r * .042 * math.sin(t), r * 1.56 - r * .042 * math.cos(t)) for t in np.arange(5) * 1.2566]), ink))
    return _vec(w, w, p)


def ring(color, w=900, sw=10) -> dict:
    return _vec(w, w, [line(circle(w / 2, w / 2, w / 2 - sw / 2), color, sw)])


def star(color, w=100, points=5, inner=.42) -> dict:
    r = w / 2
    return _vec(w, w, [fill(poly([(r + r * (1 if i % 2 == 0 else inner) * math.sin(math.pi * i / points), r - r * (1 if i % 2 == 0 else inner) * math.cos(math.pi * i / points))
                                  for i in range(points * 2)]), color)])


def jersey(color, trim, w=200) -> dict:
    """Camiseta de frente, para el dorsal."""
    q = [(62, 10), (22, 28), (2, 78), (38, 92), (46, 76), (46, 190), (154, 190), (154, 76), (162, 92), (198, 78), (178, 28), (138, 10), (124, 24), (100, 30), (76, 24)]
    k = w / 200
    p = [fill(poly([(x * k, y * k) for x, y in q]), color), line(smooth([(62 * k, 10 * k), (76 * k, 24 * k), (100 * k, 30 * k), (124 * k, 24 * k), (138 * k, 10 * k)], False), trim, 7 * k)]
    p += [line(poly([(5 * k, 72 * k), (40 * k, 86 * k)], False), trim, 7 * k), line(poly([(195 * k, 72 * k), (160 * k, 86 * k)], False), trim, 7 * k)]
    return _vec(w, w, p)


def lanes(rope, buoy, w=1080, h=1350, n=4, step=54) -> dict:
    """Calles de una piscina vistas desde arriba: corcheras de boyas alternas."""
    p, r = [], 13
    for i in range(1, n):
        x, y, k = w * i / n, step * .5, 0
        while y < h - r:
            p.append(fill(poly([(x - r, y - step * .40), (x + r, y - step * .40), (x + r, y + step * .40), (x - r, y + step * .40)]) if k % 4 else circle(x, y, r * 1.5),
                          rope if k % 4 else buoy))
            y, k = y + step, k + 1
    return _vec(w, h, p)


def ripples(color, w=1080, h=1350, n=9, sw=8, amp=9, seed=3) -> dict:
    """Reflejos cortos del agua."""
    g, p = np.random.default_rng(seed), []
    for i in range(n * 4):
        y, x, d = (i // 4 + g.uniform(.15, .85)) * h / n, g.uniform(.02, .80) * w, g.uniform(.09, .17) * w
        xs = np.linspace(x, x + d, 22)
        p.append(line(smooth([(q, min(max(y + amp * math.sin((q - x) / d * 6.3), sw), h - sw)) for q in xs], False), color, sw))
    return _vec(w, h, p)


def podium(front, side, top, w=300, h=500, d=.16) -> dict:
    """Un bloque de podio con su cara de arriba y su costado."""
    e = w * d
    p = [fill(poly([(0, e), (w - e, e), (w - e, h), (0, h)]), front), fill(poly([(w - e, e), (w, 0), (w, h - e), (w - e, h)]), side)]
    return _vec(w, h, p + [fill(poly([(0, e), (e, 0), (w, 0), (w - e, e)]), top)])


def shirt(body, sleeve, stripe, collar, w=900) -> dict:
    """Camiseta grande con banda en diagonal, cuello, puños y escudo."""
    k = w / 200
    s = lambda pts: [(x * k, y * k) for x, y in pts]
    mir = lambda pts: [(200 - x, y) for x, y in pts]
    side = np.linspace(0, 1, 16)
    left = [(48 + 5 * math.sin(q * math.pi) * (1 - q * .4), 74 + 122 * q) for q in side]
    hem = [(48 + 104 * q, 196 + 3.5 * math.sin(q * math.pi)) for q in side]
    neck = [(77 + 46 * q, 11 + 15 * math.sin(q * math.pi)) for q in side]
    trunk = [(50, 20)] + left + hem + mir(left)[::-1] + [(150, 20)] + neck[::-1]
    arm = [(77, 11), (50, 20)] + [(50 - 20 * q, 20 + 10 * q ** 1.6) for q in side] + [(4, 70), (33, 88), (48, 70)]
    p = [fill(poly(s(arm)), sleeve), fill(poly(s(mir(arm))), sleeve), fill(poly(s(trunk)), body)]
    p.append(fill(poly(s([(50.5, 118), (149.5, 56), (149.5, 88), (52, 150)])), stripe))
    cuff = [(4, 70), (33, 88), (36.5, 82), (7.5, 64)]
    p += [fill(poly(s(cuff)), collar), fill(poly(s(mir(cuff))), collar)]
    p.append(line(smooth(s(neck), False), collar, 6 * k))
    p += [line(poly(s([(77, 13), (50, 20), (48, 74)]), False), collar, .9 * k), line(poly(s([(123, 13), (150, 20), (152, 74)]), False), collar, .9 * k)]
    p.append(fill(poly(s([(118, 44), (134, 44), (134, 54), (126, 62), (118, 54)])), collar))
    p.append(fill(poly(s([(121, 47), (131, 47), (131, 53), (126, 58), (121, 53)])), body))
    return _vec(w, 200 * k, p)


def dial(face, rim, tick, hand, w=900) -> dict:
    """Cronómetro: corona, botones, esfera y aguja."""
    c, R = w / 2, w * .42
    y = w * .56
    rot = lambda pts, a: [(c + x * math.cos(a) - q * math.sin(a), y + x * math.sin(a) + q * math.cos(a)) for x, q in pts]
    b = lambda ww, r0, r1: [(-ww, -r0), (ww, -r0), (ww, -r1), (-ww, -r1)]
    p = [fill(poly(rot(b(w * .035, R * .95, R * 1.16), 0)), rim), fill(poly(rot(b(w * .085, R * 1.13, R * 1.30), 0)), rim)]
    p += [fill(poly(rot(b(w * .03, R * .95, R * 1.12), a)), rim) for a in (-.72, .72)]
    p += [fill(circle(c, y, R), rim), fill(circle(c, y, R * .90), face)]
    for i in range(60):
        big = i % 5 == 0
        p.append(fill(poly(rot(b(5 if big else 2, R * .85, R * (.75 if big else .80)), i * math.pi / 30)), tick))
    p.append(fill(poly(rot([(0, -R * .84), (13, -R * .70), (-13, -R * .70)], .95)), hand))
    return _vec(w, w, p)


def pins(color, w=968, h=600, r=11, m=26) -> dict:
    """Los cuatro agujeros de un dorsal."""
    return _vec(w, h, [fill(circle(x, y, r), color) for x in (m, w - m) for y in (m, h - m)])


def crumple(color, w=1080, h=1350, n=26, seed=5) -> dict:
    """Confeti de papel: trocitos girados."""
    g, p = np.random.default_rng(seed), []
    for _ in range(n):
        x, y, a, u, v = g.uniform(.03, .97) * w, g.uniform(.03, .97) * h, g.uniform(0, 3.14), g.uniform(9, 20), g.uniform(5, 9)
        p.append(fill(poly(_clip([(x + q * math.cos(a) - e * math.sin(a), y + q * math.sin(a) + e * math.cos(a)) for q, e in ((-u, -v), (u, -v), (u, v), (-u, v))], w, h)), color))
    return _vec(w, h, p)


ART = {n: f for n, f in list(globals().items()) if callable(f) and getattr(f, "__module__", "") == __name__ and not n.startswith("_")
       and n not in ("poly", "smooth", "circle", "fill", "line")}
