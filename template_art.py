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


# ------------------------------------------------------------------ celebraciones
def _leaf(x, y, a, n, w):
    """Hoja apuntada desde (x, y) en la dirección `a`."""
    t = np.linspace(0, 1, 9)
    up = [(n * q, w * math.sin(math.pi * q ** .8)) for q in t]
    pts = up + [(u, -v) for u, v in up[-2:0:-1]]
    return smooth([(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a)) for u, v in pts])


def branch(stem, leaf, leaf2, fruit="", w=300, h=900, n=11, bend=.5, seed=2) -> dict:
    """Rama de olivo que sube con una curva; `fruit` pone aceitunas."""
    g = np.random.default_rng(seed)
    t = np.linspace(0, 1, 40)
    xs, ys = w * (.5 + bend * .5 * np.sin(t * math.pi * .9 - .4) - bend * .12), h * (.98 - .92 * t)
    p = [line(smooth(list(zip(xs, ys))[::4], False), stem, w * .018)]
    for i in range(n * 2):
        q = .06 + .93 * i / (n * 2 - 1)
        x, y = np.interp(q, t, xs), np.interp(q, t, ys)
        d = math.atan2(np.interp(min(q + .02, 1), t, ys) - np.interp(q - .02, t, ys), np.interp(min(q + .02, 1), t, xs) - np.interp(q - .02, t, xs))
        side = 1 if i % 2 else -1
        a = d + side * g.uniform(.55, .95) * (1 - q * .55)
        size = w * (.40 - .17 * q) * g.uniform(.85, 1.1)
        p.append(fill(_leaf(x, y, a, size, size * .15), leaf if (i // 2) % 2 else leaf2))
        if fruit and i % 5 == 2:
            p.append(fill(circle(x + side * w * .07, y + w * .05, w * .034, w * .045), fruit))
    return _vec(w, h, p)


def arches(colors, w=900, h=1200, step=54) -> dict:
    """Arcos uno dentro de otro, como una puerta."""
    p = []
    for i, c in enumerate(colors):
        d = i * step
        r = w / 2 - d
        a = np.linspace(math.pi, 2 * math.pi, 40)
        p.append(fill(poly([(d, h)] + [(w / 2 + r * math.cos(t), w / 2 + r * math.sin(t)) for t in a] + [(w - d, h)]), c))
    return _vec(w, h, p)


def ribbon(color, dash, w=600, h=1000, n=5, sw=64) -> dict:
    """Camino que baja haciendo eses; `n` curvas."""
    y = np.linspace(sw * .6, h - sw * .6, 90)
    x = w / 2 + (w / 2 - sw * .7) * np.sin((y - y[0]) / (y[-1] - y[0]) * math.pi * n)
    d = smooth(list(zip(x, y))[::3] + [(x[-1], y[-1])], False)
    p = [line(d, color, sw), fill(circle(x[0], y[0], sw / 2), color), fill(circle(x[-1], y[-1], sw / 2), color)]
    for i in range(1, 88, 4):
        p.append(line(poly([(x[i], y[i]), (x[i + 2], y[i + 2])], False), dash, sw * .07))
    return _vec(w, h, p)


def cloth(stripe, w=1080, h=1350, n=12) -> dict:
    """Mantel de rayas."""
    s = w / n
    return _vec(w, h, [fill(poly([(s * (i + .3), 0), (s * (i + .7), 0), (s * (i + .7), h), (s * (i + .3), h)]), stripe) for i in range(n)])


def place_setting(plate, rim, metal, w=1080, h=860) -> dict:
    """Plato grande desde arriba, con tenedor y cuchillo."""
    p = []
    c, y, r = w / 2, h / 2, w * .395
    p += [fill(circle(c, y, r), plate), line(circle(c, y, r * .955), rim, r * .03), line(circle(c, y, r * .90), rim, r * .008)]
    u, L = w * .012, w * .30
    x = w * .055
    for k in (-1.5, -.5, .5, 1.5):
        p.append(fill(poly([(x + k * u * 1.5 - u * .42, y - L), (x + k * u * 1.5 + u * .42, y - L), (x + k * u * 1.5 + u * .42, y - L * .62), (x + k * u * 1.5 - u * .42, y - L * .62)]), metal))
    p.append(fill(smooth([(x - u * 2.7, y - L * .66), (x + u * 2.7, y - L * .66), (x + u * 2.2, y - L * .42), (x + u * .8, y - L * .30), (x + u * 1.2, y + L * .9), (x, y + L), (x - u * 1.2, y + L * .9), (x - u * .8, y - L * .30), (x - u * 2.2, y - L * .42)], k=9), metal))
    x = w * .945
    p.append(fill(smooth([(x - u * 1.1, y - L), (x + u * 1.4, y - L * .82), (x + u * 1.6, y - L * .2), (x + u * .7, y - L * .02), (x + u * 1.2, y + L * .9), (x, y + L), (x - u * 1.2, y + L * .9), (x - u * 1.1, y)], k=9), metal))
    return _vec(w, h, p)


def tiles(ground, ink, spot, w=1080, h=1350, n=9) -> dict:
    """Cenefa de azulejos alrededor de la página: flor de cuatro hojas en cada pieza."""
    s = w / n
    m = max(int(round(h / s)), 3)
    v = h / m
    p = []
    for i in range(n):
        for j in range(m):
            if 0 < i < n - 1 and 0 < j < m - 1:
                continue
            x, y = i * s, j * v
            p.append(fill(poly([(x + 2, y + 2), (x + s - 2, y + 2), (x + s - 2, y + v - 2), (x + 2, y + v - 2)]), ground))
            cx, cy = x + s / 2, y + v / 2
            for a in range(4):
                t = math.pi / 4 + a * math.pi / 2
                p.append(fill(_leaf(cx + s * .06 * math.cos(t), cy + v * .06 * math.sin(t), t, s * .46, s * .125), ink))
                t += math.pi / 4
                p.append(fill(_leaf(cx, cy, t, s * .30, s * .05), spot))
            p.append(fill(circle(cx, cy, s * .07), ground))
            p.append(fill(circle(cx, cy, s * .04), ink))
    return _vec(w, h, p)


def garland(colors, cord, w=1080, h=300, n=11, sag=.45, bulbs=False) -> dict:
    """Guirnalda de banderines (o de bombillas) colgada de lado a lado."""
    f = lambda x: 12 + 4 * sag * h * (x / w) * (1 - x / w)
    xs = np.linspace(0, w, 24)
    p = [line(smooth([(x, f(x)) for x in xs], False), cord, 5)]
    s = w / n
    for i in range(n):
        c = colors[i % len(colors)]
        x0, x1 = (i + .10) * s, (i + .90) * s
        if bulbs:
            x = (i + .5) * s
            p += [fill(poly([(x - 9, f(x)), (x + 9, f(x)), (x + 9, f(x) + 20), (x - 9, f(x) + 20)]), cord), fill(circle(x, f(x) + 40, 21, 25), c)]
        else:
            q = h * .46
            p.append(fill(poly([(x0, f(x0)), (x1, f(x1)), (x1, f(x1) + q), ((x0 + x1) / 2, f((x0 + x1) / 2) + q * .66), (x0, f(x0) + q)]), c))
            m = (x0 + x1) / 2
            p.append(fill(circle(m, f(m) + q * .30, s * .10), cord))
    return _vec(w, h, p)


def envelope(paper, inside, letter, edge, seal, w=900, h=1000) -> dict:
    """Sobre abierto con la carta que asoma. La carta queda libre para el texto."""
    t = h * .46
    p = [fill(poly([(0, t), (w / 2, h * .10), (w, t)]), inside), fill(poly([(w * .02, t), (w / 2, h * .13), (w * .98, t)]), edge)]
    p.append(fill(poly([(w * .08, 0), (w * .92, 0), (w * .92, h * .8), (w * .08, h * .8)]), letter))
    p += [fill(poly([(0, t), (w * .52, h * .76), (0, h)]), paper), fill(poly([(w, t), (w * .48, h * .76), (w, h)]), paper)]
    p += [fill(poly([(0, h), (w / 2, h * .69), (w, h)]), inside), line(poly([(0, h), (w / 2, h * .69), (w, h)], False), edge, 4)]
    p += [fill(circle(w / 2, h * .80, w * .062), seal), line(circle(w / 2, h * .80, w * .045), letter, 4)]
    x, y, q = w / 2, h * .803, w * .021
    heart = [(x, y + q), (x - q * 1.05, y - q * .1), (x - q * .6, y - q * .9), (x, y - q * .35), (x + q * .6, y - q * .9), (x + q * 1.05, y - q * .1)]
    p.append(fill(smooth(heart, k=7), letter))
    return _vec(w, h, p)


def paper_boat(light, mid, dark, sea, sea2, foam, sun, w=1080, h=900) -> dict:
    """Barco de papel en un mar tranquilo, con el sol detrás."""
    y = h * .70
    xs = np.linspace(0, w, 30)
    sw = lambda base, amp, n, ph: [(x, base + amp * math.sin(x / w * 2 * math.pi * n + ph)) for x in xs] + [(w, h), (0, h)]
    p = [fill(circle(w * .5, h * .44, h * .40), sun)]
    p.append(fill(poly(sw(y - 30, 12, 3, 0)), sea2))
    c = w * .5
    B = lambda pts: poly([(c + a * w * .30, y + 26 + b * w * .30) for a, b in pts])
    p += [fill(B([(-.52, -.42), (0, -1.12), (0, -.42)]), light), fill(B([(.52, -.42), (0, -1.12), (0, -.42)]), mid)]
    p += [fill(B([(-1.05, -.50), (-.10, -.36), (.0, 0), (-.62, 0)]), light), fill(B([(1.05, -.50), (.10, -.36), (0, 0), (.62, 0)]), mid)]
    p += [fill(B([(-.52, -.42), (.52, -.42), (0, -.02)]), dark)]
    p += [fill(B([(-1.05, -.50), (0, -.14), (1.05, -.50), (.62, 0), (-.62, 0)]), light), fill(B([(0, -.14), (1.05, -.50), (.62, 0), (0, 0)]), mid)]
    p.append(fill(poly(sw(y + 14, 13, 4, 1.3)), sea))
    for a, b, d in ((.05, .83, .13), (.80, .80, .14), (.03, .95, .10), (.86, .93, .11)):
        p.append(line(smooth([(w * a + d * w * q, h * b + 7 * math.sin(q * 6.3)) for q in np.linspace(0, 1, 9)], False), foam, 7))
    return _vec(w, h, p)


def mobile(bar, moon, star_, cloud, dot, w=1000, h=700) -> dict:
    """Móvil de cuna: una barra, hilos, luna, estrellas y nubes."""
    c = w / 2
    p = [line(poly([(c, 0), (c, 90)], False), bar, 5), line(smooth([(w * .06, 150), (w * .28, 104), (c, 90), (w * .72, 104), (w * .94, 150)], False), bar, 13)]

    def cloud_(x, y, r):
        base = [fill(circle(x + a * r, y + b * r, q * r), cloud) for a, b, q in ((-.75, .16, .42), (-.2, -.16, .58), (.42, -.04, .50), (.86, .20, .36))]
        return base + [fill(poly([(x - .80 * r, y + .16 * r), (x + .88 * r, y + .16 * r), (x + .88 * r, y + .565 * r), (x - .78 * r, y + .575 * r)]), cloud)]

    def star5(x, y, r, a=0.0):
        return fill(smooth([(x + r * (1 if i % 2 == 0 else .52) * math.sin(math.pi * i / 5 + a), y - r * (1 if i % 2 == 0 else .52) * math.cos(math.pi * i / 5 + a)) for i in range(10)], k=9), star_)
    hang = ((.06, 150, .50), (.28, 104, .74), (.50, 90, .46), (.72, 104, .78), (.94, 150, .52))
    p += [line(poly([(w * x, y), (w * x, h * b)], False), bar, 4) for x, y, b in hang]
    p += [star5(w * .06 + 14, h * .56, 58, .2)] + cloud_(w * .28, h * .82, 96)
    m = [(math.cos(t), math.sin(t)) for t in np.linspace(-1.95, 1.95, 30)]
    X, Y, r = w * .50 + 20, h * .60, 104
    inner = [(X - r * .30 + .74 * r * a, Y + .80 * r * b) for a, b in m]
    q = [(X + r * a - 40, Y + r * b) for a, b in m]
    p.append(fill(poly(q + [(x - 30, y) for x, y in inner[::-1]]), moon))
    p += cloud_(w * .72, h * .86, 80) + [star5(w * .94 - 14, h * .58, 52, -.2)]
    p += [fill(circle(w * x, h * y, 13), dot) for x, y in ((.06, .36), (.28, .44), (.72, .46), (.94, .38), (.28, .60), (.72, .62))]
    return _vec(w, h, p)


def instant(body, band, lens, glass, dark, colors, paper, w=900, h=1100) -> dict:
    """Cámara instantánea con una copia que sale por abajo (la copia, en blanco para el QR)."""
    b = h * .60
    rr = lambda x, y, u, v, q: poly([(x + (q if s in (0, 3) else u - q) + q * math.cos(t), y + (q if s in (0, 1) else v - q) + q * math.sin(t))
                                     for s, a in ((0, math.pi), (1, 1.5 * math.pi), (2, 0), (3, .5 * math.pi)) for t in np.linspace(a, a + math.pi / 2, 7)])
    p = [fill(rr(0, h * .04, w, b, 90), body), fill(poly([(0, h * .345), (w, h * .345), (w, h * .43), (0, h * .43)]), band)]
    for i, c in enumerate(colors):
        s = h * .085 / len(colors)
        p.append(fill(poly([(0, h * .345 + i * s), (w, h * .345 + i * s), (w, h * .345 + (i + 1) * s), (0, h * .345 + (i + 1) * s)]), c))
    p += [fill(circle(w * .5, h * .30, w * .235), dark), fill(circle(w * .5, h * .30, w * .185), lens), fill(circle(w * .5, h * .30, w * .115), dark),
          fill(circle(w * .455, h * .27, w * .036), glass)]
    p += [fill(rr(w * .075, h * .09, w * .15, h * .075, 16), dark), fill(rr(w * .74, h * .085, w * .19, h * .09, 18), glass), fill(circle(w * .15, h * .27, w * .045), colors[0])]
    p += [fill(rr(w * .10, h * .53, w * .80, h * .045, 16), dark), fill(poly([(w * .16, h * .552), (w * .84, h * .552), (w * .84, h), (w * .16, h)]), paper)]
    return _vec(w, h, p)


def vinyl(disc, groove, shine, label, w=1000) -> dict:
    """Disco de vinilo con sus surcos y la galleta en color, libre para el texto."""
    c = w / 2
    p = [fill(circle(c, c, c), disc)]
    p += [line(circle(c, c, c * r), groove, 3) for r in (.95, .90, .85, .80, .75, .70, .65, .60, .55)]
    for a in (-.80, 2.34):
        t = np.linspace(a - .17, a + .17, 10)
        p.append(fill(poly([(c + c * .97 * math.cos(x), c + c * .97 * math.sin(x)) for x in t] + [(c + c * .48 * math.cos(x), c + c * .48 * math.sin(x)) for x in t[::-1]]), shine))
    return _vec(w, w, p + [fill(circle(c, c, c * .46), label)])


def tonearm(metal, dark, w=300, h=820) -> dict:
    """Brazo del tocadiscos."""
    p = [fill(circle(w * .72, h * .13, w * .24), dark), fill(circle(w * .72, h * .13, w * .14), metal)]
    p.append(line(smooth([(w * .72, h * .02), (w * .72, h * .55), (w * .55, h * .74), (w * .26, h * .90)], False), metal, 20))
    p.append(fill(poly([(w * .33, h * .82), (w * .45, h * .87), (w * .22, h * .99), (w * .08, h * .93)]), dark))
    return _vec(w, h, p)


def _rr(x, y, u, v, q):
    return poly([(x + (q if s in (0, 3) else u - q) + q * math.cos(t), y + (q if s in (0, 1) else v - q) + q * math.sin(t))
                 for s, a in ((0, math.pi), (1, 1.5 * math.pi), (2, 0), (3, .5 * math.pi)) for t in np.linspace(a, a + math.pi / 2, 7)])


def suitcase(body, edge, strap, metal, c1, c2, c3, light, w=1000, h=860) -> dict:
    """Maleta con pegatinas de viaje; el centro queda libre."""
    y = h * .16
    p = [line(_rr(w * .36, h * .03, w * .28, h * .22, 40), strap, 30), fill(_rr(0, y, w, h - y - 24, 70), edge), fill(_rr(16, y + 16, w - 32, h - y - 56, 58), body)]
    for x in (.10, .84):
        p.append(fill(poly([(w * x, y + 16), (w * x + w * .06, y + 16), (w * x + w * .06, h - 40), (w * x, h - 40)]), strap))
        p.append(fill(_rr(w * x - 9, y + h * .10, w * .06 + 18, 50, 8), metal))
    p += [fill(_rr(w * x, h - 34, w * .08, 34, 12), edge) for x in (.12, .80)]
    a, b = w * .285, y + h * .14
    p += [fill(circle(a, b, w * .072), c1), line(circle(a, b, w * .058), light, 4)]
    p.append(fill(poly([(a - 34, b + 10), (a + 38, b - 18), (a + 42, b - 8), (a + 8, b + 16), (a - 4, b + 40), (a - 14, b + 40), (a - 10, b + 18), (a - 30, b + 22)]), light))
    a, b = w * .70, y + h * .125
    p += [fill(poly([(a - 92, b - 52), (a + 88, b - 66), (a + 96, b + 44), (a - 84, b + 58)]), c2), fill(circle(a + 40, b - 16, 20), light)]
    p.append(fill(poly([(a - 78, b + 44), (a - 30, b - 22), (a + 4, b + 16), (a + 26, b - 4), (a + 82, b + 34)]), c3))
    return _vec(w, h, p)


def balloon(colors, basket, rope, w=700, h=1000) -> dict:
    """Globo aerostático de gajos."""
    c, r, y = w / 2, w * .49, w * .50
    f = lambda k: [(c + k * r * math.sin(t) * (1 if t < 1.9 else 1 - .62 * ((t - 1.9) / 1.0) ** 1.5), y - r * math.cos(t) * (1 if t < 1.6 else 1.32)) for t in np.linspace(0, 2.9, 40)]
    p, n = [], len(colors)
    ks = [math.sin(q) for q in np.linspace(-math.pi / 2, math.pi / 2, n + 1)]
    for i, col in enumerate(colors):
        p.append(fill(poly(f(ks[i]) + f(ks[i + 1])[::-1]), col))
    b = f(1)[-1][1]
    p += [line(poly([(c + k * w * .075, b - 6), (c + k * w * .085, h * .86)], False), rope, 5) for k in (-1, -.35, .35, 1)]
    p += [fill(_rr(c - w * .11, h * .86, w * .22, h * .13, 24), basket), fill(_rr(c - w * .125, h * .85, w * .25, h * .032, 14), rope)]
    return _vec(w, h, p)


def clouds(color, w=1080, h=1350, seed=4, n=6) -> dict:
    """Nubes de borde redondo repartidas a los lados."""
    g, p = np.random.default_rng(seed), []
    for i in range(n):
        r = g.uniform(60, 100)
        x, y = (g.uniform(r * 1.3, w * .24) if i % 2 else g.uniform(w * .76, w - r * 1.3)), h * (i + .5) / n
        d = [(-.75, .16, .42), (-.2, -.16, .58), (.42, -.04, .50), (.86, .20, .36)]
        p += [fill(circle(x + a * r, y + b * r, q * r), color) for a, b, q in d]
        p.append(fill(poly([(x - .80 * r, y + .16 * r), (x + .88 * r, y + .16 * r), (x + .88 * r, y + .565 * r), (x - .78 * r, y + .575 * r)]), color))
    return _vec(w, h, p)


def postcard(paper, rule, red, blue, stamp, sun, hill, sea, w=1000, h=1240) -> dict:
    """Postal por detrás: borde de correo aéreo, sello, matasellos y renglones."""
    p, s, n = [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), paper)], 40, 0
    for a, b, vert in ((0, w, 0), (h - 22, w, 0), (0, h, 1), (w - 22, h, 1)):
        k = int(b // s)
        for i in range(k):
            u0, u1 = b * i / k + 4, b * (i + .62) / k + 4
            q = [(u0 + 10, a), (u1 + 10, a), (u1 - 10, a + 22), (u0 - 10, a + 22)]
            q = [(min(max(u, 0), b), v) for u, v in q]
            p.append(fill(poly([(v, u) for u, v in q] if vert else q), (red, blue)[n % 2]))
            n += 1
    x, y, u, v, r = w * .70, h * .055, w * .235, h * .215, 9
    edge = []
    for (x0, y0), (x1, y1) in zip(((x, y), (x + u, y), (x + u, y + v), (x, y + v)), ((x + u, y), (x + u, y + v), (x, y + v), (x, y))):
        L = math.hypot(x1 - x0, y1 - y0)
        dx, dy, m = (x1 - x0) / L, (y1 - y0) / L, int(L // (r * 3))
        for i in range(m):
            q = L * (i + .5) / m
            edge.append((x0 + dx * (q - L / m / 2), y0 + dy * (q - L / m / 2)))
            edge += [(x0 + dx * (q - r * math.cos(t)) - dy * r * math.sin(t), y0 + dy * (q - r * math.cos(t)) + dx * r * math.sin(t)) for t in np.linspace(0, math.pi, 7)]
    p.append(fill(poly(edge), stamp))
    x, y, u, v = x + 22, y + 22, u - 44, v - 44
    p += [fill(poly([(x, y), (x + u, y), (x + u, y + v), (x, y + v)]), sea), fill(circle(x + u * .62, y + v * .36, u * .17), sun)]
    p.append(fill(smooth([(x, y + v * .80), (x + u * .28, y + v * .52), (x + u * .55, y + v * .70), (x + u * .8, y + v * .58), (x + u, y + v * .66), (x + u, y + v), (x, y + v)], k=9), hill))
    cx, cy = w * .655, h * .165
    p += [line(circle(cx, cy, q), rule, 4) for q in (84, 62)]
    for i in range(4):
        yy = cy - 42 + i * 28
        p.append(line(smooth([(cx + 84 + q * 24, yy + 8 * math.sin(q * 1.5)) for q in range(9)], False), rule, 4))
    return _vec(w, h, p)


def lines(color, w=800, h=300, n=4, sw=3) -> dict:
    """Renglones."""
    return _vec(w, h, [line(poly([(0, h * (i + 1) / n - sw), (w, h * (i + 1) / n - sw)], False), color, sw) for i in range(n)])


def tear_pad(back, page, page2, curl, ring, w=800, h=880) -> dict:
    """Taco de calendario con hojas debajo y una esquina que se levanta."""
    p = [fill(_rr(30, 40, w - 30, h - 44, 18), page2), fill(_rr(16, 40, w - 34, h - 58, 18), curl)]
    q = w * .17
    p.append(fill(poly([(0, 60), (w - 40, 60), (w - 40, h - 90 - q), (w - 40 - q, h - 90), (0, h - 90)]), page))
    p.append(fill(smooth([(w - 40, h - 90 - q), (w - 40 - q * .80, h - 90 - q * .92), (w - 40 - q, h - 90)], k=9), curl))
    p.append(fill(_rr(0, 30, w - 40, h * .17, 16), back))
    for x in np.linspace(w * .10, w * .85, 7):
        p += [fill(circle(x, 62, 15), page2), line(poly([(x, 4), (x, 60)], False), ring, 14)]
    return _vec(w, h, p)


def awning(c1, c2, shade, w=1080, h=330, n=10) -> dict:
    """Toldo de mercado con faldón de ondas."""
    s, y = w / n, h * .62
    p = []
    for i in range(n):
        c = (c1, c2)[i % 2]
        x0, x1 = i * s, (i + 1) * s
        t = np.linspace(0, math.pi, 14)
        p.append(fill(poly([(x0, 0), (x1, 0), (x1, y)] + [((x0 + x1) / 2 + s / 2 * math.cos(a), y + (h - y) * math.sin(a)) for a in t] + [(x0, y)]), c))
    p.append(fill(poly([(0, y - 14), (w, y - 14), (w, y), (0, y)]), shade))
    return _vec(w, h, p)


def crate(wood, dark, fruit, fruit2, leaf, w=360, h=300) -> dict:
    """Caja de fruta."""
    p = []
    for i, (x, y) in enumerate(((.16, .34), (.38, .26), (.62, .27), (.84, .34), (.27, .46), (.50, .42), (.73, .46))):
        p += [fill(circle(w * x, h * y, w * .125), (fruit, fruit2)[i % 2]), fill(_leaf(w * x, h * y - w * .115, -.7, w * .11, w * .03), leaf)]
    p.append(fill(poly([(0, h * .48), (w, h * .48), (w, h), (0, h)]), dark))
    p += [fill(poly([(0, h * a), (w, h * a), (w, h * a + h * .14), (0, h * a + h * .14)]), wood) for a in (.48, .66, .84)]
    p += [fill(poly([(x, h * .48), (x + w * .07, h * .48), (x + w * .07, h), (x, h)]), wood) for x in (0, w * .93)]
    return _vec(w, h, p)


def ripples_warp(colors, w=1080, h=1350, n=11, cx=.5, cy=.42, lobes=5, amp=.16, core=.29) -> dict:
    """Ondas psicodélicas: anillos que se retuercen, en colores que se repiten; llegan al borde."""
    R, p = 1.25 * math.hypot(w, h) * .62, []
    x, y = cx * w, cy * h
    for i in range(n):
        q = 1 - (1 - core) * i / (n - 1)
        t = np.linspace(0, 2 * math.pi, 120, endpoint=False)
        r = R * q * (1 + amp * np.sin(lobes * t + i * .42) * (1.15 - q * .5))
        pts = _clip([(x + a * math.cos(b), y + a * math.sin(b)) for a, b in zip(r, t)], w, h)
        if len(pts) > 2:
            p.append(fill(poly(pts), colors[(i - n) % len(colors)]))
    return _vec(w, h, p)


def curtain(red, dark, light, gold, w=1080, h=1350) -> dict:
    """Telón que se abre: dos cortinas recogidas y la bambalina arriba."""
    p = []
    n = 6
    for side in (0, 1):
        f = (lambda x: x) if side == 0 else (lambda x: w - x)
        for i in range(n):
            a, b = i / n, (i + 1) / n
            def edge(q):
                t = np.linspace(0, 1, 26)
                # ancho del telón: abierto arriba, recogido a media altura, suelto abajo
                k = .46 - .30 * np.exp(-((t - .62) / .16) ** 2) - .10 * t
                return [(f(q * v * w), u * h) for v, u in zip(k, t)]
            p.append(fill(poly(edge(a) + edge(b)[::-1]), (red, dark, red, light, red, dark)[i]))
        p.append(fill(_rr(f(0) if side == 0 else w - w * .125, h * .605, w * .125, h * .026, 10), gold))
    m = 6
    s = w / m
    for i in range(m):
        x = i * s
        t = np.linspace(0, math.pi, 16)
        p.append(fill(poly([(x, 0), (x + s, 0), (x + s, h * .05)] + [(x + s / 2 + s / 2 * math.cos(a), h * .05 + h * .07 * math.sin(a)) for a in t] + [(x, h * .05)]), (dark, light)[i % 2]))
        p.append(line(poly([(x + s / 2 + s / 2 * math.cos(a), h * .05 + h * .07 * math.sin(a)) for a in t], False), gold, 9))
    return _vec(w, h, p)


def notebook(paper, grid, wire, w=1000, h=1240, step=40) -> dict:
    """Cuaderno de espiral con cuadrícula."""
    p = [fill(_rr(0, 40, w, h - 40, 26), paper)]
    p += [line(poly([(x, 110), (x, h - 14)], False), grid, 2) for x in np.arange(step, w, step)]
    p += [line(poly([(10, y), (w - 10, y)], False), grid, 2) for y in np.arange(120, h - 14, step)]
    for x in np.linspace(60, w - 60, 17):
        p += [fill(circle(x, 74, 11), wire), line(smooth([(x, 74), (x - 13, 34), (x, 6), (x + 13, 34), (x + 3, 58)], False), wire, 8)]
    return _vec(w, h, p)


def sound(colors, w=1080, h=600, n=23) -> dict:
    """Onda de sonido en barras redondas."""
    p, s = [], w / n
    for i in range(n):
        q = .16 + .84 * abs(math.sin(i * .55 + .4) * math.cos(i * .21)) * (1 - abs(i - n / 2) / n * .5)
        b = h * min(q, 1)
        p.append(fill(_rr(i * s + s * .16, (h - b) / 2, s * .68, b, min(s * .34, b / 2)), colors[i % len(colors)]))
    return _vec(w, h, p)


def medal(gold, gold2, rim, tape1, tape2, w=700, h=1100) -> dict:
    """Medalla grande con su cinta; el centro queda libre."""
    c, r = w / 2, w * .46
    y = h - r - 6
    p = [fill(poly([(w * .06, 0), (w * .36, 0), (w * .62, h * .46), (w * .40, h * .52)]), tape2), fill(poly([(w * .94, 0), (w * .64, 0), (w * .38, h * .46), (w * .60, h * .52)]), tape1)]
    p.append(fill(poly([(w * .15, 0), (w * .27, 0), (w * .54, h * .48), (w * .48, h * .50)]), gold))
    p.append(fill(poly([(w * .85, 0), (w * .73, 0), (w * .46, h * .48), (w * .52, h * .50)]), gold))
    t = np.linspace(0, 2 * math.pi, 180, endpoint=False)
    p += [fill(poly([(c + r * (1 + .025 * math.cos(30 * a)) * math.cos(a), y + r * (1 + .025 * math.cos(30 * a)) * math.sin(a)) for a in t]), gold), fill(circle(c, y, r * .86), gold2),
          line(circle(c, y, r * .80), rim, 4)]
    for side in (1, -1):
        for k in range(9):
            a = math.pi / 2 - side * (.35 + k * .245)
            x0, y0 = c + r * .66 * math.cos(a), y + r * .66 * math.sin(a)
            p.append(fill(_leaf(x0, y0, a - side * 1.05, r * .20, r * .045), rim))
            p.append(fill(_leaf(x0, y0, a - side * 2.0, r * .17, r * .038), rim))
    return _vec(w, h, p)


def balloon_arch(colors, w=1080, h=1350, seed=6) -> dict:
    """Arco de globos por la izquierda y por arriba."""
    g, p, pts = np.random.default_rng(seed), [], []
    for q in np.linspace(0, 1, 34):
        a = math.pi * (1.02 + .60 * q)
        pts.append((w * .92 + w * .84 * math.cos(a), h * .86 + h * .80 * math.sin(a)))
    k = 0
    for x, y in pts:
        for _ in range(3):
            r = g.choice([26, 38, 54, 68]) * w / 1080
            u, v = x + g.normal(0, 34), y + g.normal(0, 34)
            u, v = min(max(u, r + 2), w - r - 2), min(max(v, r * 1.12 + 2), h - r * 1.2)
            c = colors[k % len(colors)]
            k += 1
            p += [fill(circle(u, v, r, r * 1.12), c), fill(poly([(u, v + r * 1.08), (u + r * .14, v + r * 1.24), (u - r * .14, v + r * 1.24)]), c), fill(circle(u - r * .36, v - r * .46, r * .13, r * .21), "#FFFFFF99")]
    return _vec(w, h, p)


def house(wall, roof, door, window, frame, bush, path, w=1000, h=780) -> dict:
    """Casa de pueblo de frente."""
    p = [fill(poly([(w * .40, h), (w * .60, h), (w * .56, h * .90), (w * .44, h * .90)]), path), fill(poly([(w * .12, h * .36), (w * .88, h * .36), (w * .88, h * .92), (w * .12, h * .92)]), wall)]
    p += [fill(poly([(w * .70, h * .04), (w * .78, h * .04), (w * .78, h * .30), (w * .70, h * .30)]), wall), fill(poly([(w * .69, h * .02), (w * .79, h * .02), (w * .79, h * .06), (w * .69, h * .06)]), roof)]
    p.append(fill(poly([(w * .06, h * .40), (w * .22, h * .10), (w * .78, h * .10), (w * .94, h * .40)]), roof))
    t = np.linspace(math.pi, 2 * math.pi, 16)
    p.append(fill(poly([(w * .43, h * .92)] + [(w * .5 + w * .07 * math.cos(a), h * .62 + w * .07 * math.sin(a)) for a in t] + [(w * .57, h * .92)]), door))
    p.append(fill(circle(w * .552, h * .76, w * .008), frame))
    for x in (.18, .67):
        p += [fill(poly([(w * x, h * .50), (w * (x + .15), h * .50), (w * (x + .15), h * .72), (w * x, h * .72)]), frame)]
        p += [fill(poly([(w * (x + .012 + .066 * i), h * (.515 + .098 * j)), (w * (x + .072 + .066 * i), h * (.515 + .098 * j)), (w * (x + .072 + .066 * i), h * (.603 + .098 * j)), (w * (x + .012 + .066 * i), h * (.603 + .098 * j))]), window)
              for i in (0, 1) for j in (0, 1)]
        p.append(fill(_rr(w * (x - .01), h * .72, w * .17, h * .045, 6), door))
        p += [fill(circle(w * (x + .01 + .032 * i), h * .715, w * .022), bush) for i in range(5)]
    p += [fill(circle(w * a, h * b, w * r), bush) for a, b, r in ((.07, .88, .07), (.15, .91, .055), (.93, .88, .07), (.85, .91, .055))]
    return _vec(w, h, p)


def bouncy(c1, c2, c3, dark, light, w=1000, h=860) -> dict:
    """Castillo hinchable."""
    p = []
    y = h * .74
    p.append(fill(_rr(w * .13, h * .34, w * .74, h * .46, 30), c2))
    for i in range(5):
        x = w * (.19 + .125 * i)
        p.append(fill(_rr(x, h * .28, w * .10, h * .16, 22), c1 if i % 2 else c3))
    t = np.linspace(math.pi, 2 * math.pi, 18)
    p.append(fill(poly([(w * .33, y)] + [(w * .5 + w * .17 * math.cos(a), h * .58 + w * .13 * math.sin(a)) for a in t] + [(w * .67, y)]), dark))
    for x in (.02, .80):
        for k in range(4):
            p.append(fill(_rr(w * x, h * (.28 + .115 * k), w * .18, h * .135, 34), (c1, c3)[k % 2]))
        p.append(fill(smooth([(w * x - 4, h * .29), (w * (x + .05), h * .15), (w * (x + .09), h * .03), (w * (x + .13), h * .15), (w * (x + .18) + 4, h * .29)], k=7), c2))
        m = w * (x + .09)
        p += [line(poly([(m, h * .05), (m, 4)], False), dark, 5), fill(poly([(m, 4), (m + w * .06, h * .022), (m, h * .042)]), light)]
    p += [fill(_rr(0, y, w, h * .20, 60), c1), fill(_rr(w * .04, y + h * .05, w * .92, h * .05, 20), c3)]
    p += [fill(circle(w * x, h * .42, w * .022), light) for x in (.11, .89)]
    return _vec(w, h, p)


def lemons(skin, shade, leaf, leaf2, stem, w=1000, h=520) -> dict:
    """Ramo de limones tumbado."""
    p = [line(smooth([(w * .06, h * .36), (w * .3, h * .22), (w * .55, h * .24), (w * .94, h * .42)], False), stem, 11)]
    for i, (x, y, a) in enumerate(((.12, .33, 2.6), (.20, .27, -1.9), (.30, .22, -.9), (.42, .22, -2.0), (.52, .23, -.8), (.62, .26, -1.7), (.76, .31, -.7), (.88, .38, .4), (.36, .24, 1.9), (.60, .26, 1.0), (.84, .37, 1.6), (.14, .33, 1.5))):
        p.append(fill(_leaf(w * x, h * y, a, w * .155, w * .034), (leaf, leaf2)[i % 2]))
    for x, y, r, a in ((.27, .60, .098, .5), (.50, .66, .112, -.35), (.73, .64, .096, .2)):
        c, q = w * x, h * y
        p.append(line(poly([(c, q), (c - 10, h * .25)], False), stem, 7))
        t = np.linspace(0, 2 * math.pi, 40, endpoint=False)
        f = lambda k, dx=0.0: [(c + dx + k * w * r * ((1.0 + .22 * abs(math.cos(b)) ** 14) * math.cos(b) * math.cos(a) - .78 * math.sin(b) * math.sin(a)),
                                q + k * w * r * ((1.0 + .22 * abs(math.cos(b)) ** 14) * math.cos(b) * math.sin(a) + .78 * math.sin(b) * math.cos(a))) for b in t]
        p += [fill(smooth(f(1)), shade), fill(smooth(f(.86, -w * .009)), skin)]
    return _vec(w, h, p)


def lanyard(card, strap, strap2, clip, w=760, h=1240) -> dict:
    """Pase colgado de una cinta."""
    c = w / 2
    p = [fill(poly([(w * .10, 0), (w * .24, 0), (c + 26, h * .19), (c - 26, h * .19)]), strap2), fill(poly([(w * .90, 0), (w * .76, 0), (c - 26, h * .19), (c + 26, h * .19)]), strap)]
    p += [fill(_rr(c - 34, h * .175, 68, 56, 12), clip), fill(_rr(0, h * .235, w, h * .765, 44), card), fill(_rr(c - 70, h * .255, 140, 26, 13), strap2)]
    return _vec(w, h, p)


def fair_map(grass, river, foam, path, tree, tree2, trunk, tent1, tent2, roof, wall, w=1000, h=1000) -> dict:
    """Plano ilustrado de un recinto: río, caminos, árboles, carpas y una ermita."""
    p = [fill(_rr(0, 0, w, h, 50), grass)]
    r = [(0, .20), (.16, .27), (.30, .20), (.46, .28), (.62, .20), (.80, .27), (1, .18)]
    p.append(fill(smooth([(w * x, h * y) for x, y in r] + [(w * x, h * (y + .085)) for x, y in r[::-1]], k=8), river))
    p += [line(smooth([(w * (x + q * .02), h * (y + .004 * (-1) ** q)) for q in range(5)], False), foam, 5) for x, y in ((.08, .285), (.40, .285), (.68, .265))]
    for pts in ([(.50, .99), (.50, .78), (.38, .62), (.40, .44), (.46, .31), (.46, .02)], [(.40, .62), (.62, .60), (.80, .48), (.97, .46)], [(.44, .72), (.26, .76), (.02, .72)]):
        p.append(line(smooth([(w * x, h * y) for x, y in pts], False), path, 40))
    p.append(fill(poly([(w * .425, h * .20), (w * .495, h * .20), (w * .495, h * .375), (w * .425, h * .375)]), trunk))
    p += [line(poly([(w * .425, h * y), (w * .495, h * y)], False), path, 4) for y in np.arange(.215, .37, .022)]
    for i, (x, y, q) in enumerate(((.07, .10, 1), (.17, .12, .8), (.90, .09, 1.1), (.80, .13, .8), (.06, .45, 1), (.14, .50, .8), (.93, .60, 1), (.92, .74, .85), (.84, .68, .8), (.08, .88, 1.1), (.18, .92, .85), (.70, .93, 1), (.60, .10, .8), (.30, .40, .75))):
        X, Y, R = w * x, h * y, w * .042 * q
        p += [fill(poly([(X - R * .16, Y), (X + R * .16, Y), (X + R * .16, Y + R * 1.5), (X - R * .16, Y + R * 1.5)]), trunk), fill(circle(X, Y, R, R * 1.12), (tree, tree2)[i % 2])]
    for x, y, q in ((.22, .60, 1.0), (.64, .74, 1.15), (.78, .36, .9)):
        X, Y, R = w * x, h * y, w * .085 * q
        for k in range(6):
            a, b = X - R + k * R / 3, X - R + (k + 1) * R / 3
            p.append(fill(poly([(X, Y - R), (b, Y - R * .12), (b, Y + R * .5), (a, Y + R * .5), (a, Y - R * .12)]), (tent1, tent2)[k % 2]))
        p.append(fill(poly([(X, Y - R), (X, Y - R * 1.3), (X + R * .35, Y - R * 1.18), (X, Y - R * 1.08)]), tent1))
    X, Y = w * .24, h * .16 - 60
    p += [fill(poly([(X, Y), (X + 110, Y), (X + 110, Y + 76), (X, Y + 76)]), wall), fill(poly([(X - 10, Y + 4), (X + 55, Y - 42), (X + 120, Y + 4)]), roof),
          fill(poly([(X + 40, Y - 70), (X + 70, Y - 70), (X + 70, Y - 26), (X + 40, Y - 26)]), wall), fill(poly([(X + 34, Y - 68), (X + 55, Y - 98), (X + 76, Y - 68)]), roof), fill(_rr(X + 42, Y + 36, 28, 40, 13), roof)]
    return _vec(w, h, p)


def pottery(clay, clay2, dark, glaze, line_, w=900, h=800) -> dict:
    """Tres piezas de barro en el torno."""
    p = [fill(circle(w / 2, h * .92, w * .48, h * .065), dark), fill(circle(w / 2, h * .905, w * .48, h * .06), clay2)]

    def pot(cx, base, prof, body, band):
        L, R = [(cx - r, base - y) for r, y in prof], [(cx + r, base - y) for r, y in prof]
        out = [fill(smooth(L + R[::-1], k=7), body)]
        r, y = prof[-1]
        out.append(fill(circle(cx, base - y, r * .94, r * .20), dark))
        for q in band:
            i = min(range(len(prof)), key=lambda j: abs(prof[j][1] - q))
            a = prof[i][0] * .97
            out.append(line(smooth([(cx + a * math.sin(t), base - q + a * .13 * math.cos(t)) for t in np.linspace(-1.45, 1.45, 9)], False), line_, 9))
        return out
    p += pot(w * .22, h * .90, [(60, 0), (105, 60), (122, 130), (100, 200), (62, 245), (72, 285)], glaze, (130,))
    p += pot(w * .80, h * .90, [(70, 0), (120, 50), (138, 110), (146, 170)], clay2, (60, 100))
    p += pot(w * .50, h * .90, [(82, 0), (142, 110), (172, 250), (150, 390), (82, 490), (62, 560), (96, 630)], clay, (180, 250, 320))
    return _vec(w, h, p)


def fireworks(colors, w=1080, h=900, seed=8) -> dict:
    """Fuegos artificiales de trazos finos."""
    g, p = np.random.default_rng(seed), []
    for i, (x, y, r) in enumerate(((.24, .30, .25), (.74, .24, .22), (.52, .55, .20), (.10, .74, .13), (.90, .66, .15))):
        n, c = 26, colors[i % len(colors)]
        for k in range(n):
            a, q = 2 * math.pi * k / n, g.uniform(.80, 1.0) * r * w
            f = lambda u: (min(max(w * x + u * q * math.cos(a), 4), w - 4), min(max(h * y + u * q * math.sin(a), 4), h - 4))
            p.append(line(poly([f(.34), f(.82)], False), c, 6 if k % 2 else 4))
            p.append(fill(circle(*f(.95), 8 if k % 2 else 5), c))
        p += [fill(circle(w * x + r * w * .20 * math.cos(t), h * y + r * w * .20 * math.sin(t), 6), colors[(i + 1) % len(colors)]) for t in np.linspace(0, 6.28, 9)[:-1]]
    return _vec(w, h, p)


def memphis(c1, c2, c3, c4, w=1080, h=1350, seed=11, step=150) -> dict:
    """Estampado de formas sueltas que se repiten: círculos, zigzags, triángulos y medias lunas."""
    g, p = np.random.default_rng(seed), []
    cs = (c1, c2, c3, c4)
    k = 0
    for j in range(int(h / step) + 1):
        for i in range(int(w / step) + 1):
            x, y = (i + .5 + (.5 if j % 2 else 0) - .25) * step, (j + .5) * step
            if x > w - 40 or y > h - 40 or x < 40:
                continue
            c, a, r = cs[k % 4], g.uniform(0, 6.28), step * .22
            R = lambda pts: [(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a)) for u, v in pts]
            q = (k * 7 + j) % 5
            if q == 0:
                p.append(line(circle(x, y, r * .8), c, 13))
            elif q == 1:
                p.append(line(poly(R([(-r * 1.4, 0), (-r * .7, -r * .6), (0, r * .1), (r * .7, -r * .6), (r * 1.4, 0)]), False), c, 13))
            elif q == 2:
                p.append(fill(poly(R([(0, -r), (r * .9, r * .7), (-r * .9, r * .7)])), c))
            elif q == 3:
                t = np.linspace(0, math.pi, 16)
                p.append(fill(poly(R([(r * math.cos(b), r * math.sin(b)) for b in t])), c))
            else:
                p += [fill(circle(*R([(u * r * .7, v * r * .7)])[0], 8), c) for u in (-1, 0, 1) for v in (-1, 0, 1)]
            k += 1
    return _vec(w, h, p)


def swing_tag(paper, edge, hole, cord, w=800, h=1100) -> dict:
    """Etiqueta de ropa con su cordón."""
    p = [line(smooth([(w * .50, h * .13), (w * .30, h * .05), (w * .56, h * .01), (w * .74, h * .06), (w * .50, h * .13)], False), cord, 9)]
    sh = lambda d: poly([(w * .24 + d, h * .055 + d), (w * .76 - d, h * .055 + d), (w - d, h * .22 + d * .5), (w - d, h - d), (d, h - d), (d, h * .22 + d * .5)])
    p += [fill(sh(0), paper), line(sh(26), edge, 6), fill(circle(w / 2, h * .13, 32), edge), fill(circle(w / 2, h * .13, 20), hole)]
    p.append(line(smooth([(w * .50, h * .13), (w * .66, h * .07), (w * .74, h * .0), (w * .92, h * .02)], False), cord, 9))
    return _vec(w, h, p)


def mug(body, shade, inner, steam, w=900, h=900) -> dict:
    """Taza de frente con el asa a la derecha; la cara queda libre para la foto."""
    p = [line(smooth([(w * .72, h * .40), (w * .93, h * .40), (w * .95, h * .62), (w * .88, h * .76), (w * .70, h * .76)], False), shade, 50)]
    p.append(fill(poly([(w * .06, h * .28)] + [(w * .06, h * .84)] + [(w * .06 + w * .08 * (1 - math.cos(t)), h * .84 + h * .10 * math.sin(t)) for t in np.linspace(0, math.pi / 2, 9)] +
                       [(w * .70 + w * .08 * math.sin(t), h * .84 + h * .10 * math.cos(t)) for t in np.linspace(0, math.pi / 2, 9)] + [(w * .78, h * .28)]), body))
    p += [fill(circle(w * .42, h * .28, w * .36, h * .045), shade), fill(circle(w * .42, h * .285, w * .33, h * .034), inner)]
    for x in (.30, .42, .54):
        p.append(line(smooth([(w * x + 16 * math.sin(q * 1.4), h * (.20 - .036 * q)) for q in range(6)], False), steam, 13))
    return _vec(w, h, p)


def split(c1, c2, seam, w=1080, h=1350, a=.62, b=.38) -> dict:
    """La página partida en diagonal, con una franja en medio."""
    return _vec(w, h, [fill(poly([(0, 0), (w, 0), (w, h * b), (0, h * a)]), c1), fill(poly([(0, h * a), (w, h * b), (w, h), (0, h)]), c2),
                       fill(poly([(0, h * a - 15), (w, h * b - 15), (w, h * b + 15), (0, h * a + 15)]), seam)])


def scarf(c1, c2, fringe, w=900, h=1260, n=11) -> dict:
    """Bufanda extendida: una banda por jugador, con su punto y sus flecos."""
    p, s = [], h * .92 / n
    y0 = h * .04
    for x in np.linspace(12, w - 12, 34):
        p += [line(poly([(x, y0 + 4), (x + 7 * math.sin(x), 3)], False), fringe, 9), line(poly([(x, h - y0 - 4), (x + 7 * math.cos(x), h - 3)], False), fringe, 9)]
    for i in range(n):
        p.append(fill(poly([(0, y0 + i * s), (w, y0 + i * s), (w, y0 + (i + 1) * s), (0, y0 + (i + 1) * s)]), (c1, c2)[i % 2]))
        z = np.linspace(0, w, 55)
        p.append(line(poly([(x, y0 + i * s + (3 if k % 2 else -9)) for k, x in enumerate(z)], False), (c2, c1)[i % 2], 7) if i else line(poly([(0, y0), (w, y0)], False), c1, 4))
    return _vec(w, h, p)


def cake(tier1, tier2, tier3, cream, plate, cherry, flame, candle="", w=900, h=1000) -> dict:
    """Tarta de tres pisos con glaseado que gotea; sin `candle`, el número del diseño hace de vela."""
    p = [fill(circle(w / 2, h * .935, w * .49, h * .035), plate), fill(_rr(w * .40, h * .945, w * .20, h * .05, 12), plate)]
    for x, y, v, u, c in ((.07, .66, .27, .86, tier1), (.18, .42, .25, .64, tier2), (.30, .22, .21, .40, tier3)):
        p.append(fill(_rr(w * x, h * y, w * u, h * v, 26), c))
        n = int(u * 13)
        a, b, q = w * x - 8, w * (x + u) + 8, h * y
        pts, s = [(a, q + 34), (a + 6, q - 8), (b - 6, q - 8), (b, q + 34)], (b - a) / n
        for k in range(n):
            r = b - k * s
            deep = (62, 30, 48, 24, 70)[k % 5]
            pts += [(r - s * .12, q + deep), (r - s * .5, q + deep + 14), (r - s * .88, q + deep), (r - s, q + 26)]
        p.append(fill(smooth(pts), cream))
        p += [fill(circle(w * x + w * u * t, h * (y + v * .72), 13), cream) for t in np.linspace(.08, .92, max(int(u * 11), 3))]
    p += [fill(circle(w * t, h * .205, 24), cherry) for t in (.36, .64)]
    p += ([fill(_rr(w * .485, h * .085, w * .03, h * .125, 6), candle)] if candle else []) + [fill(smooth([(w * .5, h * .004), (w * .522, h * .055), (w * .5, h * .08), (w * .478, h * .055)]), flame)]
    return _vec(w, h, p)


def wreath(leaf, leaf2, berry, stem, w=1000, n=44, seed=9) -> dict:
    """Corona de hojas de eucalipto con bayas; el centro queda libre."""
    g, c, r, p = np.random.default_rng(seed), w / 2, w * .40, []
    p.append(line(circle(c, c, r), stem, 6))
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = c + r * math.cos(a), c + r * math.sin(a)
        for side in (1, -1):
            b = a + math.pi / 2 + side * g.uniform(.65, 1.05)
            q = g.uniform(.066, .095) * w
            p.append(fill(_leaf(x, y, b, q, q * .30), leaf if (i + (side > 0)) % 3 else leaf2))
        if i % 4 == 1:
            for t, d in ((.05, .055), (-.05, .072), (.0, .038)):
                p.append(fill(circle(c + (r + d * w * (1 if i % 8 == 1 else -1)) * math.cos(a + t), c + (r + d * w * (1 if i % 8 == 1 else -1)) * math.sin(a + t), w * .0105), berry))
    return _vec(w, w, p)


def whistle(body, shade, dark, cord, light, w=1000, h=900) -> dict:
    """Silbato de árbitro con su cordón y el pitido."""
    c, y, r = w * .60, h * .62, w * .235
    p = [line(smooth([(c + r * .75, y - r * .75), (w * .92, h * .22), (w * .70, h * .06), (w * .38, h * .12), (w * .12, h * .04)], False), cord, 22)]
    p.append(fill(poly([(w * .10, y - r), (c, y - r), (c, y - r * .20), (w * .10, y - r * .20)]), body))
    p.append(fill(poly([(w * .10, y - r * .34), (c - r * .8, y - r * .34), (c - r * .8, y - r * .20), (w * .10, y - r * .20)]), shade))
    p += [fill(circle(c, y, r), body), fill(circle(c, y, r * .66), shade), fill(circle(c, y, r * .54), body), fill(circle(c - r * .10, y + r * .10, r * .26), dark)]
    p += [fill(poly([(w * .30, y - r), (w * .42, y - r), (w * .42, y - r * .56), (w * .34, y - r * .56)]), dark), fill(_rr(w * .10, y - r, w * .045, r * .80, 6), dark)]
    p += [line(circle(c + r * .80, y - r * .80, 26), dark, 14)]
    p += [line(poly([(w * .34 + u, y - r - 34), (w * .34 + u * 2.6, y - r - 150)], False), light, 20) for u in (-46, 6, 58)]
    return _vec(w, h, p)


def contours(color, w=1080, h=1350, n=17, seed=2, sw=4) -> dict:
    """Curvas de nivel de dos montes, como en un mapa de montaña."""
    g, p = np.random.default_rng(seed), []
    ph1, ph2 = g.uniform(0, 6.28, 6), g.uniform(0, 6.28, 6)
    t = np.linspace(0, 2 * math.pi, 80, endpoint=False)
    for cx, cy, R, q in ((.64, .40, 1.15, ph1), (.02, .72, .20, ph2)):
        for i in range(1, n if R > .5 else n // 2):
            k = i / (n if R > .5 else n // 2)
            pts = []
            for a in t:
                s = 1 + (.10 + .16 * k) * math.sin(2 * a + q[0]) + .09 * k * math.sin(3 * a + q[1]) + .05 * k * math.sin(5 * a + q[2])
                pts.append((w * cx + k * R * w * s * math.cos(a), h * cy + k * R * w * s * math.sin(a) * .92))
            clear = []
            for x, y in pts + pts[:1]:                                     # solo lo que cae dentro de la página
                if 4 < x < w - 4 and 4 < y < h - 4:
                    clear.append((x, y))
                elif len(clear) > 3:
                    p.append(line(smooth(clear, False), color, sw * (2 if i % 4 == 0 else 1)))
                    clear = []
                else:
                    clear = []
            if len(clear) > 3:
                p.append(line(smooth(clear, len(clear) == len(pts) + 1), color, sw * (2 if i % 4 == 0 else 1)))
    return _vec(w, h, p)


def trail(color, flag, dot, w=1080, h=1350) -> dict:
    """Senda a trazos que sube a la cima, con banderín."""
    s = smooth([(w * .10, h * .90), (w * .34, h * .82), (w * .28, h * .66), (w * .50, h * .60), (w * .46, h * .48), (w * .64, h * .40)], False)
    x, y = w * .64, h * .40
    q = line(s, color, 15)
    q["dash"] = [2.2, 1.6]
    return _vec(w, h, [q, fill(circle(w * .10, h * .90, 22), dot), line(poly([(x, y), (x, y - 130)], False), color, 11), fill(poly([(x, y - 132), (x + 96, y - 98), (x, y - 62)]), flag), fill(circle(x, y, 18), dot)])


def bottle(glass, shine, foil, label, edge, w=620, h=1500) -> dict:
    """Botella de vino de frente con la etiqueta grande y vacía."""
    c = w / 2
    side = [(c - w * .13, h * .015), (c - w * .13, h * .215), (c - w * .20, h * .27), (c - w * .46, h * .335), (c - w * .49, h * .39)]
    p = [fill(poly(smooth_pts(side) + [(c - w * .49, h * .985), (c + w * .49, h * .985)] + [(2 * c - x, y) for x, y in smooth_pts(side)[::-1]]), glass)]
    p += [fill(_rr(c - w * .135, 0, w * .27, h * .15, 10), foil), fill(_rr(c - w * .15, h * .022, w * .30, h * .018, 6), edge)]
    p.append(fill(_rr(c - w * .435, h * .40, w * .035, h * .56, 9), shine))
    p += [fill(_rr(c - w * .49, h * .43, w * .98, h * .49, 0.1), label), fill(_rr(c - w * .49, h * .438, w * .98, h * .004, 0.1), edge), fill(_rr(c - w * .49, h * .908, w * .98, h * .004, 0.1), edge)]
    return _vec(w, h, p)


def smooth_pts(pts, n=8) -> list:
    """Puntos intermedios de una curva suave que pasa por `pts` (Catmull-Rom)."""
    q, out = [pts[0]] + list(pts) + [pts[-1]], []
    for a, b, c, d in zip(q, q[1:], q[2:], q[3:]):
        for k in range(n):
            t = k / n
            out.append(tuple(.5 * (2 * b[i] + (c[i] - a[i]) * t + (2 * a[i] - 5 * b[i] + 4 * c[i] - d[i]) * t * t + (3 * b[i] - a[i] - 3 * c[i] + d[i]) * t ** 3) for i in (0, 1)))
    return out + [pts[-1]]


def rose_window(colors, lead, center, w=1000, n=12) -> dict:
    """Rosetón de vidriera: tres anillos de cristales de color emplomados."""
    c, p = w / 2, [fill(circle(w / 2, w / 2, w / 2), lead)]

    def sector(a0, a1, r0, r1):
        t = np.linspace(a0, a1, 9)
        return poly([(c + r1 * math.cos(a), c + r1 * math.sin(a)) for a in t] + [(c + r0 * math.cos(a), c + r0 * math.sin(a)) for a in t[::-1]])
    s = 2 * math.pi / n
    for i in range(n):
        a = i * s
        p.append(fill(sector(a + .030, a + s - .030, w * .385, w * .478), colors[i % len(colors)]))
        x, y, r = c + w * .285 * math.cos(a + s / 2), c + w * .285 * math.sin(a + s / 2), w * .066
        p.append(fill(circle(x, y, r), colors[(i + 1) % len(colors)]))
        p.append(fill(circle(x, y, r * .40), center))
        x, y = c + w * .355 * math.cos(a), c + w * .355 * math.sin(a)
        p.append(fill(circle(x, y, w * .017), center))
        p.append(fill(_leaf(c + w * .075 * math.cos(a), c + w * .075 * math.sin(a), a, w * .125, w * .021), colors[(i + 2) % len(colors)]))
    p.append(fill(circle(c, c, w * .062), center))
    return _vec(w, w, p)


def shell(body, groove, drop, w=900, h=900) -> dict:
    """Concha con tres gotas."""
    c, y0 = w / 2, h * .80
    t = np.linspace(math.pi * 1.07, math.pi * 1.93, 73)
    pts = [(c + w * .47 * (1 + .035 * abs(math.sin((a - t[0]) / (t[-1] - t[0]) * math.pi * 9)) ** .6) * math.cos(a), y0 - h * .08 + h * .70 * (1 + .035 * abs(math.sin((a - t[0]) / (t[-1] - t[0]) * math.pi * 9)) ** .6) * math.sin(a)) for a in t]
    p = [fill(poly([(c - w * .20, y0 - h * .02), (c + w * .20, y0 - h * .02), (c + w * .15, y0 + h * .07), (c - w * .15, y0 + h * .07)]), groove),
         fill(poly([(c - w * .07, y0 + h * .03)] + pts + [(c + w * .07, y0 + h * .03)]), body)]
    for k in range(1, 9):
        a = t[0] + (t[-1] - t[0]) * k / 9
        p.append(line(poly([(c + w * .05 * math.cos(a), y0), (c + w * .455 * math.cos(a), y0 - h * .08 + h * .66 * math.sin(a))], False), groove, 7))
    for x, y, r in ((.5, .935, .030), (.40, .905, .021), (.60, .905, .021)):
        X, Y, R = w * x, h * y, w * r
        p.append(fill(smooth([(X, Y - R * 1.9), (X + R * .85, Y - R * .1), (X + R * .62, Y + R * .85), (X, Y + R * 1.15), (X - R * .62, Y + R * .85), (X - R * .85, Y - R * .1)]), drop))
    return _vec(w, h, p)


def meadow(stem, stem2, c1, c2, c3, core, w=1080, h=700, seed=12) -> dict:
    """Pradera de flores silvestres, más alta por los lados."""
    g, p = np.random.default_rng(seed), []
    for x in np.linspace(-10, w + 10, 80):
        q = h * (.26 + .28 * abs(x / w - .5) * g.uniform(.7, 1.5))
        p.append(fill(poly([(x - 9, h), (x + 9, h), (x + g.uniform(-34, 34), h - q)]), (stem, stem2)[int(x) % 2]))
    for i in range(20):
        x = w * (i + .5) / 20 + g.uniform(-14, 14)
        y = h * (.60 - .85 * abs(x / w - .5) * g.uniform(.75, 1.15)) + g.uniform(-20, 40)
        y = max(y, 70)
        p.append(line(smooth([(x + g.uniform(-26, 26), h), (x + g.uniform(-14, 14), (h + y) / 2), (x, y)], False), stem, 8))
        yl = (h + y) / 2
        p.append(fill(_leaf(x, yl, g.uniform(-1.2, -.4) if i % 2 else g.uniform(-2.7, -1.9), 74, 15), stem2))
        c, k, r = (c1, c2, c3)[i % 3], i % 4, g.uniform(30, 48)
        if k in (0, 2):
            for a in np.linspace(0, 2 * math.pi, 9 if k else 7)[:-1]:
                p.append(fill(_leaf(x, y, a, r * 1.25, r * (.32 if k else .46)), c))
            p.append(fill(circle(x, y, r * .36), core))
        elif k == 1:
            p.append(fill(poly([(x - r * .8, y - r * .7), (x - r * .4, y - r * .15), (x, y - r * .9), (x + r * .4, y - r * .15), (x + r * .8, y - r * .7), (x + r * .55, y + r * .5), (x, y + r * .8), (x - r * .55, y + r * .5)]), c))
        else:
            p += [fill(circle(x + r * .33 * math.cos(b) * (1 + j % 2), y - r + j * 13, 9.5), c) for j, b in enumerate(np.linspace(0, 13, 9))]
    return _vec(w, h, p)


def bricks(joint, w=1080, h=1350, step=74, sw=5) -> dict:
    """Las juntas de una pared de ladrillo."""
    p = []
    for j in range(int(h / step) + 1):
        y = j * step
        p.append(line(poly([(0, y), (w, y)], False), joint, sw))
        for x in np.arange((step * 1.2 if j % 2 else 0), w, step * 2.4):
            p.append(line(poly([(x, y), (x, min(y + step, h))], False), joint, sw))
    return _vec(w, h, p)


def bracket(color, w=960, h=760, n=8, sw=6) -> dict:
    """Cuadro de eliminatorias de ocho equipos que acaba en la final."""
    p, x, k = [], 0, n
    ys = [h * (i + .5) / n for i in range(n)]
    s = w / 4
    while k >= 1:
        p += [line(poly([(x, y), (x + s, y)], False), color, sw) for y in ys]
        if k > 1:
            p += [line(poly([(x + s, ys[i]), (x + s, ys[i + 1])], False), color, sw) for i in range(0, k, 2)]
        ys = [(ys[i] + ys[i + 1]) / 2 for i in range(0, k - 1, 2)]
        x, k = x + s, k // 2
    return _vec(w, h, p)


def trophy(gold, light, dark, base, plate, w=800, h=1100) -> dict:
    """Copa con asas sobre su peana; la placa queda libre para el nombre."""
    c = w / 2
    p = [line(smooth([(c + q * w * .30, h * .10), (c + q * w * .47, h * .09), (c + q * w * .46, h * .27), (c + q * w * .20, h * .39)], False), dark, 34) for q in (1, -1)]
    left = [(c - w * .33, h * .03), (c - w * .315, h * .18), (c - w * .24, h * .34), (c - w * .10, h * .455), (c - w * .045, h * .50)]
    q = smooth_pts(left)
    p.append(fill(poly(q + [(2 * c - x, y) for x, y in q[::-1]]), gold))
    q2 = smooth_pts([(c - w * .25, h * .05), (c - w * .235, h * .18), (c - w * .175, h * .32), (c - w * .10, h * .41)])
    p.append(fill(poly(q2 + [(x + w * .065, y - 6) for x, y in q2[::-1]]), light))
    p += [fill(circle(c, h * .03, w * .345, h * .020), dark), fill(circle(c, h * .032, w * .30, h * .012), light)]
    p += [fill(poly([(c - w * .045, h * .49), (c + w * .045, h * .49), (c + w * .07, h * .56), (c + w * .19, h * .61), (c - w * .19, h * .61), (c - w * .07, h * .56)]), gold), fill(circle(c, h * .515, w * .072, h * .015), dark)]
    p += [fill(_rr(c - w * .27, h * .605, w * .54, h * .045, 8), dark), fill(poly([(c - w * .34, h * .65), (c + w * .34, h * .65), (c + w * .42, h * .97), (c - w * .42, h * .97)]), base), fill(_rr(c - w * .46, h * .955, w * .92, h * .045, 8), dark)]
    p.append(fill(_rr(c - w * .325, h * .70, w * .65, h * .21, 12), plate))
    return _vec(w, h, p)


def beach(sand, sea, foam, c1, c2, pole, wood, cloth_, sun, w=1080, h=800) -> dict:
    """Tumbona y sombrilla en la orilla."""
    p = [fill(circle(w * .22, h * .20, w * .075), sun), fill(poly([(0, h * .40), (w, h * .40), (w, h * .66), (0, h * .66)]), sea)]
    p += [line(poly([(w * x, h * y), (w * (x + .12), h * y)], False), foam, 7) for x, y in ((.05, .46), (.26, .50), (.80, .45), (.55, .47))]
    p.append(fill(poly(smooth_pts([(0, h * .63), (w * .25, h * .60), (w * .5, h * .64), (w * .75, h * .60), (w, h * .63)]) + [(w, h * .70), (0, h * .70)]), foam))
    p.append(fill(poly([(0, h * .655)] + smooth_pts([(0, h * .655), (w * .25, h * .625), (w * .5, h * .665), (w * .75, h * .625), (w, h * .655)]) + [(w, h), (0, h)]), sand))
    x, y = w * .66, h * .10
    p.append(line(poly([(x, y), (x + 40, h * .90)], False), pole, 15))
    t = np.linspace(math.pi, 2 * math.pi, 25)
    R, H = w * .27, h * .26
    for k in range(6):
        a, b = x - R + 2 * R * k / 6, x - R + 2 * R * (k + 1) / 6
        ta = [q for q in t if a - 1 <= x + R * math.cos(q) <= b + 1]
        top = [(a, y + H - H * math.sqrt(max(1 - ((a - x) / R) ** 2, 0)))] + [(x + R * math.cos(q), y + H + H * math.sin(q)) for q in ta] + [(b, y + H - H * math.sqrt(max(1 - ((b - x) / R) ** 2, 0)))]
        p.append(fill(poly(top + [((a + b) / 2 + (b - a) * .35, y + H + 16), ((a + b) / 2 - (b - a) * .35, y + H + 16)]), (c1, c2)[k % 2]))
    p += [line(poly([(w * .20, h * .60), (w * .30, h * .92)], False), wood, 16), line(poly([(w * .50, h * .92), (w * .26, h * .80)], False), wood, 16), line(poly([(w * .56, h * .78), (w * .44, h * .94)], False), wood, 16)]
    p.append(fill(smooth([(w * .185, h * .585), (w * .225, h * .565), (w * .32, h * .80), (w * .57, h * .755), (w * .575, h * .79), (w * .32, h * .875)], k=9), cloth_))
    return _vec(w, h, p)


def cocktail(glass, liquid, liquid2, fruit, rind, straw, leaf, w=800, h=1200) -> dict:
    """Copa ancha con naranja y pajita."""
    c = w / 2
    p = [line(poly([(w * .70, h * .01), (w * .50, h * .42)], False), straw, 24)]
    p += [fill(circle(w * .24, h * .15, w * .19), rind), fill(circle(w * .24, h * .15, w * .165), glass), ]
    for k in range(8):
        a = k * math.pi / 4 + .12
        p.append(fill(poly([(w * .24 + 14 * math.cos(a + .32), h * .15 + 14 * math.sin(a + .32)), (w * .24 + w * .145 * math.cos(a), h * .15 + w * .145 * math.sin(a)), (w * .24 + w * .152 * math.cos(a + .32), h * .15 + w * .152 * math.sin(a + .32)), (w * .24 + w * .145 * math.cos(a + .64), h * .15 + w * .145 * math.sin(a + .64))]), fruit))
    bowl = smooth_pts([(c - w * .40, h * .13), (c - w * .42, h * .28), (c - w * .33, h * .46), (c - w * .12, h * .565), (c - w * .03, h * .60)])
    p.append(fill(poly(bowl + [(2 * c - x, y) for x, y in bowl[::-1]]), glass + "88" if len(glass) == 7 else glass))
    liq = smooth_pts([(c - w * .385, h * .245), (c - w * .36, h * .36), (c - w * .27, h * .47), (c - w * .09, h * .545)])
    p.append(fill(poly(liq + [(2 * c - x, y) for x, y in liq[::-1]]), liquid))
    low = [q for q in liq if q[1] > h * .38]
    p.append(fill(poly(low + [(2 * c - x, y) for x, y in low[::-1]]), liquid2))
    p += [fill(_rr(c + u * w, h * v, w * .13, w * .13, 16), glass + "66" if len(glass) == 7 else glass) for u, v in ((-.24, .27), (.02, .255), (.13, .34), (-.12, .37))]
    p += [fill(_leaf(w * .66, h * .17, a, w * .17, w * .045), leaf) for a in (-1.2, -.5, -2.0)]
    p += [fill(_rr(c - w * .022, h * .59, w * .044, h * .35, 8), glass), fill(circle(c, h * .955, w * .25, h * .024), glass)]
    return _vec(w, h, p)


def rosette(gold, light, tape, w=400, h=560) -> dict:
    """Escarapela de diploma con dos cintas."""
    c, r, t = w / 2, w * .44, np.linspace(0, 2 * math.pi, 144, endpoint=False)
    p = [fill(poly([(c + q * w * .04, r), (c + q * w * .30, r), (c + q * w * .40, h), (c + q * w * .24, h * .90), (c + q * w * .13, h)]), tape) for q in (-1, 1)]
    p += [fill(poly([(c + r * (1 + .05 * math.cos(24 * a)) * math.cos(a), r * 1.06 + r * (1 + .05 * math.cos(24 * a)) * math.sin(a)) for a in t]), gold),
          fill(circle(c, r * 1.06, r * .74), light), line(circle(c, r * 1.06, r * .64), gold, 5)]
    q = star(gold, r * .76)["paths"][0]
    return _vec(w, h, p + [{**q, "d": poly([(c + r * .42 * (1 if k % 2 == 0 else .42) * math.cos(-math.pi / 2 + k * math.pi / 5), r * 1.06 + r * .42 * (1 if k % 2 == 0 else .42) * math.sin(-math.pi / 2 + k * math.pi / 5)) for k in range(10)])}])


def sprout(stem, leaf, leaf2, soil, w=600, h=640) -> dict:
    """Brote con cuatro hojas que sale de la tierra."""
    c = w / 2
    p = [fill(smooth([(w * .10, h), (w * .24, h * .87), (c, h * .82), (w * .76, h * .87), (w * .90, h)]) , soil), line(smooth([(c, h * .90), (c - 14, h * .60), (c + 6, h * .22)], False), stem, 20)]
    p += [fill(_leaf(x, y, a, n, n * .27), k) for x, y, a, n, k in ((c - 8, h * .62, -2.75, w * .40, leaf), (c - 8, h * .56, -.45, w * .42, leaf2), (c, h * .38, -2.45, w * .32, leaf2), (c + 2, h * .32, -.75, w * .33, leaf))]
    return _vec(w, h, p + [fill(_leaf(c + 6, h * .24, -1.6, w * .20, w * .055), leaf)])


def gem(color, w=300, h=260, sw=9) -> dict:
    """Brillante de línea."""
    q = lambda *pts: line(poly([(w * x, h * y) for x, y in pts], len(pts) > 3), color, sw)
    return _vec(w, h, [q((.22, .04), (.78, .04), (.97, .34), (.5, .96), (.03, .34)), q((.03, .34), (.97, .34)), q((.36, .34), (.5, .96), (.64, .34)), q((.22, .04), (.36, .34), (.5, .04)), q((.5, .04), (.64, .34), (.78, .04))])


def aperture(blade, edge, hole, w=600, n=7, open_=.42, sw=7) -> dict:
    """El diafragma de un objetivo: hojas que dejan un hueco."""
    c, r = w / 2, w / 2 - sw
    out = [fill(circle(c, c, r), blade)]
    pts = [(c + r * open_ * math.cos(2 * math.pi * i / n), c + r * open_ * math.sin(2 * math.pi * i / n)) for i in range(n)]
    out.append(fill(poly(pts), hole))
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        a, b, q = dx * dx + dy * dy, 2 * ((x0 - c) * dx + (y0 - c) * dy), (x0 - c) ** 2 + (y0 - c) ** 2 - r * r
        t = (-b + math.sqrt(b * b - 4 * a * q)) / (2 * a)
        out.append(line(poly([(x0, y0), (x0 + dx * t, y0 + dy * t)], False), edge, sw))
    out.append(line(circle(c, c, r), edge, sw))
    return _vec(w, w, out)


def film(base, hole, w=1080, h=300, n=14) -> dict:
    """Una tira de película con sus perforaciones."""
    out, s = [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), base)], w / n
    for i in range(n):
        for y in (h * .045, h * .955 - s * .40):
            out.append(fill(_rr(i * s + s * .24, y, s * .52, s * .40, s * .09), hole))
    return _vec(w, h, out)


def scribble(color, w=300, h=300, sw=9, turns=2.2, seed=1) -> dict:
    """Un redondel de lápiz graso, hecho a pulso."""
    r = np.random.default_rng(seed)
    n = int(turns * 12)
    p, q = r.uniform(0, 6.28), r.uniform(-.05, .05, n)
    pts = [(w / 2 + (w / 2 - sw - 6) * (1 - .03 * i / 12 + q[i]) * math.cos(p + i * math.pi / 6), h / 2 + (h / 2 - sw - 6) * (.97 + q[i]) * math.sin(p + i * math.pi / 6)) for i in range(n)]
    return _vec(w, h, [line(smooth(pts, False), color, sw)])


def bow(tape, dark, w=1080, h=1350, cx=.5, cy=.42, t=120, wide=True) -> dict:
    """Papel de regalo: la cinta en cruz y su lazo."""
    x, y = w * cx, h * cy
    out = [fill(poly([(x - t / 2, 0), (x + t / 2, 0), (x + t / 2, h), (x - t / 2, h)]), tape)]
    if wide:
        out.append(fill(poly([(0, y - t / 2), (w, y - t / 2), (w, y + t / 2), (0, y + t / 2)]), tape))
    for s in (1, -1):
        out.append(fill(smooth([(x, y + 10), (x + s * 70, y + 120), (x + s * 190, y + 250), (x + s * 230, y + 330), (x + s * 150, y + 318), (x + s * 120, y + 372), (x + s * 50, y + 230), (x - s * 8, y + 60)]), dark))
        out.append(fill(smooth([(x, y), (x + s * 110, y - 130), (x + s * 270, y - 170), (x + s * 330, y - 60), (x + s * 270, y + 60), (x + s * 120, y + 60)]), tape))
        out.append(fill(smooth([(x + s * 40, y - 6), (x + s * 140, y - 74), (x + s * 250, y - 92), (x + s * 268, y - 40), (x + s * 200, y + 10), (x + s * 110, y + 18)]), dark))
    out.append(fill(_rr(x - 52, y - 56, 104, 114, 26), tape))
    out.append(line(poly([(x - 20, y - 40), (x - 26, y + 42)], False), dark, 6))
    out.append(line(poly([(x + 20, y - 40), (x + 26, y + 42)], False), dark, 6))
    return _vec(w, h, out)


def slider(knob, arrow, w=140) -> dict:
    """El tirador redondo de «antes y después»."""
    c, out = w / 2, [fill(circle(w / 2, w / 2, w / 2 - 2), knob)]
    for s in (1, -1):
        out.append(line(poly([(c + s * w * .17, c - w * .13), (c + s * w * .30, c), (c + s * w * .17, c + w * .13)], False), arrow, w * .055))
    return _vec(w, w, out)


def corners(color, w=900, h=1100, a=110, sw=10, cross=0) -> dict:
    """Las esquinas del visor de una cámara."""
    q = sw / 2
    out = [line(poly([(x + s * a, y), (x, y), (x, y + t * a)], False), color, sw) for x, y, s, t in ((q, q, 1, 1), (w - q, q, -1, 1), (q, h - q, 1, -1), (w - q, h - q, -1, -1))]
    if cross:
        out += [line(poly([(w / 2 - cross, h / 2), (w / 2 + cross, h / 2)], False), color, sw * .7), line(poly([(w / 2, h / 2 - cross), (w / 2, h / 2 + cross)], False), color, sw * .7)]
    return _vec(w, h, out)


def mirrorball(shades, glint, cord, w=900, h=1000, rows=17, seed=2) -> dict:
    """Bola de espejos: teselas en su sitio de la esfera, por tonos."""
    r, cx, cy, rnd = w * .46, w / 2, h - w * .48, np.random.default_rng(seed)
    parts = {c: [] for c in shades}
    for j in range(rows):
        a0, a1 = (-math.pi / 2 + math.pi * (j + q) / rows for q in (.06, .94))
        n = max(4, round(2 * rows * math.cos((a0 + a1) / 2)))
        for i in range(n):
            b0, b1 = (-math.pi / 2 + math.pi * (i + q) / n for q in (.05, .95))
            lit = math.cos((b0 + b1) / 2 + .6) * math.cos((a0 + a1) / 2 + .55)
            k = int(np.clip((1 - lit) * .8 * len(shades) + rnd.normal(0, .9), 0, len(shades) - 1))
            parts[shades[k]].append(poly([(cx + r * math.cos(a) * math.sin(b), cy + r * math.sin(a)) for a, b in ((a0, b0), (a0, b1), (a1, b1), (a1, b0))]))
    out = [line(poly([(cx, 0), (cx, cy - r)], False), cord, 7), fill(circle(cx, cy, r), shades[-1]), fill(_rr(cx - 34, cy - r - 26, 68, 34, 8), cord)]
    out += [fill("".join(d), c) for c, d in parts.items() if d]
    for x, y, q in ((-.42, -.50, 95), (.36, -.12, 60), (-.12, .42, 48)):
        out.append(fill(poly([(cx + r * x + q * (1 if i % 2 == 0 else .13) * math.cos(i * math.pi / 4), cy + r * y + q * (1 if i % 2 == 0 else .13) * math.sin(i * math.pi / 4)) for i in range(8)]), glint))
    return _vec(w, h, out)


def rope(post, shine, velvet, fold, w=1080, h=640) -> dict:
    """Catenaria de terciopelo entre dos postes dorados."""
    out, y = [], h * .20
    for a, b, d in ((-140, 210, 150), (210, 870, 260), (870, 1220, 150)):
        pts = [(a + (b - a) * t, y + 26 + d * 4 * t * (1 - t)) for t in np.linspace(0, 1, 13)]
        out.append(line(smooth(pts, False), velvet, 58))
        out.append(line(smooth([(x, q - 13) for x, q in pts[1:-1]], False), fold, 9))
    for x in (210, 870):
        out += [fill(circle(x, h - 24, 96, 22), shine), fill(circle(x, h - 36, 96, 22), post), fill(_rr(x - 17, y, 34, h - y - 40, 8), post), fill(_rr(x - 10, y + 10, 8, h - y - 60, 4), shine),
                fill(_rr(x - 36, y + 6, 72, 34, 12), post), fill(circle(x, y - 34, 44), post), fill(circle(x - 14, y - 48, 12), shine)]
    return _vec(w, h, out)


def speaker(box, edge, cone, rim, cap, w=500, h=760) -> dict:
    """Una caja de altavoz."""
    out = [fill(_rr(0, 0, w, h, 26), edge), fill(_rr(12, 12, w - 24, h - 24, 18), box)]
    for y, r in ((h * .235, w * .20), (h * .66, w * .40)):
        out += [fill(circle(w / 2, y, r), rim), fill(circle(w / 2, y, r * .88), edge), fill(circle(w / 2, y, r * .80), cone)]
        out += [line(circle(w / 2, y, r * q), edge, 3) for q in (.68, .56, .44)]
        out.append(fill(circle(w / 2, y, r * .30), cap))
    out += [fill(circle(x, y, 9), rim) for x in (38, w - 38) for y in (38, h - 38)]
    return _vec(w, h, out)


def martini(glass, drink, olive, pit, stick, drop, w=1000, h=900) -> dict:
    """Dos copas que brindan, con su salpicadura."""
    def turn(cx, cy, a, pts):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]
    out = []
    for q, cx in ((1, 270), (-1, 730)):
        m = lambda pts: turn(cx, 420, 12 * q, [(x * q, y) for x, y in pts])  # noqa: E731, B023
        out += [fill(poly(m([(-176, -150), (176, -150), (0, 60)])), drink), line(poly(m([(-212, -190), (212, -190), (0, 62), (-212, -190)]), False), glass, 14),
                line(poly(m([(0, 60), (0, 360)]), False), glass, 14), line(smooth(m([(-130, 364), (-60, 361), (0, 360), (60, 361), (130, 364)]), False), glass, 16),
                line(poly(m([(-90, -40), (150, -270)]), False), stick, 8)]
        x, y = m([(10, -136)])[0]
        out += [fill(circle(x, y, 38), olive), fill(circle(x + 12 * q, y - 10, 12), pit)]
    for x, y, r in ((500, 60, 22), (440, 20, 13), (560, 26, 15), (470, 118, 12), (540, 122, 17), (395, 78, 10), (612, 84, 10)):
        out.append(fill(smooth([(x, y - r * 1.7), (x + r * .8, y), (x, y + r), (x - r * .8, y)]), drop))
    return _vec(w, h, out)


def wristband(band, tab, hole, w=1080, h=190) -> dict:
    """Una pulsera de evento, abierta y plana."""
    out = [fill(_rr(0, 0, w, h, 34), band), fill(_rr(0, 0, 118, h, 34), tab)]
    out += [fill(circle(w - 44 - i * 46, y, 9), hole) for i in range(4) for y in (h * .34, h * .66)]
    out += [line(poly([(140 + i * 14, h * .12), (140 + i * 14, h * .88)], False), tab, 4) for i in range(3)]
    return _vec(w, h, out)


def neon_glass(c1, c2, c3, w=600, h=900) -> dict:
    """Un cóctel de tubo de neón: cada línea con su resplandor."""
    out = []
    for d, c in ((poly([(60, 150), (540, 150), (300, 440), (60, 150)], False), c1), (poly([(300, 440), (300, 800)], False), c1), (smooth([(150, 830), (230, 806), (300, 800), (370, 806), (450, 830)], False), c1),
                 (smooth([(136, 238), (200, 216), (264, 246), (330, 218), (396, 246), (462, 238)], False), c2), (poly([(250, 340), (430, 30), (505, 30)], False), c2),
                 (circle(500, 130, 74), c3), (poly([(500, 62), (500, 198)], False), c3), (poly([(438, 96), (562, 164)], False), c3), (poly([(438, 164), (562, 96)], False), c3)):
        out += [line(d, c[:7] + "22", 44), line(d, c[:7] + "44", 24), line(d, c, 9)]
    return _vec(w, h, out)


def moon(lit, dark, phase=.5, w=200) -> dict:
    """La luna según la hora: 0 nueva, 0,5 llena, 1 nueva otra vez."""
    c, r, a = w / 2, w / 2 - 2, np.linspace(-math.pi / 2, math.pi / 2, 45)
    k = math.cos(2 * math.pi * phase)
    s = 1 if phase <= .5 else -1
    pts = [(c + s * r * math.cos(t), c + r * math.sin(t)) for t in a] + [(c + s * k * r * math.cos(t), c + r * math.sin(t)) for t in a[::-1]]
    return _vec(w, w, [fill(circle(c, c, r), dark), fill(poly(pts), lit)])


def decks(body, plate, groove, mark, led, led2, w=1080, h=560) -> dict:
    """Una mesa de DJ vista desde arriba."""
    out = [fill(_rr(0, 0, w, h, 34), body)]
    for x, a in ((225, -.8), (w - 225, .5)):
        out += [fill(circle(x, 250, 186), groove), fill(circle(x, 250, 172), plate), fill(circle(x, 250, 72), mark)]
        out += [line(circle(x, 250, r), groove, 3) for r in (152, 132, 112, 92)]
        out.append(line(poly([(x + 84 * math.cos(a), 250 + 84 * math.sin(a)), (x + 160 * math.cos(a), 250 + 160 * math.sin(a))], False), mark, 12))
        out += [fill(_rr(x - 170 + i * 88, 474, 76, 50, 10), (led, led2, led, led2)[i]) for i in range(4)]
    for i, x in enumerate((w / 2 - 54, w / 2 + 54)):
        for j in range(3):
            y = 70 + j * 84
            out += [fill(circle(x, y, 28), plate), line(poly([(x, y), (x + 20 * math.cos(i + j * 1.3 - 2), y + 20 * math.sin(i + j * 1.3 - 2))], False), mark, 6)]
        out += [fill(_rr(x - 5, 312, 10, 128, 5), groove), fill(_rr(x - 24, 338 + i * 46, 48, 26, 6), mark)]
    out += [fill(_rr(w / 2 - 84, 488, 168, 10, 5), groove), fill(_rr(w / 2 - 34, 468, 30, 50, 6), mark)]
    return _vec(w, h, out)


def microphone(head, slot, trim, stem, w=560, h=1000) -> dict:
    """Un micrófono de los de antes."""
    c = w / 2
    out = [fill(_rr(c - 26, 600, 52, 400, 8), stem), fill(_rr(c - 70, 590, 140, 70, 22), trim), fill(_rr(60, 0, w - 120, 610, 210), trim), fill(_rr(84, 24, w - 168, 562, 188), head)]
    for i, x in enumerate((-126, -76, -26, 26, 76, 126)):
        q = abs(x) * .55
        out += [fill(_rr(c + x - 14, 66 + q, 28, 190 - q, 14), slot), fill(_rr(c + x - 14, 350, 28, 190 - q, 14), slot)]
    out += [fill(_rr(60, 276, w - 120, 54, 10), trim), fill(_rr(c - 24, 40, 48, 530, 16), trim)]
    return _vec(w, h, out)


def soundsun(colors, w=1000, n=72, seed=5) -> dict:
    """El sonido en redondo: barras que salen de un círculo."""
    r, c, parts = np.random.default_rng(seed), w / 2, {}
    v = np.convolve(np.tile(r.uniform(.1, 1, n), 3), [.25, .5, .25], "same")[n:2 * n]
    for i in range(n):
        a, r0, r1 = 2 * math.pi * i / n, w * .20, w * (.23 + .26 * v[i])
        parts.setdefault(colors[i * len(colors) // n], []).append(poly([(c + r0 * math.cos(a), c + r0 * math.sin(a)), (c + r1 * math.cos(a), c + r1 * math.sin(a))], False))
    return _vec(w, w, [line("".join(d), k, w * .0105) for k, d in parts.items()])


def foosball(rod, shirts, skin, short, boot, ball, w=1080, h=620) -> dict:
    """Una barra de futbolín con sus tres jugadores."""
    out = [fill(_rr(-20, 196, w + 40, 34, 10), rod)]
    for i, x in enumerate((180, 540, 900)):
        out += [fill(circle(x, 82, 62), skin), fill(poly([(x - 92, 150), (x + 92, 150), (x + 78, 350), (x - 78, 350)]), shirts[i % len(shirts)]), fill(_rr(x - 112, 180, 224, 66, 20), shirts[i % len(shirts)]),
                fill(poly([(x - 78, 350), (x + 78, 350), (x + 70, 440), (x - 70, 440)]), short), fill(poly([(x - 60, 440), (x + 60, 440), (x + 52, 540), (x - 52, 540)]), skin), fill(_rr(x - 72, 530, 144, 60, 14), boot)]
    out.append(fill(circle(716, 562, 44), ball))
    return _vec(w, h, out)


def shaker(steel, shade, light, w=460, h=900) -> dict:
    """Una coctelera."""
    c = w / 2
    out = [fill(poly([(40, 330), (w - 40, 330), (w - 96, 880), (96, 880)]), steel), fill(_rr(92, 862, w - 184, 36, 14), shade), fill(poly([(w - 120, 330), (w - 40, 330), (w - 96, 880), (w - 150, 880)]), shade),
           fill(poly([(92, 360), (128, 360), (158, 850), (134, 850)]), light), fill(_rr(28, 296, w - 56, 44, 14), shade),
           fill(smooth([(44, 296), (66, 210), (130, 150), (c, 140), (w - 130, 150), (w - 66, 210), (w - 44, 296), (c, 298)]), steel), fill(_rr(c - 84, 128, 168, 26, 10), shade), fill(_rr(c - 72, 10, 144, 126, 36), steel),
           fill(_rr(c - 50, 30, 20, 84, 10), light)]
    return _vec(w, h, out)


def tv(case, screen, lines_, stand, w=1000, h=640) -> dict:
    """La tele del bar, con el campo puesto."""
    x0, y0, x1, y1 = 34, 34, w - 34, h - 70
    a, b = (x0 + x1) / 2, (y0 + y1) / 2
    out = [fill(_rr(0, 0, w, h - 36, 26), case), fill(_rr(x0, y0, x1 - x0, y1 - y0, 8), screen), fill(_rr(w * .32, h - 36, w * .36, 36, 8), stand)]
    out += [line(d, lines_, 7) for d in (poly([(a, y0 + 26), (a, y1 - 26)], False), circle(a, b, 86), poly([(x0 + 26, y0 + 26), (x1 - 26, y0 + 26), (x1 - 26, y1 - 26), (x0 + 26, y1 - 26)]),
                                         poly([(x0 + 26, b - 120), (x0 + 156, b - 120), (x0 + 156, b + 120), (x0 + 26, b + 120)]), poly([(x1 - 26, b - 120), (x1 - 156, b - 120), (x1 - 156, b + 120), (x1 - 26, b + 120)]))]
    return _vec(w, h, out)


def flashcam(body, grip, lens, glass, flash, ray, w=1080, h=900) -> dict:
    """Una compacta que dispara el flash."""
    fx, fy = 800, 300
    out = [fill(poly([(fx + (430 if i % 2 == 0 else 150) * math.cos(i * math.pi / 14) * (1 + .22 * (i % 4 == 0)), fy + (330 if i % 2 == 0 else 130) * math.sin(i * math.pi / 14)) for i in range(28)]), ray),
           fill(_rr(330, 250, 130, 60, 14), grip), fill(_rr(130, 290, 820, 540, 54), body), fill(_rr(130, 420, 820, 250, 0.1), grip), fill(circle(500, 550, 214), lens), fill(circle(500, 550, 176), body),
           fill(circle(500, 550, 150), lens), fill(circle(500, 550, 96), glass), fill(circle(460, 510, 30), flash), fill(_rr(706, 322, 190, 76, 14), flash), fill(_rr(196, 332, 110, 58, 12), lens)]
    return _vec(w, h, out)


def highball(glass, low, high, ice, fruit, rind, leaf, straw, w=560, h=1000) -> dict:
    """Vaso largo con hielo, rodaja y hierbabuena."""
    L = lambda y: 70 + (y - 170) * .055  # noqa: E731
    out = [fill(poly([(400, 0), (440, 10), (330, 700), (294, 700)]), straw), fill(poly([(L(300), 300), (w - L(300), 300), (w - L(960), 940), (L(960), 940)]), high),
           fill(smooth([(L(600), 640), (190, 596), (300, 660), (400, 604), (w - L(620), 640), (w - L(800), 800), (w - L(940), 938), (280, 944), (L(940), 938), (L(800), 800)]), low)]
    for x, y, a in ((190, 390, .25), (346, 420, -.3), (232, 556, -.15), (372, 590, .5), (196, 730, .4), (340, 770, -.2)):
        q = [(x + 74 * math.cos(a + math.pi / 4 + i * math.pi / 2), y + 74 * math.sin(a + math.pi / 4 + i * math.pi / 2)) for i in range(4)]
        out += [fill(poly(q), ice[:7] + "8C"), line(poly(q), ice, 5)]
    out.append(line(poly([(L(170), 170), (L(980), 976), (w - L(980), 976), (w - L(170), 170)], False), glass, 16))
    out += [fill(circle(96, 196, 112), rind), fill(circle(96, 196, 96), fruit)]
    out += [line(poly([(96, 196), (96 + 92 * math.cos(i * math.pi / 4), 196 + 92 * math.sin(i * math.pi / 4))], False), rind, 6) for i in range(8)]
    for a, n in ((-100, 150), (-60, 170), (-28, 130), (-140, 120)):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        out.append(fill(smooth([(330 + u * c - v * s, 250 + u * s + v * c) for u, v in ((0, 0), (n * .4, -n * .24), (n, 0), (n * .4, n * .24))]), leaf))
    return _vec(w, h, out)


def barcode(color, w=800, h=160, seed=7) -> dict:
    """Barras de adorno: no es un código que se pueda leer."""
    r, x, d = np.random.default_rng(seed), 0.0, []
    while x < w - 24:
        a = float(r.choice([5, 9, 14, 20]))
        d.append(poly([(x, 0), (x + a, 0), (x + a, h), (x, h)]))
        x += a + float(r.choice([5, 8, 13]))
    return _vec(round(x), h, [fill("".join(d), color)])


def gingham(a, b, w=1080, h=1350, n=9) -> dict:
    """Mantel de cuadros."""
    s, m = w / n, math.ceil(h * n / w)
    v = "".join(poly([(i * s, 0), (i * s + s / 2, 0), (i * s + s / 2, h), (i * s, h)]) for i in range(n))
    u = "".join(poly([(0, j * s), (w, j * s), (w, min(h, j * s + s / 2)), (0, min(h, j * s + s / 2))]) for j in range(m))
    x = "".join(poly([(i * s, j * s), (i * s + s / 2, j * s), (i * s + s / 2, min(h, j * s + s / 2)), (i * s, min(h, j * s + s / 2))]) for i in range(n) for j in range(m) if j * s < h)
    return _vec(w, h, [fill(v, a), fill(u, a), fill(x, b)])


def cutlery(plate, rim, steel, w=1080, h=780) -> dict:
    """Plato, tenedor y cuchillo; el plato queda libre para escribir."""
    c, y = w / 2, h / 2
    out = [fill(circle(c + 6, y + 12, 372), "#00000022"), fill(circle(c, y, 372), plate), line(circle(c, y, 316), rim, 5)]
    out += [fill(_rr(60 + i * 27, 90, 12, 170, 6), steel) for i in range(4)]
    out += [fill(smooth([(60, 240), (153, 240), (148, 320), (118, 360), (95, 360), (65, 320)]), steel), fill(_rr(94, 340, 25, 350, 12), steel)]
    out += [fill(smooth([(w - 118, 100), (w - 78, 150), (w - 62, 280), (w - 70, 396), (w - 118, 400)]), steel), fill(_rr(w - 118, 380, 28, 310, 12), steel)]
    return _vec(w, h, out)


def egg(white, edge, yolk, shine, w=1000, h=960) -> dict:
    """Un huevo frito."""
    pts = [(500, 40), (690, 20), (820, 130), (960, 230), (930, 420), (985, 600), (850, 760), (700, 800), (610, 930), (430, 900), (290, 920), (170, 780), (40, 680), (70, 480), (20, 300), (160, 190), (260, 60)]
    out = [fill(smooth([(x, y + 14) for x, y in pts]), edge), fill(smooth(pts), white), fill(circle(500, 470, 292), yolk)]
    out.append(line(smooth([(300, 380), (350, 290), (440, 236)], False), shine, 26))
    return _vec(w, h, out)


def paella(pan, handle, rice, rice2, shrimp, stripe, mussel, meat, pea, pepper, lemon, w=1000, h=1000) -> dict:
    """Una paella desde arriba."""
    r, c = np.random.default_rng(4), 500
    out = [line(circle(x, 500, 54), handle, 26) for x in (46, 954)]
    out += [fill(circle(c, c, 450), pan), fill(circle(c, c, 408), rice)]
    out.append(fill("".join(smooth([(x + 13 * math.cos(a) + q * 5 * math.sin(a), y + 13 * math.sin(a) - q * 5 * math.cos(a)) for a, q in ((t, 0), (t + 1.57, .1), (t + 3.14, 0), (t + 4.71, .1))]) for x, y, t in
                            ((c + d * math.cos(b), c + d * math.sin(b), t) for d, b, t in zip(390 * np.sqrt(r.uniform(0, 1, 170)), r.uniform(0, 6.28, 170), r.uniform(0, 3.1, 170)))), rice2))
    for i in range(6):
        a = i * math.pi / 3 + .3
        x, y, k = c + 250 * math.cos(a), c + 250 * math.sin(a), a + 1.2
        out.append(line(smooth([(x + 74 * math.cos(k + t), y + 74 * math.sin(k + t)) for t in np.linspace(0, 3.6, 8)], False), shrimp, 44))
        out += [line(poly([(x + 56 * math.cos(k + t), y + 56 * math.sin(k + t)), (x + 92 * math.cos(k + t), y + 92 * math.sin(k + t))], False), stripe, 6) for t in (.6, 1.3, 2.0, 2.7)]
    for i in range(5):
        a = i * 2 * math.pi / 5 + .9
        x, y = c + 118 * math.cos(a), c + 118 * math.sin(a)
        p = [(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a)) for u, v in ((-52, 0), (0, -34), (62, 0), (0, 34))]
        out += [fill(smooth(p), mussel), fill(smooth([(x + (u - x) * .6, y + (v - y) * .6) for u, v in p]), meat)]
    for i in range(7):
        a = i * 2 * math.pi / 7
        x, y, k = c + 348 * math.cos(a), c + 348 * math.sin(a), a + 1.57
        out.append(line(smooth([(x - 52 * math.cos(k), y - 52 * math.sin(k)), (x + 10 * math.cos(a), y + 10 * math.sin(a)), (x + 52 * math.cos(k), y + 52 * math.sin(k))], False), pepper, 24))
    out.append(fill("".join(circle(c + d * math.cos(b), c + d * math.sin(b), 13) for d, b in zip(r.uniform(40, 380, 24), r.uniform(0, 6.28, 24))), pea))
    out += [fill(circle(c, c, 62), lemon), line("".join(poly([(c, c), (c + 52 * math.cos(i * math.pi / 4), c + 52 * math.sin(i * math.pi / 4))], False) for i in range(8)), "#FFFFFF", 6)]
    return _vec(w, h, out)


def jar(glass, fill_, fill2, cloth, dots, string, w=700, h=900) -> dict:
    """Un bote de mermelada con su tapa de tela."""
    out = [fill(_rr(40, 230, w - 80, 650, 84), glass), fill(_rr(66, 290, w - 132, 564, 62), fill_)]
    out += [fill(circle(x, y, r), fill2) for x, y, r in ((160, 800, 46), (560, 780, 54), (130, 380, 36), (590, 420, 44), (350, 820, 34), (470, 330, 30))]
    n, y0 = 9, 236
    out.append(fill(poly([(60, y0)] + [(20 + (w - 40) * (i + q) / n, y0 + (56 if q else 14)) for i in range(n) for q in (0, .5)] + [(w - 20, y0 + 14), (w - 60, y0), (w - 96, 120), (w - 150, 46), (150, 46), (96, 120)]), cloth))
    out += [fill(circle(x, y, 13), dots) for y, xs in ((90, (190, 290, 390, 490)), (150, (140, 240, 350, 450, 560)), (246, (110, 220, 330, 440, 550))) for x in xs]
    out += [fill(_rr(70, 184, w - 140, 24, 12), string), line(smooth([(350, 196), (290, 150), (262, 200), (350, 196), (438, 150), (410, 206), (350, 196)], False), string, 9)]
    return _vec(w, h, out)


def cup(body, sleeve, lid, w=160, h=200) -> dict:
    """Un vaso de café para llevar."""
    return _vec(w, h, [fill(poly([(26, 44), (134, 44), (118, 196), (42, 196)]), body), fill(poly([(31, 88), (129, 88), (122, 152), (38, 152)]), sleeve), fill(_rr(16, 24, 128, 26, 8), lid), fill(_rr(34, 6, 92, 24, 8), lid)])


def scooter(body, dark, seat, wheel, hub, box, light, w=1000, h=760) -> dict:
    """Una moto de reparto con su cajón."""
    out = [fill(circle(x, 620, 124), wheel) for x in (220, 790)] + [fill(circle(x, 620, 60), hub) for x in (220, 790)]
    out += [line(poly([(790, 620), (690, 180)], False), dark, 30), line(smooth([(690, 180), (640, 150), (580, 160)], False), dark, 26),
            fill(smooth([(90, 560), (110, 440), (220, 390), (400, 400), (440, 470), (450, 560), (560, 560), (600, 420), (640, 260), (730, 250), (760, 430), (720, 600), (600, 668), (380, 668), (330, 560), (220, 480), (120, 530)]), body),
            fill(_rr(170, 360, 260, 56, 26), seat), fill(_rr(60, 80, 330, 290, 26), box), fill(_rr(60, 150, 330, 14, 4), dark), fill(circle(724, 292, 36), light),
            fill(smooth([(660, 520), (720, 468), (800, 466), (880, 520), (900, 560), (850, 530), (780, 512), (700, 540)]), dark)]
    return _vec(w, h, out)


def citymap(ground, block, water, road, w=1080, h=900, seed=6) -> dict:
    """Un plano de barrio inventado."""
    r, out = np.random.default_rng(seed), [fill(_rr(0, 0, w, h, .1), ground)]
    xs, ys = [0, 150, 330, 470, 660, 820, 960, w], [0, 130, 290, 430, 600, 740, h]
    d = [_rr(a + 9, c + 9, b - a - 18, e - c - 18, 10) for a, b in zip(xs, xs[1:]) for c, e in zip(ys, ys[1:]) if r.uniform() > .12]
    out += [fill("".join(d), block), line(smooth([(-20, h * .86), (w * .25, h * .70), (w * .5, h * .78), (w * .74, h * .52), (w + 20, h * .46)], False), water, 74), line(poly([(-10, h * .1), (w * .55, h * .52), (w + 10, h * .96)], False), road, 26)]
    return _vec(w, h, out)


def burger(bun, bun2, seed, lettuce, tomato, cheese, meat, onion, w=900, h=1100, gap=46) -> dict:
    """Una hamburguesa abierta en pisos."""
    c, y, out = w / 2, 250, []
    out.append(fill(smooth([(90, y), (110, 130), (240, 36), (c, 10), (w - 240, 36), (w - 110, 130), (w - 90, y), (c, y + 12)]), bun))
    out += [fill(circle(x, q, 11, 7), seed) for x, q in ((250, 110), (330, 70), (430, 56), (540, 64), (630, 104), (380, 130), (490, 120), (590, 160), (290, 170))]
    y += gap
    out.append(fill(smooth([(60, y + 20), (150, y - 8), (300, y + 10), (450, y - 8), (620, y + 10), (760, y - 6), (840, y + 22), (780, y + 66), (690, y + 40), (590, y + 74), (480, y + 42), (370, y + 76), (260, y + 42), (160, y + 72)]), lettuce))
    y += 74 + gap
    out += [fill(_rr(x, y, 330, 52, 26), tomato) for x in (100, 470)]
    y += 52 + gap
    out += [fill(_rr(80, y, w - 160, 106, 48), meat), fill(poly([(100, y - 12), (w - 100, y - 12), (w - 190, y + 34), (w - 300, y + 14), (c + 40, y + 74), (c - 80, y + 14), (240, y + 40)]), cheese)]
    y += 106 + gap
    out += [line(circle(x, y + 22, 120, 20), onion, 16) for x in (240, 460, 670)]
    y += 44 + gap
    out.append(fill(smooth([(90, y), (c, y - 6), (w - 90, y), (w - 100, y + 96), (w - 170, y + 130), (c, y + 136), (170, y + 130), (100, y + 96)]), bun2))
    return _vec(w, round(y + 140), out)


def cheese(top, side, hole, rind, w=1000, h=640) -> dict:
    """Una cuña de queso."""
    out = [fill(poly([(40, 330), (700, 60), (960, 300), (960, 360), (40, 330)]), top), fill(poly([(40, 330), (960, 300), (960, 560), (40, 600)]), side), fill(smooth([(700, 60), (820, 100), (930, 200), (960, 300), (880, 246), (790, 140)]), rind)]
    out += [fill(circle(x, y, a, b), hole) for x, y, a, b in ((200, 460, 62, 54), (400, 400, 40, 34), (480, 520, 54, 46), (690, 420, 74, 64), (860, 500, 40, 36), (330, 540, 26, 22), (560, 206, 58, 22), (740, 220, 44, 18), (400, 282, 34, 12))]
    return _vec(w, h, out)


def shopsign(board, edge, chain, nail, w=900, h=640) -> dict:
    """El cartel de la puerta, colgado de su cadena; el centro queda libre."""
    out = [line(poly([(170, 240), (450, 34), (730, 240)], False), chain, 12), fill(circle(450, 34, 26), nail), fill(_rr(20, 226, w - 40, 400, 46), edge), fill(_rr(42, 248, w - 84, 356, 30), board)]
    return _vec(w, h, out + [fill(circle(x, 268, 13), edge) for x in (170, 730)])


def tupper(lid, body, foods, w=300, h=230) -> dict:
    """Una fiambrera con lo de hoy."""
    out = [fill(_rr(6, 30, w - 12, h - 36, 34), body), fill(_rr(24, 48, w - 48, h - 72, 22), lid)]
    out += [fill(_rr(36, 60, 128, h - 96, 14), foods[0]), fill(_rr(174, 60, w - 210, 60, 14), foods[1]), fill(_rr(174, 130, w - 210, h - 166, 14), foods[2])]
    return _vec(w, h, out)


def icecream(cone, grid, s1, s2, s3, chip, w=640, h=1100) -> dict:
    """Un cucurucho de tres bolas."""
    c, out = w / 2, []
    out += [fill(poly([(130, 560), (w - 130, 560), (c, 1090)]), cone)]
    for i in range(1, 5):
        t, u = i / 5, 380 * i / 5
        out += [line(poly([(130 + u, 560), (130 + 190 * t, 560 + 530 * t)], False), grid, 8), line(poly([(w - 130 - u, 560), (w - 130 - 190 * t, 560 + 530 * t)], False), grid, 8)]
    for x, y, r, k in ((c, 190, 176, s3), (c - 92, 400, 176, s1), (c + 92, 430, 176, s2)):
        out.append(fill(circle(x, y, r), k))
        out.append(fill(smooth([(x + r * 1.04 * math.cos(t), y + r * .62 + 22 * (i % 2)) for i, t in enumerate(np.linspace(math.pi, 0, 9))] + [(x + r * .8, y), (x - r * .8, y)]), k))
    out += [fill(_rr(x, y, 34, 12, 6), chip) for x, y in ((250, 120), (340, 90), (390, 180), (280, 210), (330, 260), (150, 360), (230, 330), (190, 440), (440, 380), (480, 460), (400, 470))]
    return _vec(w, h, out)


def loaf(crust, cut, flour, pin, grip, w=1080, h=620) -> dict:
    """Una hogaza con sus cortes y el rodillo."""
    out = [fill(circle(420, 340, 380, 236), crust)]
    for i in range(4):
        x = 190 + i * 140
        out.append(fill(smooth([(x, 480), (x + 10, 340), (x + 90, 200), (x + 100, 210), (x + 62, 350), (x + 22, 484)]), cut))
    r = np.random.default_rng(3)
    out.append(fill("".join(circle(x, y, q) for x, y, q in zip(r.uniform(180, 660, 46), r.uniform(200, 480, 46), r.uniform(3, 8, 46))), flour))
    c, s = math.cos(-1.0), math.sin(-1.0)
    m = lambda pts: [(860 + x * c - y * s, 340 + x * s + y * c) for x, y in pts]  # noqa: E731
    return _vec(w, h, out + [line(poly(m([(-330, 0), (330, 0)]), False), grip, 40), line(poly(m([(-210, 0), (210, 0)]), False), pin, 104)])


def cloche(dome, shine, plate, knob, w=1000, h=640) -> dict:
    """La campana de un plato servido."""
    out = [fill(circle(500, 72, 44), knob), fill(poly([(100, 520)] + [(500 + 400 * math.cos(t), 520 + 410 * math.sin(t)) for t in np.linspace(math.pi, 2 * math.pi, 41)]), dome),
           line(smooth([(190, 440), (230, 310), (330, 210), (420, 172)], False), shine, 26), fill(_rr(30, 520, 940, 52, 26), plate), fill(_rr(180, 572, 640, 30, 15), shine)]
    return _vec(w, h, out)


def chefhat(cloth, fold, band, w=900, h=800) -> dict:
    """Un gorro de cocina."""
    out = [fill(smooth([(210, 560), (90, 480), (40, 330), (130, 190), (280, 170), (370, 60), (530, 40), (640, 150), (780, 170), (865, 310), (820, 470), (690, 560)]), cloth), fill(_rr(196, 500, 508, 250, 24), cloth)]
    out += [line(smooth([(x, 700 if i % 2 else 560), (x + (450 - x) * .06, 420), (x - (450 - x) * .05, 300 + 20 * (i % 2))], False), fold, 11) for i, x in enumerate((290, 400, 510, 620))]
    return _vec(w, h, out + [fill(_rr(196, 640, 508, 110, 20), band)])


def foodtruck(body, band, glass, awn1, awn2, wheel, hub, dark, light, w=1080, h=700) -> dict:
    """Una furgoneta de comida con el toldo abierto."""
    out = [fill(_rr(30, 70, 760, 480, 40), body), fill(poly([(780, 200), (930, 200), (1040, 380), (1050, 550), (780, 550)]), body), fill(poly([(810, 236), (912, 236), (992, 372), (810, 372)]), glass), fill(_rr(30, 430, 1020, 56, .1), band),
           fill(_rr(120, 190, 560, 200, 10), dark), fill(_rr(100, 384, 600, 26, 8), light)]
    n, s = 8, 620 / 8
    out += [fill(poly([(108 + i * 73, 150), (181 + i * 73, 150), (90 + (i + 1) * s, 236), (90 + i * s, 236)]) + poly([(90 + i * s + s / 2 + s / 2 * math.cos(t), 236 + s / 2 * math.sin(t)) for t in np.linspace(0, math.pi, 13)]), awn1 if i % 2 else awn2) for i in range(n)]
    out += [fill(circle(x, 560, 88), wheel) for x in (220, 860)] + [fill(circle(x, 560, 40), hub) for x in (220, 860)]
    return _vec(w, h, out + [fill(_rr(1006, 430, 40, 50, 12), light), fill(_rr(300, 30, 200, 44, 10), band)])


def bubble(color, w=900, h=600, tail=.22, r=70) -> dict:
    """Un bocadillo; `tail` = dónde sale el pico."""
    b, x = h - 90, w * tail
    return _vec(w, h, [fill(_rr(0, 0, w, b, r), color), fill(poly([(x, b - 6), (x + 120, b - 6), (x + 6, h)]), color)])


def care(kind, color, sw=11, w=160) -> dict:
    """Símbolos de cuidado: 0 agua, 1 lejía, 2 plancha, 3 secado, 4 en seco."""
    q = lambda d: line(d, color, sw)  # noqa: E731
    if kind == 0:
        out = [q(poly([(14, 40), (34, 136), (126, 136), (146, 40)], False)), q(smooth([(22, 62), (46, 50), (72, 64), (98, 50), (138, 62)], False))]
    elif kind == 2:
        out = [q(poly([(16, 124), (146, 124), (128, 52), (62, 52)], False)), q(smooth([(16, 124), (34, 92), (76, 84), (136, 84)], False)), fill(circle(88, 104, 8), color)]
    elif kind == 1:
        out = [q(poly([(80, 22), (146, 134), (14, 134)])), q(poly([(26, 26), (134, 140)], False)), q(poly([(134, 26), (26, 140)], False))]
    elif kind == 3:
        out = [q(poly([(18, 18), (142, 18), (142, 142), (18, 142)])), q(circle(80, 80, 44)), fill(circle(80, 80, 8), color)]
    else:
        out = [q(circle(80, 80, 62)), q(poly([(56, 112), (56, 52), (90, 52), (102, 66), (90, 82), (56, 82)], False))]
    return _vec(w, w, out)


def receipt(paper, shade, w=800, h=1200, n=20) -> dict:
    """Un tique largo, cortado en dientes."""
    s = w / n
    pts = [(0, 16)] + [(i * s + s / 2 * q, 0 if q else 16) for i in range(n) for q in (0, 1)] + [(w, 16), (w, h - 16)] + [(w - i * s - s / 2 * q, h if q else h - 16) for i in range(n) for q in (0, 1)] + [(0, h - 16)]
    return _vec(w + 24, h + 24, [fill(poly([(x + 24, y + 24) for x, y in pts]), shade), fill(poly(pts), paper)])


def guilloche(c1, c2, w=1000, n=12, k=7) -> dict:
    """La roseta de seguridad de los diplomas: ondas que se cruzan."""
    c, out = w / 2, []
    for j in range(k):
        for s, col in ((1, c1), (-1, c2)):
            t = np.linspace(0, 2 * math.pi, 181)[:-1]
            r = w * (.34 + .13 * np.sin(n * t * s + j * 2 * math.pi / k))
            out.append(line(smooth(list(zip(c + r * np.cos(t), c + r * np.sin(t)))), col, 2.6))
    return _vec(w, w, out)


def drop(color, shine, w=300, h=400) -> dict:
    """Una gota."""
    return _vec(w, h, [fill(smooth([(150, 6), (196, 96), (262, 190), (284, 262), (246, 352), (150, 392), (54, 352), (16, 262), (38, 190), (104, 96)]), color), line(smooth([(66, 262), (78, 312), (118, 344)], False), shine, 15)])


def strata(colors, parts, glass, cap, w=440, h=1000) -> dict:
    """Un frasco con su contenido por capas, en proporción."""
    out, y, t = [fill(_rr(140, 0, 160, 130, 18), cap), fill(_rr(170, 120, 100, 60, 4), glass), fill(_rr(10, 170, w - 20, h - 180, 60), glass)], h - 34, sum(parts)
    H = h - 250
    for c, p in zip(colors, parts):
        q = H * p / t
        out.append(fill(_rr(34, y - q, w - 68, q - 8, min(34, q * .3)), c))
        y -= q
    return _vec(w, h, out)


def parcel(box, side, inside, tape, colors, w=1000, h=900) -> dict:
    """Una caja que se abre y suelta papelillos."""
    out, r = [], np.random.default_rng(8)
    for i in range(34):
        a, d = r.uniform(-2.7, -.44), r.uniform(190, 560)
        x, y, t, q = 500 + d * math.cos(a) * .86, 500 + d * math.sin(a) * .86, r.uniform(0, 3), r.uniform(12, 25)
        k = colors[i % len(colors)]
        out.append(fill(circle(x, y, q * .7), k) if i % 3 == 0 else fill(poly([(x + q * (u * math.cos(t) - v * .45 * math.sin(t)), y + q * (u * math.sin(t) + v * .45 * math.cos(t))) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]), k))
    return _vec(w, h, out + [fill(poly([(180, 520), (820, 520), (760, 600), (240, 600)]), inside), fill(poly([(180, 520), (240, 600), (90, 670), (20, 570)]), side), fill(poly([(820, 520), (760, 600), (910, 670), (980, 570)]), side),
                             fill(poly([(180, 560), (820, 560), (800, 886), (200, 886)]), box), fill(poly([(450, 560), (550, 560), (546, 700), (454, 700)]), tape), line(poly([(250, 830), (370, 830)], False), side, 12), line(poly([(250, 800), (330, 800)], False), side, 12)])


def tape(color, w=240, h=74) -> dict:
    """Un trozo de cinta adhesiva."""
    n = 6
    a = [(8 if i % 2 else 0, h * i / n) for i in range(n + 1)]
    return _vec(w, h, [fill(poly(a + [(w - x, y) for x, y in a[::-1]]), color)])


def scissors(blade, grip, pin, w=300, h=200) -> dict:
    """Unas tijeras abiertas, mirando a la derecha."""
    out = [line(circle(56, y, 38, 30), grip, 16) for y in (46, 154)]
    return _vec(w, h, out + [fill(poly([(84, 60), (296, 122), (270, 138), (92, 84)]), blade), fill(poly([(84, 140), (296, 78), (270, 62), (92, 116)]), blade), fill(circle(158, 100, 9), pin)])


def cartons(box, side, tape_, n=1, w=300, h=300) -> dict:
    """Cajas apiladas: una, tres o seis."""
    rows = {1: (1,), 3: (2, 1), 6: (3, 2, 1)}[n]
    s = min(w / rows[0], h / len(rows))
    out = []
    for j, k in enumerate(rows):
        for i in range(k):
            x, y = w / 2 + (i - k / 2) * s + 3, h - (j + 1) * s + 3
            q = s - 6
            out += [fill(_rr(x, y, q, q, s * .05), box), fill(_rr(x, y, q, q * .16, s * .04), side), fill(_rr(x + q * .40, y, q * .20, q * .42, 2), tape_), line(poly([(x + q * .62, y + q * .82), (x + q * .86, y + q * .82)], False), side, s * .04)]
    return _vec(w, h, out)


def halfplate(plate, rim, dirt, dirt2, shine, seam, w=900) -> dict:
    """Un plato: media cara sucia y media reluciente."""
    c, r = w / 2, np.random.default_rng(12)
    out = [fill(circle(c, c, 440), rim), fill(circle(c, c, 424), plate), line(circle(c, c, 300), rim, 8)]
    a = np.linspace(math.pi / 2, 3 * math.pi / 2, 13)
    out.append(fill(smooth([(c - 6 + min(0, (250 + r.uniform(-56, 90)) * math.cos(t)), c + (250 + r.uniform(-30, 90)) * math.sin(t)) for t in a]), dirt))
    out += [fill(circle(c - x, c + y, q), dirt2) for x, y, q in ((90, -160, 42), (200, -40, 56), (110, 90, 34), (220, 130, 26), (60, 210, 40), (310, 40, 20), (280, -190, 16), (350, 150, 13))]
    for x, y, q in ((170, -190, 90), (270, 30, 56), (120, 170, 66)):
        out.append(fill(poly([(c + x + q * (1 if i % 2 == 0 else .15) * math.cos(i * math.pi / 4), c + y + q * (1 if i % 2 == 0 else .15) * math.sin(i * math.pi / 4)) for i in range(8)]), shine))
    return _vec(w, w, out + [line(poly([(c, 0), (c, w)], False), seam, 10)])


def candles(waxes, wick, flame, glow, holder, w=1000, h=900) -> dict:
    """Tres velas de distinta altura, encendidas."""
    out = []
    for (x, y, q), c in zip(((210, 400, 150), (500, 220, 170), (790, 480, 150)), waxes):
        out += [fill(circle(x, y - 90, 130), glow), fill(_rr(x - q / 2, y, q, 860 - y, 16), c), line(poly([(x, y + 4), (x, y - 34)], False), wick, 9),
                fill(smooth([(x, y - 170), (x + 26, y - 104), (x + 34, y - 58), (x, y - 24), (x - 34, y - 58), (x - 20, y - 104)]), flame),
                fill(smooth([(x - q / 2, y + 2), (x - q / 2 + 20, y + 90), (x - q / 2 + 40, y + 10), (x + 4, y + 50), (x + q / 2 - 36, y + 8), (x + q / 2 - 16, y + 130), (x + q / 2, y + 2), (x, y - 8)]), "#FFFFFF38")]
    return _vec(w, h, out + [fill(_rr(40, 846, 920, 44, 22), holder)])


def folder(back, front, paper, edge, w=900, h=700) -> dict:
    """Una carpeta con papeles que asoman."""
    return _vec(w, h, [fill(poly([(20, 90), (50, 50), (320, 50), (366, 110), (870, 110), (870, 640), (20, 640)]), back), fill(poly([(90, 20), (800, 44), (790, 500), (80, 480)]), edge), fill(poly([(110, 60), (830, 72), (820, 500), (100, 500)]), paper),
                       fill(poly([(0, 220), (900, 220), (862, 690), (38, 690)]), front)])


def sofa(body, dark, leg, cushion, w=1000, h=420) -> dict:
    """Un sofá de frente."""
    out = [fill(_rr(x, 350, 24, 66, 6), leg) for x in (120, 856)] + [fill(_rr(90, 20, 820, 260, 60), dark), fill(_rr(120, 190, 376, 120, 28), body), fill(_rr(504, 190, 376, 120, 28), body), fill(_rr(100, 292, 800, 74, 22), body)]
    out += [fill(_rr(10, 120, 130, 246, 54), body), fill(_rr(860, 120, 130, 246, 54), body)]
    return _vec(w, h, out + [fill(poly([(700, 80), (838, 62), (852, 200), (716, 214)]), cushion)])


def clipboard(board, paper, clip, shade, w=940, h=1240) -> dict:
    """Un portapapeles; la hoja queda libre."""
    return _vec(w, h, [fill(_rr(0, 40, w, h - 40, 44), board), fill(_rr(44, 104, w - 88, h - 150, 10), paper), fill(_rr(w / 2 - 170, 26, 340, 104, 20), clip), fill(_rr(w / 2 - 70, 0, 140, 66, 30), clip), fill(circle(w / 2, 34, 15), board), fill(_rr(w / 2 - 170, 100, 340, 14, 6), shade)])


def slate(board, white, hinge, w=1000, h=300) -> dict:
    """La claqueta, abierta."""
    def bar(p, q, h_):
        (x0, y0), (x1, y1) = p, q
        L = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        at = lambda a, b: (x0 + ux * a - uy * b, y0 + uy * a + ux * b)  # noqa: E731
        o, s = [fill(poly([at(0, 0), at(L, 0), at(L, h_), at(0, h_)]), board)], L / 8
        return o + [fill(poly([at(i * s + 34, 0), at(i * s + 34 + s / 2, 0), at(i * s + s / 2, h_), at(max(0, i * s), h_)]), white) for i in range(8) if i * s + 34 + s / 2 <= L]
    return _vec(w, h, bar((24, 130), (980, 6), 72) + bar((0, 216), (w, 216), 84) + [fill(circle(46, 206, 26), hinge)])


def dirchair(cloth, wood, dark, w=800, h=900) -> dict:
    """Una silla de tijera, de las de rodaje; la espalda queda libre."""
    out = [line(poly([(150, 860), (650, 520)], False), wood, 34), line(poly([(650, 860), (150, 520)], False), wood, 34), line(poly([(110, 866), (690, 866)], False), wood, 30)]
    out += [fill(_rr(x, 40, 34, 490, 8), wood) for x in (112, 654)] + [fill(_rr(80, 330, 98, 34, 12), dark), fill(_rr(622, 330, 98, 34, 12), dark), fill(_rr(100, 480, 600, 60, 14), cloth)]
    return _vec(w, h, out + [fill(_rr(90, 70, 620, 190, 10), cloth)])


def dog(fur, ear, muzzle, nose, tongue, collar, tag, w=900, h=1000) -> dict:
    """Un perro que posa de frente."""
    out = [fill(smooth([(450, 560), (640, 640), (760, 820), (790, 1040), (110, 1040), (140, 820), (260, 640)]), fur), fill(smooth([(450, 700), (560, 780), (580, 1040), (320, 1040), (340, 780)]), muzzle),
           fill(smooth([(450, 70), (620, 100), (716, 230), (720, 400), (640, 560), (450, 640), (260, 560), (180, 400), (184, 230), (280, 100)]), fur)]
    for s in (1, -1):
        out += [fill(smooth([(450 + s * 200, 110), (450 + s * 330, 150), (450 + s * 392, 330), (450 + s * 350, 500), (450 + s * 270, 440), (450 + s * 220, 280)]), ear), fill(circle(450 + s * 118, 306, 38), nose), fill(circle(450 + s * 118 + 12, 292, 12), "#FFFFFF")]
    out += [fill(smooth([(450, 350), (560, 410), (590, 510), (520, 590), (450, 600), (380, 590), (310, 510), (340, 410)]), muzzle), fill(smooth([(410, 540), (490, 540), (500, 630), (450, 676), (400, 630)]), tongue),
            fill(smooth([(376, 396), (450, 376), (524, 396), (490, 452), (450, 470), (410, 452)]), nose), line(smooth([(350, 520), (400, 550), (450, 520), (500, 550), (550, 520)], False), nose, 12), line(poly([(450, 466), (450, 522)], False), nose, 11)]
    return _vec(w, h, out + [line(smooth([(262, 636), (350, 700), (450, 722), (550, 700), (638, 636)], False), collar, 46), fill(circle(450, 772, 38), tag)])


def leaves(colors, w=1080, h=1350, n=34, seed=2, keep=.36) -> dict:
    """Hojas de otoño por los bordes, con el centro libre."""
    r, out, i = np.random.default_rng(seed), [], 0
    while i < n:
        x, y = r.uniform(0, w), r.uniform(0, h)
        if max(abs(x / w - .5), abs(y / h - .5)) < keep:
            continue
        a, q = r.uniform(0, 6.28), r.uniform(48, 104)
        c, s, k = math.cos(a), math.sin(a), colors[i % len(colors)]
        m = lambda pts: [(x + (u * c - v * s) * q, y + (u * s + v * c) * q) for u, v in pts]  # noqa: E731, B023
        out += [fill(smooth(m([(-1, 0), (-.45, -.44), (.25, -.46), (1, 0), (.25, .46), (-.45, .44)])), k), line(poly(m([(-1.35, 0), (.75, 0)]), False), "#00000030", 5)]
        i += 1
    return _vec(w, h, out)


def dashbox(color, w=960, h=830, n=26, sw=9) -> dict:
    """El recuadro de rayas por donde se recorta."""
    s, d = 2 * (w + h - 4 * sw) / (n * 2), []
    def at(t):
        for a, b, u, v in ((sw, sw, 1, 0), (w - sw, sw, 0, 1), (w - sw, h - sw, -1, 0), (sw, h - sw, 0, -1)):
            q = (w if u else h) - 2 * sw
            if t <= q:
                return a + u * t, b + v * t
            t -= q
        return sw, sw
    for i in range(n):
        p, m, e = at(i * 2 * s), at((i * 2 + .58) * s), at((i * 2 + 1.16) * s)
        c = [(x, y) for x, y in ((sw, sw), (w - sw, sw), (w - sw, h - sw), (sw, h - sw)) if (p[0] - x) * (e[0] - x) == 0 and (p[1] - y) * (e[1] - y) == 0 and p != (x, y) != e and p[0] != e[0] and p[1] != e[1]]
        d.append(poly([p] + (c or [m]) + [e], False))
    return _vec(w, h, [line("".join(d), color, sw)])


def lawnsign(board, post, shade, w=900, h=900) -> dict:
    """El cartel de una agencia clavado en el césped; la tabla queda libre."""
    out = [fill(_rr(80, 0, 44, h, 8), post), fill(_rr(40, 70, w - 80, 34, 8), post), fill(_rr(108, 0, 16, h, 4), shade)]
    out += [fill(_rr(x, 100, 10, 60, 2), shade) for x in (260, 730)]
    return _vec(w, h, out + [fill(_rr(170, 162, w - 220, 430, 14), shade), fill(_rr(170, 150, w - 220, 430, 14), board)])


def grass(color, dark, w=1080, h=260, seed=4) -> dict:
    """Césped con el borde de briznas."""
    r = np.random.default_rng(seed)

    def row(y, k):
        p, x = [(0, h), (0, y)], 0.0
        while x < w:
            s = 9 + r.random() * 9
            p += [(x + s * .5 + r.random() * 8 - 4, y - k * (.4 + r.random())), (min(x + s, w), y)]
            x += s
        return poly(p + [(w, h)])
    return _vec(w, h, [fill(row(62, 52), dark), fill(row(92, 46), color)])


def doorway(frame, leaf, leaf2, knob, mat, w=760, h=1100) -> dict:
    """Una puerta abierta hacia dentro; el hueco queda libre a la derecha de la hoja."""
    out = [fill(poly([(0, 0), (w, 0), (w, h - 60), (w - 40, h - 60), (w - 40, 40), (40, 40), (40, h - 60), (0, h - 60)]), frame)]
    out += [fill(poly([(40, 40), (270, 110), (270, h - 130), (40, h - 60)]), leaf)]
    for a, b in ((.10, .44), (.52, .90)):
        f = lambda x, t: 40 + 70 * (x - 40) / 230 + t * ((h - 60 - 70 * (x - 40) / 230) - (40 + 70 * (x - 40) / 230))
        out.append(fill(poly([(82, f(82, a)), (230, f(230, a)), (230, f(230, b)), (82, f(82, b))]), leaf2))
    return _vec(w, h, out + [fill(circle(248, h * .53, 13, 16), knob), fill(poly([(150, h - 50), (w - 60, h - 50), (w - 10, h), (70, h)]), mat)])


def keyring(ring, key, key2, tag, w=660, h=900) -> dict:
    """Un llavero colgado: dos llaves y una casita; la casita queda libre."""
    def one(cx, cy, a, c):
        ca, sa = math.cos(a), math.sin(a)
        t = lambda q: [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in q]
        ring_pts = [(72 * math.cos(x), 80 + 72 * math.sin(x)) for x in np.linspace(0, 2 * math.pi, 28, endpoint=False)]
        hole = [(22 * math.cos(-x), 48 + 22 * math.sin(-x)) for x in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
        blade = [(-19, 140), (19, 140), (19, 400), (0, 424), (-19, 400), (-19, 372), (-48, 372), (-48, 340), (-19, 340), (-19, 318), (-38, 318), (-38, 288), (-19, 288)]
        return [fill(poly(t(blade)), c), fill(smooth(t(ring_pts)) + smooth(t(hole)), c)]
    out = one(250, 190, .30, key2) + one(300, 190, -.16, key)
    out += [line(circle(280, 130, 100), ring, 16), line(poly([(340, 210), (504, 420)], False), ring, 9)]
    return _vec(w, h, out + [fill(poly([(504, 410), (648, 530), (620, 530), (620, 700), (388, 700), (388, 530), (360, 530)]), tag), fill(circle(504, 462, 13), ring)])


def floorplan(wall, room, wet, line_c, wood, w=1000, h=760) -> dict:
    """Plano de un piso inventado de dos dormitorios, con sus muebles."""
    T = 16
    out = [fill(_rr(0, 0, w, h, 4), wall)]
    R = ((T, T, 400, 330, room), (T, 362, 270, 382, room), (302, 362, 180, 382, wet), (432, T, 552, 330, wood), (498, 330, 486, 126, wood), (498, 472, 486, 272, wet))
    out += [fill(poly([(x, y), (x + a, y), (x + a, y + b), (x, y + b)]), c) for x, y, a, b, c in R]
    gap = lambda x, y, a, b, c: fill(poly([(x, y), (x + a, y), (x + a, y + b), (x, y + b)]), c)
    out += [gap(414, 220, 20, 90, room), gap(200, 344, 80, 20, room), gap(330, 344, 80, 20, wet), gap(700, 454, 110, 20, wood), gap(560, 0, 260, 7, "#FFFFFF"), gap(0, 100, 7, 160, "#FFFFFF"), gap(0, 480, 7, 150, "#FFFFFF"), gap(w - 7, 540, 7, 130, "#FFFFFF")]
    L = lambda d: line(d, line_c, 5)
    out += [L(_rr(60, 50, 210, 230, 12)), L(poly([(60, 120), (270, 120)], False)), L(_rr(76, 62, 82, 44, 8)), L(_rr(172, 62, 82, 44, 8))]
    out += [L(_rr(56, 520, 170, 200, 12)), L(poly([(56, 580), (226, 580)], False)), L(_rr(96, 532, 90, 36, 8))]
    out += [L(_rr(322, 640, 140, 86, 30)), L(circle(352, 470, 26, 34)), L(_rr(426, 440, 42, 70, 10))]
    out += [L(_rr(480, 60, 96, 290, 18)), L(poly([(480, 156), (576, 156)], False)), L(poly([(480, 252), (576, 252)], False)), L(_rr(650, 150, 110, 110, 55)), L(_rr(850, 60, 110, 200, 8))]
    out += [L(circle(x, y, 20)) for x, y in ((830, 100), (830, 160), (830, 220))]
    out += [L(poly([(520, 690), (960, 690)], False)), L(_rr(560, 700, 70, 34, 6)), L(circle(800, 716, 12)), L(circle(850, 716, 12)), L(_rr(600, 530, 220, 90, 8))]
    return _vec(w, h, out)


def stairs(colors, side, w=1080, h=800, base=0.0) -> dict:
    """Escalera que sube hacia la derecha: un color por peldaño."""
    n, out = len(colors), []
    for i, c in enumerate(colors):
        x, y = w * i / n, h * (1 - base) * (1 - (i + 1) / n)
        out += [fill(poly([(x, y), (w, y), (w, h), (x, h)]), c), fill(poly([(x, y), (w, y), (w, y + 12), (x, y + 12)]), side)]
    return _vec(w, h, out)


def mailbox(body, dark, flag, post, letter, w=700, h=900) -> dict:
    """Buzón de casa con la puerta abierta y una carta que asoma."""
    out = [fill(_rr(300, 430, 80, h - 430, 6), post), fill(_rr(360, 430, 20, h - 430, 2), dark)]
    out += [fill("M170 450L170 230C170 90 640 90 640 230L640 450Z", body), fill("M60 450L60 230C60 110 280 110 280 230L280 450Z", dark), fill("M84 430L84 236C84 138 256 138 256 236L256 430Z", "#1C1C22")]
    out += [fill(poly([(20, 250), (220, 210), (236, 330), (36, 372)]), letter), line(poly([(20, 250), (134, 300), (220, 210)], False), dark, 5)]
    return _vec(w, h, out + [fill(_rr(520, 40, 18, 230, 4), flag), fill(_rr(520, 40, 104, 62, 6), flag), fill(circle(529, 270, 17), dark)])


def housetag(wall, roof, window, w=300, h=280) -> dict:
    """Casita simple, para repetir."""
    return _vec(w, h, [fill(_rr(208, 30, 34, 90, 3), roof), fill(poly([(36, 126), (264, 126), (264, h), (36, h)]), wall), fill(poly([(0, 142), (150, 10), (300, 142), (276, 166), (150, 58), (24, 166)]), roof), fill(poly([(40, 146), (150, 50), (260, 146)]), wall),
                       fill(_rr(122, 190, 56, 90, 6), roof), fill(_rr(66, 176, 38, 44, 4), window), fill(_rr(196, 176, 38, 44, 4), window)])


def gumball(balls, glass, body, dark, metal, w=700, h=1100) -> dict:
    """Una máquina de bolas de chicle."""
    r = np.random.default_rng(5)
    out = [fill(_rr(300, 760, 100, 260, 10), dark), fill(_rr(170, 1010, 360, 80, 30), body), fill(circle(350, 330, 300), glass)]
    pts = []
    for y in range(0, 7):
        for x in range(0, 9):
            px, py = 350 + (x - 4) * 66 + (33 if y % 2 else 0), 590 - y * 57
            if math.hypot(px - 350, py - 330) < 262 and (y < 5 or r.random() < .55):
                pts.append((px, py))
    for i, (x, y) in enumerate(pts):
        out += [fill(circle(x, y, 33), balls[int(r.integers(len(balls)))]), fill(circle(x - 11, y - 12, 8), "#FFFFFFB0")]
    out += [line(smooth([(120, 330), (140, 220), (210, 130)], False), "#FFFFFFA0", 18), fill(_rr(240, 0, 220, 50, 22), body)]
    out += [fill(poly([(150, 590), (550, 590), (600, 800), (100, 800)]), body), fill(circle(350, 684, 56), metal), fill(_rr(338, 636, 24, 96, 10), dark), fill(_rr(286, 760, 128, 70, 14), dark)]
    return _vec(w, h, out)


def bike(frame, wheel, metal, seat, w=1000, h=640) -> dict:
    """Una bici de paseo, de lado."""
    a, b, c, s, d = (210, 420), (790, 420), (450, 420), (380, 190), (700, 180)
    out = []
    for x, y in (a, b):
        out += [line(poly([(x, y), (x + 186 * math.cos(q), y + 186 * math.sin(q))], False), metal, 4) for q in np.linspace(0, 2 * math.pi, 14, endpoint=False)]
        out += [line(circle(x, y, 194), wheel, 20), fill(circle(x, y, 18), wheel)]
    out += [line(poly(p, False), frame, 22) for p in ((a, s, c, a), (s, d), (c, d), ((676, 90), b))]
    out += [line(poly([s, (362, 130)], False), metal, 16), fill(smooth([(290, 112), (360, 104), (440, 118), (420, 140), (320, 142)]), seat)]
    out += [line(smooth([(676, 96), (700, 60), (770, 56), (800, 96)], False), wheel, 18), line(circle(450, 420, 54), metal, 14), line(poly([(450, 420), (500, 500)], False), wheel, 14), fill(_rr(470, 494, 70, 18, 6), wheel)]
    out += [line(poly([(450, 366), (210, 402)], False), metal, 6), line(poly([(450, 474), (210, 438)], False), metal, 6)]
    return _vec(w, h, out)


def flower(petal, center, stem, n=8, long=1.0, tip=.5, rings=1, w=400, h=640) -> dict:
    """Una flor inventada: `n` pétalos, más o menos largos y en punta, en una o varias coronas."""
    out = [line(smooth([(200, 210), (208, 400), (196, 640)], False), stem, 13)]
    for s in (-1, 1):
        y = 470 + s * 34
        out.append(fill(smooth([(202, y + 40), (200 + s * 60, y - 20), (200 + s * 130, y - 44), (200 + s * 90, y + 26)]), stem))
    for k in range(rings):
        L, W = 170 * long * (1 - .3 * k), 170 * long * (1 - .3 * k) * math.sin(math.pi / n) * 1.15
        for i in range(n):
            q = 2 * math.pi * (i + .5 * (k % 2)) / n - math.pi / 2
            f = lambda u, v: (200 + u * math.cos(q) - v * math.sin(q), 210 + u * math.sin(q) + v * math.cos(q))
            out.append(fill(smooth([f(18, 0), f(L * (.35 + .3 * (1 - tip)), W * .55), f(L * .85, W * .8 * (1 - tip)), f(L, 0), f(L * .85, -W * .8 * (1 - tip)), f(L * (.35 + .3 * (1 - tip)), -W * .55)]), petal[(i + k) % len(petal)]))
    return _vec(w, h, out + [fill(circle(200, 210, 40 * max(.7, long)), center)])


def quotes(color, w=600, h=420) -> dict:
    """Unas comillas grandes."""
    q = lambda x: f"M{x} 420L{x} 210C{x} 80 {x + 70} 10 {x + 200} 0L{x + 226} 70C{x + 160} 92 {x + 128} 130 {x + 124} 190L{x + 250} 190L{x + 250} 420Z"
    return _vec(w, h, [fill(q(20), color), fill(q(330), color)])


def arrow(color, turn=0, w=400, h=400) -> dict:
    """Una flecha de señal; `turn` en grados desde la derecha."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    p = [(-170, -38), (40, -38), (-46, -124), (48, -124), (172, 0), (48, 124), (-46, 124), (40, 38), (-170, 38)]
    return _vec(w, h, [fill(poly([(200 + x * c - y * s, 200 + x * s + y * c) for x, y in p]), color)])


def clockface(rim, face, tick, hand, hour=5, minute=10, w=800) -> dict:
    """Un reloj de pared con la hora que se diga."""
    c = w / 2
    out = [fill(circle(c, c, c), rim), fill(circle(c, c, c * .88), face)]
    for i in range(12):
        q, k = math.pi * i / 6, .66 if i % 3 == 0 else .74
        out.append(line(poly([(c + c * k * math.cos(q), c + c * k * math.sin(q)), (c + c * .80 * math.cos(q), c + c * .80 * math.sin(q))], False), tick, 26 if i % 3 == 0 else 14))
    for q, k, g in (((hour + minute / 60) * 30, .42, 34), (minute * 6, .62, 22)):
        q = math.radians(q - 90)
        out.append(line(poly([(c - .1 * c * math.cos(q), c - .1 * c * math.sin(q)), (c + k * c * math.cos(q), c + k * c * math.sin(q))], False), hand, g))
    return _vec(w, w, out + [fill(circle(c, c, 34), hand)])


def cone(body, band, base, w=520, h=640) -> dict:
    """Un cono de obra."""
    f = lambda t: (260 - 34 - 146 * t, 260 + 34 + 146 * t, 30 + 540 * t)
    q = lambda a, b: poly([(f(a)[0], f(a)[2]), (f(a)[1], f(a)[2]), (f(b)[1], f(b)[2]), (f(b)[0], f(b)[2])])
    return _vec(w, h, [fill(_rr(10, 560, 500, 70, 18), base), fill(q(0, 1), body), fill(q(.26, .46), band), fill(q(.66, .86), band)])


def barrier(a, b, leg, w=1080, h=420) -> dict:
    """Una valla de obra a franjas."""
    out = [fill(_rr(x, 0, 36, h, 8), leg) for x in (150, 894)]
    for y in (40, 220):
        out.append(fill(_rr(20, y, w - 40, 120, 8), a))
        for x in range(60, w - 120, 180):
            out.append(fill(poly([(x + 60, y), (x + 140, y), (x + 80, y + 120), (x, y + 120)]), b))
    return _vec(w, h, out)


def aboard(frame, slate, dark, chalk, w=900, h=1240) -> dict:
    """Una pizarra de acera, de las de dos hojas; el centro queda libre."""
    out = [fill(poly([(150, 60), (820, 60), (900, h - 40), (840, h - 40)]), dark), fill(_rr(30, 0, 800, h - 130, 26), frame), fill(_rr(74, 48, 712, h - 250, 10), slate)]
    out += [fill(_rr(x, h - 150, 64, 150, 8), frame) for x in (50, 746)]
    return _vec(w, h, out + [fill(_rr(330, h - 196, 90, 20, 8), chalk), fill(_rr(440, h - 200, 60, 24, 8), "#F2C14E")])


def hazard(a, b, w=1080, h=120, n=9) -> dict:
    """Una franja de aviso a rayas inclinadas."""
    s = w / n
    return _vec(w, h, [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), a)] + [fill(poly([(max(0, i * s), 0) if i >= 0 else (0, 0), (min(w, i * s + s / 2), 0), (min(w, max(0, i * s + s / 2 - h * .8)), h), (max(0, i * s - h * .8), h)]), b) for i in range(n + 1) if i * s < w])


def trip(sign, ink, w=900, h=800) -> dict:
    """Señal de ojo con el escalón: triángulo y alguien que tropieza."""
    out = [fill(smooth([(450, 10), (470, 30), (886, 740), (870, 790), (30, 790), (14, 740), (430, 30)], k=30), ink), fill(poly([(450, 84), (816, 736), (84, 736)]), sign)]
    out += [fill(poly([(190, 700), (400, 700), (400, 640), (700, 640), (700, 700), (716, 700), (716, 716), (190, 716)]), ink), fill(circle(560, 330, 44), ink)]
    out += [line(poly(p, False), ink, g) for p, g in (([(520, 390), (424, 500)], 62), ([(424, 510), (478, 580), (440, 640)], 34), ([(414, 510), (340, 570), (270, 566)], 34), ([(516, 392), (596, 440), (640, 400)], 26), ([(500, 396), (430, 380), (390, 420)], 26))]
    return _vec(w, h, out)


def _garment(kind, main, dark, light):
    """Trazados de una prenda en una caja de 300 × 360: camiseta, jersey, pantalón, falda, vestido o abrigo."""
    m = lambda pts: [(300 - x, y) for x, y in pts]  # noqa: E731
    both = lambda half: poly(half + m(half)[::-1])  # noqa: E731
    neck = smooth([(116, 18), (130, 40), (150, 46), (170, 40), (184, 18)], False)
    if kind == "tee":
        arm = [(74, 30), (8, 110), (60, 146), (92, 112)]
        out = [fill(poly(arm), dark), fill(poly(m(arm)), dark), fill(both([(116, 18), (74, 30), (78, 344)]), main), line(neck, dark, 9)]
        return out + [line(poly([(80, 326), (220, 326)], False), dark, 3)]
    if kind == "sweater":
        arm = [(78, 32), (40, 90), (10, 292), (58, 304), (86, 150)]
        out = [fill(poly(arm), dark), fill(poly(m(arm)), dark), fill(both([(116, 18), (76, 32), (72, 320)]), main), fill(_rr(72, 312, 156, 34, 6), dark), line(neck, light, 14)]
        for y in (110, 150):
            out.append(line(poly([(76 + i * 14.8, y + (14 if i % 2 else 0)) for i in range(11)], False), light, 7))
        return out + [line(poly([(x, 316), (x, 342)], False), main, 3) for x in range(84, 224, 14)]
    if kind == "trousers":
        out = [fill(poly([(76, 14), (224, 14), (246, 350), (170, 350), (150, 130), (130, 350), (54, 350)]), main), fill(poly([(76, 14), (224, 14), (227, 46), (73, 46)]), dark)]
        out += [line(poly([(150, 46), (150, 130)], False), dark, 4), fill(circle(150, 30, 7), light), line(smooth([(82, 50), (100, 84), (76, 98)], False), dark, 4), line(smooth([(218, 50), (200, 84), (224, 98)], False), dark, 4)]
        return out + [line(poly([(100, 110), (92, 346)], False), dark, 3), line(poly([(200, 110), (208, 346)], False), dark, 3)]
    if kind == "skirt":
        out = [fill(poly([(92, 40), (208, 40), (278, 330), (22, 330)]), main), fill(_rr(90, 22, 120, 32, 6), dark)]
        return out + [fill(poly([(150 + a * 58, 54), (150 + a * 128, 330), (150 + a * 128 - 22, 330)]), dark) for a in (-.7, -.35, 0, .35, .7)] + [line(poly([(28, 316), (272, 316)], False), light, 5)]
    if kind == "dress":
        out = [fill(both([(104, 14), (92, 60), (106, 150), (34, 340)]), main), fill(poly([(106, 146), (194, 146), (200, 172), (100, 172)]), dark), fill(smooth([(116, 10), (128, 54), (150, 66), (172, 54), (184, 10)], False) + "Z", light)]
        return out + [fill(circle(x, y, 7), light) for x, y in ((120, 214), (176, 206), (92, 286), (146, 268), (204, 280), (120, 320), (178, 324), (232, 326), (74, 326))]
    arm = [(74, 34), (34, 96), (14, 262), (60, 270), (88, 150)]                                  # abrigo
    out = [fill(poly(arm), dark), fill(poly(m(arm)), dark), fill(both([(112, 16), (72, 34), (62, 346)]), main), fill(poly([(112, 16), (150, 130), (188, 16), (150, 40)]), light)]
    out += [fill(poly(p), dark) for p in ([(112, 16), (150, 130), (112, 96), (90, 40)], [(188, 16), (150, 130), (188, 96), (210, 40)])]
    out.append(line(poly([(150, 130), (150, 346)], False), dark, 4))
    out += [fill(circle(x, y, 7), light) for x in (132, 168) for y in (168, 214)]
    return out + [fill(_rr(x, 250, 50, 14, 4), dark) for x in (84, 166)]


def garment(kind, main, dark, light, w=300, h=360) -> dict:
    """Una prenda extendida: tee, sweater, trousers, skirt, dress o coat."""
    return _vec(w, h, _garment(kind, main, dark, light))


def _shift(paths, dx, dy, k=1.0) -> list:
    """Los mismos trazados, movidos y a otro tamaño."""
    out = []
    for p in paths:
        d, num, axis = [], "", 0
        for ch in p["d"] + " ":
            if ch.isdigit() or ch in ".-" and not (ch == "-" and num):
                num += ch
                continue
            if num:
                d.append(_n(float(num) * k + (dy if axis else dx)))
                axis, num = 1 - axis, ""
            if ch != " " or d and d[-1] != " ":
                d.append(ch)
        q = {**p, "d": "".join(d).strip()}
        if "stroke_w" in q:
            q["stroke_w"] = round(q["stroke_w"] * k, 2)
        out.append(q)
    return out


def _hook(cx, top, metal, w=9, half=92) -> list:
    """Percha: gancho y hombros; la prenda cuelga debajo."""
    return [line(smooth([(cx - 16, top + 22), (cx - 14, top + 6), (cx + 2, top), (cx + 16, top + 12), (cx + 10, top + 30), (cx, top + 42), (cx, top + 62)], False), metal, w),
            line(poly([(cx - half, top + 104), (cx, top + 60), (cx + half, top + 104)], False), metal, w + 3)]


def rail(bar, wheel, metal, items, w=1080, h=900) -> dict:
    """Un perchero con ruedas y su ropa. `items` = [[prenda, color, sombra, detalle], …]."""
    out = [fill(_rr(x, 40, 22, h - 96, 8), bar) for x in (60, w - 82)] + [fill(_rr(20, 30, w - 40, 24, 12), bar), fill(_rr(40, h - 130, w - 80, 20, 8), bar)]
    out += [fill(circle(x, h - 34, 32), wheel) for x in (71, w - 71)] + [fill(circle(x, h - 34, 11), bar) for x in (71, w - 71)]
    n = max(1, len(items))
    k = min(1.75, (w - 170) / (n * 300 * .92))
    step = 300 * k * .92
    for i, it in enumerate(items):
        cx = w / 2 + (i - (n - 1) / 2) * step
        out += _hook(cx, 20, metal, 8, 86) + _shift(_garment(*it), cx - 150 * k, 92, k)
    return _vec(w, h, out)


def hanger(wood, metal, shade, w=900, h=460) -> dict:
    """Una percha de madera vacía."""
    out = [line(smooth([(396, 96), (388, 40), (440, 10), (494, 40), (486, 100), (450, 130), (450, 190)], False), metal, 20)]
    out.append(fill(smooth([(450, 176), (500, 200), (860, 380), (884, 420), (850, 440), (640, 350), (450, 262), (260, 350), (50, 440), (16, 420), (40, 380), (400, 200)], k=9), wood))
    out.append(line(smooth([(70, 412), (270, 314), (450, 226), (630, 314), (830, 412)], False), shade, 8))
    return _vec(w, h, out)


def catwalk(floor, edge, wall, light, seats, w=1080, h=1350) -> dict:
    """Una pasarela en fuga, con focos y público a los lados."""
    out = [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), wall)]
    for i, x in enumerate((90, 330, 750, 990)):
        out += [fill(poly([(x - 16, 60), (x + 16, 60), (540 + (x - 540) * .5 + 150, h * .62), (540 + (x - 540) * .5 - 150, h * .62)]), light + "2E"), fill(_rr(x - 34, 0, 68, 66, 12), seats)]
    out += [fill(poly([(430, h * .40), (650, h * .40), (980, h), (100, h)]), floor), line(poly([(430, h * .40), (100, h)], False), edge, 10), line(poly([(650, h * .40), (980, h)], False), edge, 10)]
    for r in range(5):
        t = r / 4
        y, s = h * (.47 + .43 * t ** 1.4), 26 + 62 * t
        gap = 150 + 330 * t ** 1.2
        for side in (-1, 1):
            for j in range(3):
                x = 540 + side * (gap + j * s * 2.3)
                if not s <= x <= w - s:
                    continue
                out += [fill(circle(x, y - s * 1.1, s * .56), seats), fill(smooth([(x - s, y + s * 1.2), (x - s * .8, y - s * .3), (x, y - s * .5), (x + s * .8, y - s * .3), (x + s, y + s * 1.2)]), seats)]
    return _vec(w, h, out)


def model(skin, hair, coat, dark, light, leg, w=420, h=1150) -> dict:
    """Alguien que desfila con abrigo largo."""
    out = [fill(poly(p), c) for p, c in (([(176, 720), (226, 720), (206, 1090), (166, 1090)], leg), ([(214, 720), (268, 720), (300, 1050), (258, 1060)], leg), ([(160, 1080), (212, 1080), (212, 1130), (120, 1130)], dark), ([(252, 1050), (304, 1040), (330, 1096), (246, 1096)], dark))]
    out += [fill(_rr(186, 150, 48, 80, 14), skin), fill(circle(210, 98, 62, 74), skin), fill(smooth([(146, 110), (140, 46), (200, 10), (268, 34), (284, 110), (262, 90), (226, 56), (170, 70)], k=8), hair), fill(circle(270, 34, 34), hair)]
    out += [fill(smooth([(110, 240), (66, 420), (40, 610), (84, 622), (132, 420)], k=9), dark), fill(smooth([(310, 240), (356, 410), (392, 590), (350, 606), (290, 420)], k=9), dark), fill(circle(62, 636, 22), skin), fill(circle(374, 616, 22), skin)]
    out += [fill(poly([(170, 206), (108, 236), (120, 480), (76, 830), (344, 830), (300, 480), (312, 236), (250, 206)]), coat), fill(poly([(170, 206), (210, 380), (250, 206), (210, 236)]), light)]
    out += [fill(poly([(170, 206), (210, 380), (150, 330), (132, 226)]), dark), fill(poly([(250, 206), (210, 380), (270, 330), (288, 226)]), dark), fill(poly([(117, 470), (303, 470), (306, 510), (113, 510)]), dark), line(poly([(210, 510), (210, 826)], False), dark, 5)]
    return _vec(w, h, out)


def woven(ground, thread, edge, stitch, w=1000, h=640, step=16) -> dict:
    """Una etiqueta tejida cosida a la prenda: trama, orillo y cuatro puntadas."""
    out = [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), ground)]
    out += [line(poly([(0, y), (w, y)], False), thread, 2) for y in range(step // 2, h, step)]
    out += [fill(poly([(0, y), (w, y), (w, y + 26), (0, y + 26)]), edge) for y in (0, h - 26)]
    for x, y, a, b in ((14, 48, 1, 1), (w - 14, 48, -1, 1), (14, h - 48, 1, -1), (w - 14, h - 48, -1, -1)):
        out += [line(poly([(x - a * 34, y + b * i * 15), (x + a * 26, y + b * i * 15 + b * 8)], False), stitch, 7) for i in range(4)]
    return _vec(w, h, out)


def jeans(denim, dark, seam, patch, button, w=800, h=1150) -> dict:
    """Un vaquero de frente, con pespuntes, bolsillos y remaches."""
    leg = [(140, 40), (60, 1110), (330, 1110), (400, 440), (470, 1110), (740, 1110), (660, 40)]
    out = [fill(poly(leg), denim), fill(poly([(140, 40), (660, 40), (667, 130), (133, 130)]), dark), fill(poly([(60, 1110), (64, 1050), (336, 1050), (330, 1110)]), dark), fill(poly([(740, 1110), (736, 1050), (464, 1050), (470, 1110)]), dark)]
    st = lambda p: line(p, seam, 5)  # noqa: E731
    out += [st(poly([(134, 118), (666, 118)], False)), st(poly([(140, 54), (660, 54)], False)), st(poly([(66, 1040), (336, 1040)], False)), st(poly([(734, 1040), (464, 1040)], False))]
    out += [fill(smooth([(160, 134), (190, 236), (290, 250), (312, 134)], False) + "Z", dark), fill(smooth([(640, 134), (610, 236), (510, 250), (488, 134)], False) + "Z", dark)]
    out += [st(smooth([(150, 134), (184, 250), (296, 264), (322, 134)], False)), st(smooth([(650, 134), (616, 250), (504, 264), (478, 134)], False)), st(smooth([(400, 134), (400, 380), (446, 330), (454, 134)], False)), st(poly([(400, 380), (400, 440)], False))]
    out += [fill(_rr(x, 26, 30, 116, 6), denim) for x in (220, 550)] + [line(_rr(x, 26, 30, 116, 6), dark, 4) for x in (220, 550)]
    out += [fill(circle(400, 86, 22), button), fill(circle(400, 86, 9), dark)] + [fill(circle(x, y, 9), button) for x, y in ((160, 146), (312, 146), (640, 146), (488, 146))]
    return _vec(w, h, out + [fill(poly([(120, 640), (250, 624), (262, 744), (112, 756)]), patch)] + [line(poly([(x, y), (x + 4, y + 22)], False), seam, 6) for x, y in ((130, 628), (166, 624), (202, 619), (238, 614), (124, 742), (160, 740), (196, 737), (236, 734))])


def sewing(body, dark, metal, wheel, cloth_, thread, table, w=1080, h=800) -> dict:
    """Una máquina de coser con su tela y su bobina."""
    out = [fill(_rr(0, 690, w, 60, 10), table), fill(_rr(150, 590, 800, 104, 26), dark)]
    out += [fill(smooth([(210, 250), (240, 190), (820, 180), (900, 230), (910, 594), (700, 594), (690, 400), (640, 360), (380, 360), (360, 440), (230, 440)], k=14), body), fill(circle(922, 320, 62), wheel), fill(circle(922, 320, 20), dark)]
    out += [fill(_rr(286, 430, 28, 90, 6), metal), line(poly([(300, 510), (300, 596)], False), metal, 9), fill(_rr(262, 574, 80, 16, 6), metal)]
    out += [fill(smooth([(0, 600), (120, 570), (330, 588), (560, 580), (580, 604), (420, 640), (380, 740), (300, 790), (120, 770), (0, 790)], k=9), cloth_), line(poly([(0, 648), (300, 596)], False), thread, 5)]
    out += [fill(_rr(560, 80, 90, 104, 8), thread), fill(_rr(546, 70, 118, 16, 6), metal), fill(_rr(546, 176, 118, 14, 6), metal), line(smooth([(560, 120), (440, 96), (330, 160), (300, 250), (300, 440)], False), thread, 4)]
    out += [fill(circle(770, 300, 36), metal), line(poly([(770, 300), (792, 278)], False), dark, 8), fill(circle(770, 420, 28), metal), line(poly([(770, 420), (770, 398)], False), dark, 7)]
    return _vec(w, h, out)


def tapemeasure(tape_, ink, w=1080, h=120, step=30) -> dict:
    """Una cinta de medir estirada."""
    out = [fill(poly([(0, 0), (w, 0), (w, h), (0, h)]), tape_)]
    return _vec(w, h, out + [line(poly([(x, 0), (x, h * (.62 if i % 5 == 0 else .34))], False), ink, 5 if i % 5 == 0 else 3) for i, x in enumerate(range(step // 2, w, step))])


def filmroll(film_, shade, core, hole, colors, w=1080, h=620) -> dict:
    """Un rollo de film a medio desenrollar con estampados encima."""
    out = [fill(poly([(160, 140), (w, 140), (w, 560), (160, 560)]), film_)]
    for i, x in enumerate(range(330, w, 190)):
        c = colors[i % len(colors)]
        out.append(fill(circle(x, 250, 62), c) if i % 2 == 0 else fill(poly([(x + 74 * math.cos(-math.pi / 2 + a * math.pi / 5) * (1 if a % 2 == 0 else .45), 250 + 74 * math.sin(-math.pi / 2 + a * math.pi / 5) * (1 if a % 2 == 0 else .45)) for a in range(10)]), c))
        c = colors[(i + 1) % len(colors)]
        out.append(fill(_rr(x - 64, 390, 128, 104, 20), c) if i % 2 else fill(poly([(x, 380), (x + 70, 500), (x - 70, 500)]), c))
    out += [fill(_rr(70, 60, 190, 560, 90), shade), fill(_rr(40, 60, 170, 560, 84), film_), fill(circle(125, 120, 70, 54), shade), fill(circle(125, 120, 44, 34), core), fill(circle(125, 120, 28, 20), hole)]
    return _vec(w, h, out)


def heatpress(body, dark, plate, cloth_, print_, led, w=1000, h=820) -> dict:
    """Una plancha térmica abierta con una camiseta encima."""
    out = [fill(_rr(120, 700, 760, 80, 18), dark), fill(poly([(700, 700), (860, 700), (880, 220), (800, 200)]), dark), fill(_rr(90, 600, 620, 56, 12), body), fill(_rr(330, 650, 140, 60, 8), dark)]
    out += [fill(poly([(60, 596), (740, 596), (690, 540), (110, 540)]), cloth_), fill(poly([(290, 584), (520, 584), (500, 552), (310, 552)]), print_)]
    out += [fill(poly([(150, 330), (170, 270), (850, 160), (866, 220)]), body), fill(poly([(150, 330), (866, 220), (870, 250), (154, 362)]), plate), line(smooth([(500, 214), (380, 120), (200, 130), (110, 190)], False), dark, 34), fill(_rr(66, 164, 84, 50, 24), body)]
    out += [fill(_rr(640, 60, 190, 116, 16), dark), fill(_rr(660, 80, 150, 54, 8), led)]
    out += [line(smooth([(x, 500), (x - 16, 470), (x + 14, 440), (x, 400)], False), print_, 9) for x in (280, 400, 520)]
    return _vec(w, h, out)


def washer(body, shade, rim, glass, water, foam, knob, c1, c2, w=800, h=960) -> dict:
    """Una lavadora con la colada dando vueltas."""
    out = [fill(_rr(20, 10, 760, 900, 40), body), fill(_rr(60, 900, 100, 50, 10), shade), fill(_rr(640, 900, 100, 50, 10), shade), fill(poly([(20, 170), (780, 170), (780, 182), (20, 182)]), shade)]
    out += [fill(_rr(70, 60, 220, 74, 14), shade), fill(circle(690, 96, 42), knob), line(poly([(690, 96), (712, 70)], False), body, 9), fill(circle(570, 96, 16), knob), fill(circle(510, 96, 16), knob)]
    out += [fill(circle(400, 540, 286), rim), fill(circle(400, 540, 236), glass)]
    wave_ = [(170 + 460 * i / 12, 560 + 18 * math.sin(i * 1.3)) for i in range(13)]
    out.append(fill(smooth(wave_ + [(612, 640), (540, 726), (400, 772), (260, 726), (188, 640)], k=9), water))
    out += [fill(smooth([(250, 520), (330, 430), (430, 470), (450, 560), (350, 620)]), c1), fill(smooth([(420, 600), (520, 520), (570, 600), (500, 700), (410, 690)]), c2)]
    out += [fill(circle(x, y, r), foam) for x, y, r in ((226, 556, 26), (268, 574, 18), (560, 552, 24), (600, 578, 16), (330, 700, 14), (384, 560, 12), (480, 744, 11))]
    return _vec(w, h, out + [line(smooth([(236, 470), (270, 390), (340, 346)], False), foam, 16)])


def siesta(sky, bands, sun, palm, trunk, net, skin, hat, w=1000, h=900) -> dict:
    """Atardecer a franjas con dos palmeras y alguien en la hamaca."""
    out = [fill(circle(500, 420, 380), sun)]
    out += [fill(poly([(100, y), (900, y), (900, y + t), (100, y + t)]), sky) for y, t in ((470, 12), (530, 18), (594, 26), (666, 34), (746, 60))]
    for x, s in ((170, 1), (830, -1)):
        out.append(fill(smooth([(x - 20, 860), (x - 4 + s * 16, 560), (x + s * 40, 270), (x + s * 62, 270), (x + 24 + s * 14, 560), (x + 24, 860)], k=8), trunk))
        for a in (-2.9, -2.3, -1.6, -.9, -.2):
            q, t = np.array([x + s * 50, 270.]), np.array([x + s * 50 + 190 * math.cos(a), 300 + 130 * math.sin(a) + 40 * abs(math.cos(a))])
            mid = (q + t) / 2 + np.array([0, -44])
            out.append(fill(smooth([tuple(q), tuple(mid + [0, -20]), tuple(t), tuple(mid + [0, 22])]), palm))
    out += [line(poly([(196, 560), (290, 620)], False), net, 8), line(poly([(804, 560), (710, 620)], False), net, 8)]
    out += [fill(smooth([(330, 610), (430, 590), (560, 620), (690, 600), (640, 700), (400, 700)], k=8), bands[0]), fill(circle(356, 584, 40), skin), fill(circle(350, 566, 78, 18), hat), fill(circle(350, 552, 40, 26), hat)]
    out.append(fill(smooth([(284, 616), (340, 690), (500, 734), (660, 690), (716, 616), (690, 740), (500, 806), (310, 740)], k=8), net))
    return _vec(w, h, out + [line(smooth([(330 + i * 8, 706 + i * 30), (500, 752 + i * 22), (670 - i * 8, 706 + i * 30)], False), bands[1], 7) for i in range(2)])


def sneaker(body, dark, sole, lace, stripe, w=1000, h=560) -> dict:
    """Una zapatilla de lona de perfil."""
    out = [fill(smooth([(70, 150), (120, 96), (300, 90), (360, 110), (470, 220), (640, 290), (860, 330), (930, 390), (936, 430), (930, 456), (500, 456), (76, 456), (62, 440), (54, 300)], k=9), body)]
    out += [fill(smooth([(640, 290), (860, 330), (930, 390), (940, 430), (934, 456), (820, 456), (704, 456), (690, 360)], k=9), sole), fill(smooth([(70, 150), (120, 96), (190, 92), (204, 300), (190, 456), (130, 456), (76, 456), (62, 440), (54, 300)], k=9), dark)]
    out += [fill(smooth([(300, 84), (396, 60), (430, 100), (520, 240), (470, 226), (360, 112)], k=8), dark)]
    for i in range(5):
        x, y = 346 + i * 62, 128 + i * 44
        out += [line(poly([(x - 34, y + 40), (x + 50, y - 6)], False), lace, 13), fill(circle(x - 36, y + 42, 8), dark)]
    out += [line(smooth([(236, 420), (340, 330), (420, 380), (560, 330)], False), stripe, 24)]
    return _vec(w, h, out + [fill(_rr(40, 440, 916, 76, 34), sole), line(poly([(70, 474), (926, 474)], False), stripe, 8), fill(_rr(40, 498, 916, 22, 10), dark)])


def yarn(c1, d1, c2, d2, needle, tip, w=1000, h=760) -> dict:
    """Dos ovillos y un par de agujas de punto cruzadas."""
    out = [line(poly([(150, 90), (700, 640)], False), needle, 20), line(poly([(850, 90), (330, 640)], False), needle, 20), fill(circle(146, 86, 30), tip), fill(circle(854, 86, 30), tip)]
    for cx, cy, r, c, d in ((340, 460, 220, c1, d1), (700, 520, 180, c2, d2)):
        out.append(fill(circle(cx, cy, r), c))
        for a0, off in ((.5, (-.5, -.2, .1, .4, .68)), (-.75, (-.6, -.3))):
            ux, uy = math.cos(a0), math.sin(a0)
            for o in off:
                half = r * math.sqrt(1 - o * o) * .94
                mx, my = cx - uy * o * r, cy + ux * o * r
                b = r * .22 * (1 - abs(o))
                out.append(line(smooth([(mx - ux * half, my - uy * half), (mx + uy * b, my - ux * b), (mx + ux * half, my + uy * half)], False), d, r * .035))
    return _vec(w, h, out + [line(smooth([(480, 640), (560, 716), (420, 740), (240, 716), (60, 730)], False), c1, 12)])


def tote(cloth_, shade, stitch, w=800, h=1000) -> dict:
    """Una bolsa de tela con asas largas."""
    out = [line(smooth([(250, 330), (262, 120), (400, 40), (538, 120), (550, 330)], False), shade, 38), fill(poly([(90, 300), (710, 300), (750, 970), (50, 970)]), cloth_)]
    out += [line(smooth([(220, 380), (240, 170), (400, 84), (560, 170), (580, 380)], False), cloth_, 38), fill(poly([(90, 300), (710, 300), (712, 344), (88, 344)]), shade)]
    out += [fill(poly([(x, 330), (x + 44, 330), (x + 44, 410), (x, 410)]), cloth_) for x in (199, 557)]
    out += [line(poly([(x + 6, 352), (x + 38, 352), (x + 38, 402), (x + 6, 402), (x + 6, 352), (x + 38, 402)], False), stitch, 4) for x in (199, 557)]
    return _vec(w, h, out + [line(poly([(66, 940), (734, 940)], False), stitch, 4)])


def roller(paint, wet, metal, grip, w=1000, h=1000) -> dict:
    """Un rodillo que deja su pasada en la pared."""
    out = [fill(poly([(140, 200), (720, 200), (720, 760), (660, 820), (640, 740), (560, 740), (540, 900), (480, 900), (470, 760), (380, 760), (360, 820), (300, 820), (290, 740), (200, 740), (180, 790), (140, 760)]), paint)]
    out += [fill(_rr(110, 90, 640, 150, 40), wet), fill(_rr(740, 130, 40, 70, 8), metal), line(poly([(776, 165), (880, 165), (880, 420), (620, 480), (620, 560)], False), metal, 24)]
    return _vec(w, h, out + [fill(_rr(584, 550, 72, 330, 32), grip), fill(_rr(600, 590, 40, 12, 6), metal)])


def wheel(tyre, tread, rim, hub, w=900) -> dict:
    """Una rueda de coche de frente."""
    c = w / 2
    out = [fill(circle(c, c, w * .49), tyre)]
    for i in range(36):
        a = i * math.pi / 18
        out.append(line(poly([(c + w * .45 * math.cos(a), c + w * .45 * math.sin(a)), (c + w * .485 * math.cos(a + .05), c + w * .485 * math.sin(a + .05))], False), tread, w * .016))
    out += [fill(circle(c, c, w * .34), rim), fill(circle(c, c, w * .30), tread)]
    for i in range(5):
        a = -math.pi / 2 + i * math.tau / 5
        p = lambda r, t: (c + w * r * math.cos(a + t), c + w * r * math.sin(a + t))   # noqa: E731,B023
        out.append(fill(poly([p(.07, -1), p(.32, -.2), p(.32, .2), p(.07, 1)]), rim))
    out += [fill(circle(c + w * .078 * math.cos(-math.pi / 2 + i * math.tau / 5), c + w * .078 * math.sin(-math.pi / 2 + i * math.tau / 5), w * .012), tread) for i in range(5)]
    return _vec(w, w, out + [fill(circle(c, c, w * .045), hub)])


def people(kind, color, w=300, h=700) -> dict:
    """Figuras de señal: man, woman, chair (silla de ruedas) o baby."""
    out = [fill(circle(150, 70, 58), color)]
    if kind == "man":
        out.append(fill(_rr(62, 146, 176, 250, 44), color))
        out += [fill(_rr(x, 330, 78, 350, 34), color) for x in (68, 154)]
    elif kind == "woman":
        out.append(fill(smooth([(110, 146), (190, 146), (216, 170), (286, 470), (14, 470), (84, 170)], k=11), color))
        out += [fill(_rr(x, 440, 62, 240, 28), color) for x in (80, 158)]
    elif kind == "chair":
        out = [fill(circle(120, 70, 52), color), line(poly([(122, 170), (130, 360), (222, 360), (250, 540), (290, 528)], False), color, 50), line(poly([(128, 250), (220, 250)], False), color, 34),
               line(smooth([(134 + 124 * math.cos(a), 474 + 124 * math.sin(a)) for a in np.linspace(math.radians(232), math.radians(35), 12)], False), color, 32)]
    else:
        out = [fill(circle(150, 90, 72), color), fill(_rr(74, 184, 152, 190, 60), color), fill(_rr(10, 210, 280, 56, 28), color)] + [fill(circle(x, 420, 44), color) for x in (92, 208)] + [fill(poly([(60, 330), (240, 330), (220, 420), (80, 420)]), color)]
    return _vec(w, h, out)


ART = {n: f for n, f in list(globals().items()) if callable(f) and getattr(f, "__module__", "") == __name__ and not n.startswith("_")
       and n not in ("poly", "smooth", "circle", "fill", "line")}
