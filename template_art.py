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


ART = {f.__name__: f for f in (lanes_one, lanes_zero, fan, deco_frame, scales, divider, wave, whale, fish, confetti, bubbles, pitch)}
