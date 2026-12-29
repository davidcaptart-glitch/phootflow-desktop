"""Más fotos de ejemplo de las plantillas de GRAPHICS (tanda 2): retratos, comida y producto, modelados aquí con números.
Nadie real y nada calcado: cada pieza es una altura sobre la mesa (o un perfil que gira) con luces de estudio.

    python tools/plantillas_fotos.py [cual]          # por defecto, todas a assets/graphics/plantillas/ejemplos
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "graphics", "plantillas", "ejemplos")


def rgb(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255
    return c ** 2.2


class Clay:
    """Alturas y colores que se van apilando; `shot` las ilumina. Unidades: 0..1 a lo ancho, y hacia abajo."""

    def __init__(self, w, h, bg, seed=1):
        self.w, self.h = w, h
        self.y, self.x = np.mgrid[0:h, 0:w].astype(np.float32) / w
        self.z = np.zeros((h, w), np.float32)
        self.c = np.empty((h, w, 3), np.float32)
        self.c[:] = rgb(bg)
        self.g = np.zeros((h, w), np.float32)
        self.last = np.zeros((h, w), np.float32)                                             # la máscara de la última pieza
        self.r = np.random.default_rng(seed)

    def win(self, x0, y0, x1, y1):
        """El trozo que toca una pieza: lo demás ni se mira."""
        q = [int(np.clip(v * self.w + d, 0, n)) for v, d, n in ((x0, -3, self.w), (y0, -3, self.h), (x1, 4, self.w), (y1, 4, self.h))]
        a, b = min(q[1], self.h - 1), min(q[0], self.w - 1)
        return slice(a, max(q[3], a + 1)), slice(b, max(q[2], b + 1))

    def put(self, m, z, color, gloss=.1, over=True, at=(slice(None), slice(None))):
        """`m` máscara 0..1, `z` altura. `over`: se apoya encima de lo que haya; si no, compite por altura."""
        Z = self.z[at]
        if over:
            z = z + (float(np.median(Z[m > .5])) if (m > .5).any() else 0)
        else:
            m = m * np.clip((z - Z) * self.w / 2 + .5, 0, 1)
        q = m[..., None]
        self.last = np.zeros_like(self.z)
        self.last[at] = m
        self.z[at] = Z * (1 - m) + z * m
        self.c[at] = self.c[at] * (1 - q) + (rgb(color) if isinstance(color, str) else color) * q
        self.g[at] = self.g[at] * (1 - m) + gloss * m

    def _uv(self, cx, cy, a, at):
        a = np.radians(a)
        dx, dy = self.x[at] - cx, self.y[at] - cy
        return dx * np.cos(a) + dy * np.sin(a), -dx * np.sin(a) + dy * np.cos(a)

    def egg(self, cx, cy, rx, ry, color, up=.5, a=0.0, gloss=.1, p=2.0, over=True, soft=2.2, taper=0.0):
        big = max(rx, ry) * (1 + abs(taper)) * 1.02
        at = self.win(cx - big, cy - big, cx + big, cy + big)
        u, v = self._uv(cx, cy, a, at)
        rx = rx * (1 - taper * v / ry)
        d = (np.abs(u / rx) ** p + np.abs(v / ry) ** p)
        m = np.clip((1 - d) * min(rx.min() if np.ndim(rx) else rx, ry) * self.w / 2 + .5, 0, 1)
        self.put(m, np.clip(1 - d, 0, 1) ** (1 / soft) * min(np.median(rx), ry) * up, color, gloss, over, at)

    def disc(self, cx, cy, r, color, z=.01, gloss=.1, edge=.004, over=True, ry=None):
        at = self.win(cx - r, cy - (ry or r), cx + r, cy + (ry or r))
        d = np.hypot(self.x[at] - cx, (self.y[at] - cy) * (r / (ry or r)))
        m = np.clip((r - d) * self.w + .5, 0, 1)
        self.put(m, z * np.clip((r - d) / edge, 0, 1) ** .5, color, gloss, over, at)

    def ring(self, cx, cy, r, w, color, up=.6, gloss=.2):
        at = self.win(cx - r - w, cy - r - w, cx + r + w, cy + r + w)
        d = np.abs(np.hypot(self.x[at] - cx, self.y[at] - cy) - r)
        self.put(np.clip((w - d) * self.w + .5, 0, 1), np.sqrt(np.clip(w * w - d * d, 0, None)) * up, color, gloss, True, at)

    def tube(self, pts, r, color, up=1.0, gloss=.1, over=True, close=False):
        """Un cordón por unos puntos (curva suave)."""
        p = np.array(pts, float)
        q = []
        n = len(p)
        for i in range(n - 1):
            a, b, c, d = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, n - 1)]
            for t in np.linspace(0, 1, 24, endpoint=False):
                q.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
        q.append(p[-1])
        q = np.array(q)
        at = self.win(*(q.min(0) - r), *(q.max(0) + r))
        line = np.full(self.z[at].shape, 255, np.uint8)
        q = q * self.w - np.array([at[1].start, at[0].start])
        cv2.polylines(line, [np.round(q * 8).astype(np.int32)], close, 0, 1, cv2.LINE_8, 3)
        d = np.minimum(cv2.distanceTransform(line, cv2.DIST_L2, 5) / self.w, 1)
        self.put(np.clip((r - d) * self.w + .5, 0, 1), np.sqrt(np.clip(r * r - d * d, 0, None)) * up, color, gloss, over, at)

    def blob(self, pts, color, up=.05, round_=.03, gloss=.1, over=True):
        """Un contorno suave con el canto redondeado."""
        p = np.array(pts, float)
        n, q = len(p), []
        for i in range(n):
            a, b, c, d = p[i - 1], p[i], p[(i + 1) % n], p[(i + 2) % n]
            for t in np.linspace(0, 1, 16, endpoint=False):
                q.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
        q = np.array(q)
        at = self.win(*q.min(0), *q.max(0))
        m = np.zeros(self.z[at].shape, np.uint8)
        q = q * self.w - np.array([at[1].start, at[0].start])
        cv2.fillPoly(m, [np.round(q * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
        d = cv2.distanceTransform((m > 127).astype(np.uint8), cv2.DIST_L2, 5) / self.w
        t = np.clip(d / round_, 0, 1)
        self.put(m.astype(np.float32) / 255, np.sqrt(1 - (1 - t) ** 2) * up, color, gloss, over, at)

    def rough(self, m, amount, f=60, seed=3):
        m = self.last if m is None else m
        n = cv2.resize(np.random.default_rng(seed).normal(size=(f * self.h // self.w, f)).astype(np.float32), (self.w, self.h), interpolation=cv2.INTER_CUBIC)
        self.z += n * m * amount
        return n

    def shot(self, sun=(-.55, -.62, .62), fill=.34, shadow=.55, reach=.06, back=True):
        z = cv2.GaussianBlur(self.z, (0, 0), self.w / 900)
        gy, gx = np.gradient(z * self.w)
        n = np.dstack([-gx, -gy, np.ones_like(gx)])
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        s = np.array(sun, np.float32)
        s /= np.linalg.norm(s)
        lit = np.clip(n @ s, 0, 1)
        dark = np.zeros_like(z)                                                              # sombra: lo que tapa el sol, a pasos
        step = 1.0
        for i in range(1, 36):
            d = i * step * self.w / 700
            m = np.float32([[1, 0, -s[0] * d / s[2]], [0, 1, -s[1] * d / s[2]]])
            sh = cv2.warpAffine(z, m, (self.w, self.h), borderMode=cv2.BORDER_REPLICATE) - d / self.w
            dark = np.maximum(dark, np.clip((sh - z) * self.w / 7, 0, 1))
        dark = cv2.GaussianBlur(dark, (0, 0), self.w / 260)
        ao = np.clip(1 - (cv2.GaussianBlur(z, (0, 0), self.w * reach / 2) - z) * 7, .45, 1.06)
        half = s + np.array([0, 0, 1])
        half /= np.linalg.norm(half)
        spec = np.clip(n @ half, 0, 1) ** 60 * self.g * 1.5 + np.clip(n @ half, 0, 1) ** 12 * self.g * .22
        warm, cool = np.array([1.05, 1.0, .93]), np.array([.90, .97, 1.10])
        light = (lit * (1 - dark * shadow) * .98)[..., None] * warm + (fill * ao * (.6 + .4 * n[..., 2]))[..., None] * cool
        c = self.c * light + (spec * (1 - dark))[..., None]
        c += self.r.normal(0, .006, (self.h, self.w, 1)) * np.sqrt(np.clip(c, .02, 1))
        c = np.clip(c, 0, None)
        c = c * (1 + c / 6) / (1 + c * .30) * 1.16
        return (np.clip(c, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)


# ------------------------------------------------------------------ retratos
def face(bg, skin, hair, top, lip, kind, w=1100, h=1375, turn=.0, glasses="", smile=.5, seed=1, dress="cuello", cut=False):
    """Un busto modelado en barro: ojos cerrados o en punto, sin nadie detrás. `kind` = peinado."""
    k = Clay(w, h, bg, seed)
    cx, cy = .5, .50
    dark = rgb(skin) * np.array([.80, .68, .64], np.float32)
    if kind == "larga":
        k.blob([(.27, .52), (.30, .27), (.50, .19), (.70, .27), (.74, .54), (.77, .90), (.66, .98), (.34, .98), (.23, .90)], hair, .05, .07, .35)
    if kind == "rizos":
        r = np.random.default_rng(5)
        for _ in range(120):
            a, q = r.uniform(0, 6.28), r.uniform(.5, 1) ** .5
            k.egg(cx + np.cos(a) * .265 * q, .43 + np.sin(a) * .25 * q, .05, .05, hair, .8, 0, .3)
    if kind == "mono":
        k.egg(.50, .165, .105, .095, hair, .7, 0, .35)
        for i in range(4):
            k.tube([(.41 + .012 * i, .16 + .02 * i), (.50, .10 + .036 * i), (.59 - .012 * i, .16 + .02 * i)], .004, hair, 1, .35)
    # hombros y cuello
    k.blob([(.04, 1.40), (.07, 1.12), (.22, .98), (.40, .92), (.60, .92), (.78, .98), (.93, 1.12), (.96, 1.40)], top, .10, .16, .04)
    k.rough(None, .0010, 70)
    k.blob([(.415, .70), (.585, .70), (.60, .92), (.655, .955), (.50, 1.06), (.345, .955), (.40, .92)], dark, .02, .06, .08)
    if dress == "alto":
        k.blob([(.385, .86), (.50, .885), (.615, .86), (.67, .985), (.50, 1.05), (.33, .985)], top, .035, .03, .04)
        for i in range(7):
            x = .40 + i * .034
            k.tube([(x, .885), (x, .985)], .005, top, .9, .04)
    elif dress == "camisa":
        for s in (1, -1):
            k.blob([(.5 + s * .10, .90), (.5 + s * .175, .955), (.5 + s * .13, 1.10), (.5 + s * .012, 1.03)], top, .03, .02, .05)
        for i in range(3):
            k.egg(.5, 1.13 + i * .10, .010, .010, "#FFFFFF", .5, 0, .4)
    # cabeza
    for s in (1, -1):
        k.egg(cx + s * .207, cy + .02, .036, .058, dark, .55, 0, .1)
    k.egg(cx, cy + .005, .212, .275, skin, .62, 0, .12, 2.25, True, 2.4, .10)
    hx = cx + turn * .05
    for s in (1, -1):                                                                        # colorete
        q = np.exp(-(((k.x - hx - s * .118) / .048) ** 2 + ((k.y - cy - .085) / .036) ** 2))[..., None] * .55
        k.c = k.c * (1 - q) + k.c * np.array([1.12, .62, .60]) * q
    k.blob([(hx - .016, cy - .04), (hx + .016, cy - .04), (hx + .036, cy + .075), (hx, cy + .10), (hx - .036, cy + .075)], skin, .045, .034, .14)
    ink = "#2A1A18"
    for s in (1, -1):
        ex = hx + s * .088
        if smile > .6:
            k.tube([(ex - .034, cy + .004), (ex, cy - .016), (ex + .034, cy + .004)], .0058, ink, .5, .2)
        else:
            k.egg(ex, cy - .004, .0165, .0215, ink, .5, 0, .9)
        k.tube([(ex - .042, cy - .072 - (s < 0) * .004), (ex, cy - .092), (ex + .042, cy - .072 - (s > 0) * .004)], .0085, hair if kind != "calvo" else "#3A2A22", .6, .1)
    b = .03 * smile
    if kind in ("calvo", "corta") and lip == "barba":
        k.blob([(cx - .208, cy + .03), (cx - .165, cy + .10), (cx - .075, cy + .125), (cx, cy + .115), (cx + .075, cy + .125), (cx + .165, cy + .10), (cx + .208, cy + .03), (cx + .19, cy + .19),
                (cx + .10, cy + .30), (cx, cy + .325), (cx - .10, cy + .30), (cx - .19, cy + .19)], "#3A2A22", .035, .05, .12)
        k.rough(None, .0016, 130)
        k.blob([(hx - .052, cy + .163), (hx, cy + .158), (hx + .052, cy + .163), (hx, cy + .163 + b + .024)], "#F3E4DA", .004, .006, .2)
    else:
        k.blob([(hx - .062, cy + .160), (hx - .02, cy + .152), (hx, cy + .157), (hx + .02, cy + .152), (hx + .062, cy + .160), (hx, cy + .172 + b + .012)], lip, .014, .014, .5)
        k.tube([(hx - .056, cy + .162), (hx, cy + .163 + b * .5), (hx + .056, cy + .162)], .0026, "#5A2020", .3, .1)
    # pelo de delante
    if kind == "larga":
        k.blob([(.505, .185), (.34, .22), (.27, .36), (.255, .56), (.262, .74), (.30, .70), (.31, .52), (.345, .40), (.46, .315), (.60, .345), (.685, .44), (.70, .60), (.705, .74), (.745, .74), (.745, .54),
                (.725, .34), (.65, .22)], hair, .06, .05, .35)
        for i in range(9):
            t = i / 8
            k.tube([(.50 + .01 * t, .20), (.36 - .03 * t + .05, .27 + .05 * t), (.277 + .022 * t, .42 + .06 * t), (.268 + .02 * t, .66)], .0022, hair, .9, .4)
            k.tube([(.52, .20), (.64 + .03 * t, .27 + .04 * t), (.712 - .012 * t + .01, .43 + .05 * t), (.725 - .008 * t, .68)], .0022, hair, .9, .4)
    elif kind == "rizos":
        r = np.random.default_rng(9)
        for _ in range(60):
            a = r.uniform(np.pi * 1.02, np.pi * 1.98)
            q = r.uniform(.82, 1.12)
            k.egg(cx + np.cos(a) * .215 * q, .435 + np.sin(a) * .215 * q, .036, .036, hair, .9, 0, .3)
    elif kind in ("mono", "corta"):
        lift = .0 if kind == "mono" else .012
        k.blob([(.287, .52), (.275, .38), (.33, .25), (.50, .198 - lift), (.67, .25), (.725, .38), (.713, .52), (.69, .43), (.64, .355), (.52 - .06, .325), (.36, .355), (.31, .43)], hair, .05, .05, .32)
        for i in range(11):
            t = (i - 5) / 5
            k.tube([(.50 + t * .03, .205 - lift), (.50 + t * .15, .25 + abs(t) * .01), (.49 + t * .20, .325 + abs(t) * .10)], .0022, hair, .9, .35)
    if glasses:
        for s in (1, -1):
            k.ring(hx + s * .089, cy + .002, .064, .0075, glasses, .9, .8)
        k.tube([(hx - .026, cy - .008), (hx, cy - .016), (hx + .026, cy - .008)], .0065, glasses, .9, .8)
    if kind in ("larga", "mono", "rizos"):
        for s in (1, -1):
            k.egg(cx + s * .212, cy + .098, .015, .015, "#E9B44C", .9, 0, 1.0)
    out = k.shot(shadow=.5)
    return np.dstack([out, (np.clip(cv2.GaussianBlur(k.z, (0, 0), .8) * w * 1.2 - .6, 0, 1) * 255).astype(np.uint8)]) if cut else out


FACES = {
    "retrato1": dict(bg="#E9A08A", skin="#D99A78", hair="#3B1F1B", top="#F4E6D2", lip="#B23A48", kind="larga", smile=.3, dress="alto"),
    "retrato2": dict(bg="#2F6F73", skin="#8A563B", hair="#1E1513", top="#F2B84B", lip="#8E2F3C", kind="rizos", smile=.9, turn=.2),
    "retrato3": dict(bg="#C9D3C0", skin="#E2AE8C", hair="#6B4A34", top="#31405F", lip="barba", kind="corta", smile=.8, dress="camisa", turn=-.2),
    "retrato4": dict(bg="#5B4B8A", skin="#EDBE9E", hair="#C9702F", top="#F7F1E6", lip="#C8505A", kind="mono", smile=.4, glasses="#1D1B2A", dress="alto"),
    "retrato5": dict(bg="#D9C7A8", skin="#6E4530", hair="#1E1513", top="#A33B2E", lip="barba", kind="calvo", smile=.4, glasses="#2A2A2A", dress="alto"),
    "retrato6": dict(bg="#F1D9D5", skin="#C78A64", hair="#241716", top="#3F6B57", lip="#A9414B", kind="mono", smile=.9, dress="camisa", turn=.15),
}


# ------------------------------------------------------------------ comida, desde arriba
def leaf(k, x, y, a, n, color, up=.02):
    ca, sa = np.cos(np.radians(a)), np.sin(np.radians(a))
    pts = [(0, 0), (.3, -.24), (.7, -.20), (1, 0), (.7, .20), (.3, .24)]
    k.blob([(x + (u * ca - v * sa) * n, y + (u * sa + v * ca) * n) for u, v in pts], color, up, .012, .3)
    k.tube([(x, y), (x + ca * n * .9, y + sa * n * .9)], .0016, color, .8, .1)


def pizza(w=1300, h=1300):
    k, r = Clay(w, h, "#C98B5A", 2), np.random.default_rng(3)
    for i in range(6):
        k.tube([(-.1, i / 5), (1.1, i / 5 + .004)], .0022, "#7A4A2A", .1, 0)
    k.disc(.5, .5, .455, "#E9E2D4", .014, .3)
    k.egg(.5, .5, .42, .42, "#D9964A", .10, 0, .08, 2, True, 6)
    k.rough((np.hypot(k.x - .5, k.y - .5) < .42).astype(np.float32), .0035, 34)
    k.disc(.5, .5, .362, "#C23B22", .001, .25, .03)
    r1 = np.hypot(k.x - .5, k.y - .5)
    n = k.rough((r1 < .35).astype(np.float32), .002, 44, 7)
    cheese = np.clip((n + .75) * 3, 0, 1) * np.clip((.352 - r1) * 60, 0, 1)
    k.put(cheese, .006 * cheese, "#F6D486", .35)
    for a, q in ((20, .2), (95, .26), (160, .15), (215, .27), (285, .2), (340, .29), (55, .31), (130, .30), (250, .07)):
        x, y = .5 + np.cos(np.radians(a)) * q, .5 + np.sin(np.radians(a)) * q
        k.disc(x, y, .046, "#D9402B", .010, .7, .02)
        k.disc(x, y, .034, "#E8674A", -.002, .5, .02)
    for a, q in ((0, .30), (70, .13), (120, .21), (190, .22), (235, .18), (310, .31), (315, .11)):
        leaf(k, .5 + np.cos(np.radians(a)) * q, .5 + np.sin(np.radians(a)) * q, r.uniform(0, 360), .082, "#3F7D3A", .018)
    return k.shot(reach=.05)


def bowl(w=1300, h=1300):
    k, r = Clay(w, h, "#2E5E5A", 4), np.random.default_rng(8)
    k.disc(.5, .5, .43, "#F3EBDD", .05, .6, .05)
    k.disc(.5, .5, .385, "#E7DCC8", -.02, .4, .03)
    k.disc(.5, .5, .372, "#C98A3C", .004, .9, .02)
    for i in range(46):                                                                      # fideos
        a, q = r.uniform(0, 360), r.uniform(.05, .24)
        cx, cy = .44 + .13 * np.cos(i), .55 + .12 * np.sin(i * 1.7)
        k.tube([(cx + q * np.cos(np.radians(a + t)) * .7, cy + q * np.sin(np.radians(a + t)) * .5) for t in (0, 40, 80, 120, 160)], .0072, "#F3D79A", .9, .35)
    for x, y, a in ((.64, .36, 10), (.72, .50, -14)):                                        # huevo
        k.egg(x, y, .092, .074, "#FFFDF6", .35, a, .5)
        k.egg(x, y, .046, .044, "#F2951F", .3, a, .9)
    for i in range(8):
        k.disc(.29 + .024 * (i % 4) + r.uniform(-.02, .02), .34 + .045 * (i // 4) + r.uniform(-.02, .02), .024, "#6BA539", .008, .3)
        k.disc(.29 + .024 * (i % 4), .34 + .045 * (i // 4), .010, "#DDEDB5", .001, .2)
    for i in range(5):
        k.blob([(.52 + i * .035, .69 + i * .004), (.66 + i * .035, .62), (.69 + i * .035, .66), (.56 + i * .035, .75)], ["#B5563A", "#C96A48"][i % 2], .014, .02, .3)
    k.blob([(.20, .52), (.31, .44), (.36, .62), (.25, .71)], "#22382C", .012, .008, .5)
    for i in range(60):
        a, q = r.uniform(0, 6.28), r.uniform(0, .34)
        k.egg(.5 + np.cos(a) * q, .5 + np.sin(a) * q, .0055, .0036, "#FFF3D0", .8, r.uniform(0, 180), .3)
    k.tube([(.90, .06), (.70, 1.0)], .010, "#B23A2E", 1.6, .5)
    k.tube([(.965, .08), (.78, 1.0)], .010, "#B23A2E", 1.6, .5)
    return k.shot(reach=.06)


def breakfast(w=1300, h=1300):
    k, r = Clay(w, h, "#F2C9B8", 6), np.random.default_rng(2)
    k.disc(.66, .33, .235, "#FFFFFF", .014, .5, .03)
    k.disc(.66, .33, .150, "#FFFFFF", .055, .6, .03)
    k.disc(.66, .33, .128, "#6B3B20", -.012, .7, .01)
    for q, c in ((.104, "#C98F5E"), (.078, "#F6E3C8"), (.052, "#B87A48"), (.030, "#F6E3C8")):
        k.disc(.66, .33 + (.104 - q) * .4, q, c, .0002, .4, .01)
    k.tube([(.79, .40), (.885, .455), (.86, .52), (.755, .455)], .017, "#FFFFFF", 1.2, .6)
    k.disc(.33, .68, .285, "#4C7A74", .016, .6, .03)
    k.disc(.33, .68, .225, "#5B8C85", -.005, .6, .02)
    for i in range(9):                                                                       # cruasán
        t = i / 8 * np.pi * 1.05 - .06
        q = .30 + .70 * np.sin(np.clip(i / 8, .0, 1) * np.pi)
        k.egg(.33 - np.cos(t) * .150, .745 - np.sin(t) * .135, .040 + .022 * q, .040 + .062 * q, ["#C9772F", "#D98B3E"][i % 2], .62, np.degrees(t) - 90, .35)
    for x, y in ((.80, .74), (.87, .82), (.76, .84), (.85, .68)):
        k.egg(x, y, .036, .046, "#D42A3C", .8, r.uniform(-60, 60), .7, 2, True, 2.2, .35)
        for _ in range(16):
            k.egg(x + r.normal(0, .014), y + r.normal(0, .017), .0024, .0034, "#F7D27A", .5)
        leaf(k, x, y - .036, -140, .034, "#4E8F3C", .008)
        leaf(k, x, y - .036, -40, .034, "#4E8F3C", .008)
    k.tube([(.14, .10), (.30, .36)], .010, "#D9DCE0", 1.0, 1.0)
    k.egg(.12, .068, .030, .046, "#D9DCE0", .3, -32, 1.0)
    return k.shot(reach=.05)


def salad(w=1300, h=1300):
    k, r = Clay(w, h, "#F1EDE2", 7), np.random.default_rng(12)
    k.disc(.5, .5, .44, "#D9704A", .02, .4, .03)
    k.disc(.5, .5, .37, "#E58A66", -.008, .4, .02)
    for i in range(70):
        a, q = r.uniform(0, 360), r.uniform(0, 1) ** .6 * .26
        leaf(k, .5 + np.cos(np.radians(a)) * q, .5 + np.sin(np.radians(a)) * q, a + r.uniform(-50, 50), r.uniform(.09, .14), ["#4E8F3C", "#79B24A", "#2F6B3A", "#A5CC62"][i % 4], .02)
    for i in range(9):
        a, q = r.uniform(0, 6.28), r.uniform(.05, .28)
        x, y = .5 + np.cos(a) * q, .5 + np.sin(a) * q
        k.egg(x, y, .043, .043, "#D8301F", .7, 0, .8)
    for i in range(8):
        a, q = r.uniform(0, 6.28), r.uniform(.05, .28)
        x, y, t = .5 + np.cos(a) * q, .5 + np.sin(a) * q, r.uniform(0, 90)
        c, s = np.cos(np.radians(t)) * .035, np.sin(np.radians(t)) * .035
        k.blob([(x - c - s, y - s + c), (x + c - s, y + s + c), (x + c + s, y + s - c), (x - c + s, y - s - c)], "#FFFDF4", .03, .010, .15)
    for i in range(10):
        a, q = r.uniform(0, 6.28), r.uniform(0, .29)
        k.ring(.5 + np.cos(a) * q, .5 + np.sin(a) * q, .017, .009, "#2C2030", 1.0, .8)
    return k.shot(reach=.05)


# ------------------------------------------------------------------ producto: perfiles que giran, en su plató
def studio(w, h, wall, floor, line=.72):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    y, x = yy / h, xx / w
    t = np.clip((y - line + .05) / .10, 0, 1)
    t = (t * t * (3 - 2 * t))[..., None]
    img = rgb(wall) * (1 - t) + rgb(floor) * t
    glow = np.exp(-(((x - .40) / .42) ** 2 + ((y - .36) / .40) ** 2))
    return img * (.66 + .52 * glow)[..., None]


def turned(img, cx, base, height, profile, color, gloss=.6, glass=0.0, bands=(), shade=(.9, 1.0)):
    """Un cuerpo de revolución de pie en `base`. `profile` = [(alto 0..1, radio)] en fracción de `height`; `bands` = [(de, a, color, brillo)]."""
    h, w = img.shape[:2]
    H, cxp, by = height * h, cx * w, base * h
    p = np.array(profile, float)
    y0, y1 = int(by - H), int(by)
    v = np.linspace(1, 0, y1 - y0)
    r = np.interp(v, p[:, 0], p[:, 1]) * H
    r = cv2.GaussianBlur(r.astype(np.float32)[:, None], (1, 0), sigmaX=1e-3, sigmaY=max(H / 260, .8))[:, 0] if len(r) else r
    # sombra en el suelo
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    foot = r[-3] if len(r) > 3 else 10
    for sx, sy, q, off in ((1.10, .16, .62, .0), (2.6, .34, .30, 1.25)):
        d = ((xx - cxp - off * foot) / (foot * sx)) ** 2 + ((yy - by + foot * .02) / (foot * sy)) ** 2
        img *= (1 - q * np.exp(-d * 1.5) * (yy > by - foot * sy * 1.6))[..., None]
    slope = np.gradient(r)
    col = np.repeat(rgb(color)[None], len(v), 0)
    gl = np.full(len(v), gloss)
    for a, b, c, g in bands:
        m = (v >= a) & (v <= b)
        col[m], gl[m] = rgb(c), g
    X = (np.arange(w)[None] - cxp)
    rr = np.maximum(r, .5)[:, None]
    u = X / rr
    a = np.clip((rr - np.abs(X)) + .5, 0, 1)
    nx = np.clip(u, -1, 1)
    nz = np.sqrt(np.clip(1 - nx * nx, 0, 1))
    ny = (slope[:, None]) * 1.0
    q = np.sqrt(1 + ny * ny)
    nx, nz, ny = nx / q, nz / q, ny / q * -1
    diff = np.clip(nx * -.62 + ny * .38 + nz * .66, 0, 1)
    back = np.clip(nx * .9, 0, 1) ** 3 * .30
    ang = np.degrees(np.arctan2(nx, np.maximum(nz, 1e-3)))
    box = np.exp(-((ang + 38) / 9) ** 4) * 1.0 + np.exp(-((ang - 52) / 5) ** 4) * .45 + np.exp(-((ang + 74) / 4) ** 2) * .35      # ventanas de luz
    top = np.clip(ny * 1.2, 0, 1) ** 2 * .5
    c = col[:, None] * (diff * .95 + .22 + back)[..., None]
    if glass:
        core = np.clip(nz, 0, 1)[..., None]
        c = c * (.35 + .65 * core) + col[:, None] * glass * np.clip(nx * .7 + .5, 0, 1)[..., None] * core * .7
    c = c + ((box + top) * gl[:, None] * .62)[..., None]
    s = slice(max(y0, 0), min(y1, h))
    o = s.start - y0
    al = a[o:o + s.stop - s.start][..., None]
    img[s] = img[s] * (1 - al) + c[o:o + s.stop - s.start] * al
    return img


def block(img, cx, base, wd, ht, color, side=.10):
    """Un pedestal cilíndrico bajo."""
    h, w = img.shape[:2]
    return turned(img, cx, base, ht, [(0, wd * w / (ht * h)), (.97, wd * w / (ht * h)), (1, wd * w / (ht * h) * .985)], color, .10)


def lid_top(img, cx, y, rx, ry, color):
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx - cx * w) / (rx * w), (yy - y * h) / (ry * h))
    a = np.clip((1 - d) * rx * w * .5 + .5, 0, 1)[..., None]
    g = (1.05 - .25 * (xx / w - cx + rx) / (2 * rx))[..., None]
    img[:] = img * (1 - a) + rgb(color) * g * a


def done(img, seed=1):
    img = img + np.random.default_rng(seed).normal(0, .006, img.shape[:2] + (1,)) * np.sqrt(np.clip(img, .02, 1))
    img = np.clip(img, 0, None)
    img = img / (1 + img * .22) * 1.14
    return (np.clip(img, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)


SERUM = [(0, .125), (.02, .148), (.52, .148), (.585, .135), (.62, .062), (.66, .060), (.665, .078), (.80, .078), (.81, .058), (.86, .062), (.97, .050), (1, .020)]
TALL = [(0, .085), (.015, .098), (.60, .098), (.70, .080), (.78, .036), (.90, .034), (.905, .042), (.985, .042), (1, .038)]
JAR = [(0, .60), (.04, .66), (.62, .66), (.66, .60), (.67, .69), (.97, .69), (1, .67)]
CANDLE = [(0, .36), (.03, .39), (.97, .39), (1, .385)]


def product(which):
    W, H = 1200, 1500
    if which == "serum":
        im = studio(W, H, "#E7B8A2", "#DFA68D")
        block(im, .5, .90, .30, .13, "#F0CDBB")
        lid_top(im, .5, .772, .30, .026, "#F4D8C9")
        turned(im, .5, .785, .56, SERUM, "#A8521F", .9, .8, [(.63, .81, "#191514", .7), (.81, 1, "#2B2422", .5), (.10, .46, "#F8F1E6", .12)])
    elif which == "vela":
        im = studio(W, H, "#8FA58F", "#7E957F")
        turned(im, .46, .84, .36, CANDLE, "#F6EFDF", .30, 0, [(.18, .68, "#2F4A3A", .1)])
        lid_top(im, .46, .481, .173, .018, "#EADFC6")
        turned(im, .46, .478, .035, [(0, .03), (1, .03)], "#2A2320", 0)
        turned(im, .46, .452, .06, [(0, .02), (.25, .20), (.55, .14), (1, .0)], "#FFF0B0", 4)
        turned(im, .77, .88, .11, JAR, "#D9C9A6", .5, 0, [(.67, 1, "#B88746", 1.0)])
    elif which == "trio":
        im = studio(W, H, "#6E63B5", "#5D53A3")
        turned(im, .26, .80, .50, TALL, "#F3C13A", .8, 0, [(.79, 1, "#FBF7EE", .5), (.20, .50, "#FBF7EE", .1)])
        turned(im, .78, .82, .40, SERUM, "#EF6F5E", .8, 0, [(.63, 1, "#FBF7EE", .5)])
        turned(im, .52, .87, .17, JAR, "#8FD3C4", .7, 0, [(.67, 1, "#FBF7EE", .6)])
    elif which == "botella":
        im = studio(W, H, "#DAD3C4", "#CFC6B4")
        turned(im, .5, .88, .74, TALL, "#1F3B2C", 1.0, .5, [(.78, .985, "#B23A2E", .5), (.20, .50, "#F6EFDF", .08)])
    elif which == "taza":
        im = studio(W, H, "#F0B64A", "#E6A535")
        turned(im, .5, .84, .30, [(0, .30), (.03, .40), (.97, .43), (1, .425)], "#2E4A7D", .75, 0, [(0, .20, "#E9DFC9", .2)])
        lid_top(im, .5, .5445, .160, .020, "#3A2117")
    return done(im)


CUT = {n: dict(FACES["retrato" + n[-1]], cut=True) for n in ("busto2", "busto4", "busto6")}
FACES |= CUT
ALL = {**{n: (lambda n=n: face(**FACES[n])) for n in FACES}, "pizza": pizza, "ramen": bowl, "desayuno": breakfast, "ensalada": salad,
       **{n: (lambda n=n: product(n)) for n in ("serum", "vela", "trio", "botella", "taza")}}


def main(only="", out=OUT):
    os.makedirs(out, exist_ok=True)
    if not only:                                                                             # todas: cada una en su proceso, de cuatro en cuatro
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(4) as ex:
            return list(ex.map(main, ALL, [out] * len(ALL)))
    for n, fn in ALL.items():
        if n == only:
            im = fn()
            k = 1000 / im.shape[1]
            im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            if im.shape[2] == 4:                                                             # recortada: pocos colores, para que pese poco
                from PIL import Image
                Image.fromarray(cv2.resize(im, None, fx=.86, fy=.86, interpolation=cv2.INTER_AREA)).quantize(192, Image.Quantize.FASTOCTREE).save(os.path.join(out, n + ".png"), optimize=True)
                continue
            cv2.imencode(".jpg", im[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tofile(os.path.join(out, n + ".jpg"))
            print(n, im.shape)


if __name__ == "__main__":
    main(*sys.argv[1:3])
