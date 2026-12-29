"""Fotos de ejemplo de casas para las plantillas de GRAPHICS (tanda 3): salón, cocina, dormitorio, baño, fachada y estudio vacío.
Ninguna existe: son cajas, bolas y cilindros con luz calculada aquí, rayo a rayo.

    python tools/plantillas_casas.py [cual]          # por defecto, todas a assets/graphics/plantillas/ejemplos
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "graphics", "plantillas", "ejemplos")
F = np.float32
BLOCK = 16384


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], F) / 255


class Scene:
    """Piezas en metros: x a la derecha, y arriba, z hacia el fondo."""

    def __init__(self, sky="#BFDDF2", sun=(-.5, .75, -.45), sun_c=(5.2, 4.7, 3.9), sky_k=1.5):
        self.p, self.sky, self.sun_c, self.sky_k = [], rgb(sky) ** 2.2, np.array(sun_c, F), sky_k
        s = np.array(sun, F)
        self.sun = s / np.linalg.norm(s)

    def box(self, x, y, z, w, h, d, c, tex="", c2="#000000", glow=0.0):
        self.p.append(("b", np.array([x, y, z], F), np.array([x + w, y + h, z + d], F), rgb(c) ** 2.2, tex, rgb(c2) ** 2.2, glow))
        return self

    def ball(self, x, y, z, r, c, glow=0.0):
        self.p.append(("s", np.array([x, y, z], F), r, rgb(c) ** 2.2, "", None, glow))
        return self

    def tube(self, x, y, z, r, h, c, glow=0.0):
        self.p.append(("c", np.array([x, y, z], F), (r, h), rgb(c) ** 2.2, "", None, glow))
        return self

    def hit(self, o, d):
        """La primera pieza que toca cada rayo: distancia, número y lado. A trozos, que caben en la memoria rápida."""
        n = len(o)
        if n > BLOCK:
            return tuple(np.concatenate(x) for x in zip(*(self.hit(o[i:i + BLOCK], d[i:i + BLOCK]) for i in range(0, n, BLOCK))))
        best, who, axis = np.full(n, 1e9, F), np.full(n, -1, np.int16), np.zeros(n, np.int8)
        inv = 1 / np.where(np.abs(d) < 1e-7, 1e-7, d)
        for i, q in enumerate(self.p):
            if q[0] == "b":
                a, b = (q[1] - o) * inv, (q[2] - o) * inv
                lo, hi = np.minimum(a, b), np.maximum(a, b)
                t0, t1 = lo.max(1), hi.min(1)
                t = np.where(t0 > 1e-3, t0, t1)
                ok = (t1 > t0) & (t > 1e-3) & (t < best)
                ax = np.where(t0 > 1e-3, lo.argmax(1), hi.argmin(1))
            elif q[0] == "s":
                e = o - q[1]
                b, c = (e * d).sum(1), (e * e).sum(1) - q[2] ** 2
                k = b * b - c
                t = -b - np.sqrt(np.maximum(k, 0))
                ok, ax = (k > 0) & (t > 1e-3) & (t < best), 3
            else:
                r, h = q[2]
                e = o - q[1]
                A = d[:, 0] ** 2 + d[:, 2] ** 2 + 1e-9
                B, C = e[:, 0] * d[:, 0] + e[:, 2] * d[:, 2], e[:, 0] ** 2 + e[:, 2] ** 2 - r * r
                k = B * B - A * C
                t = (-B - np.sqrt(np.maximum(k, 0))) / A
                y = e[:, 1] + t * d[:, 1]
                side = (k > 0) & (t > 1e-3) & (y > 0) & (y < h)
                tc = (h - e[:, 1]) * inv[:, 1]
                top = (tc > 1e-3) & ((e[:, 0] + tc * d[:, 0]) ** 2 + (e[:, 2] + tc * d[:, 2]) ** 2 < r * r)
                t = np.where(top & (~side | (tc < t)), tc, t)
                ok, ax = (side | top) & (t < best), np.where(top & (t == tc), 1, 4)
            best = np.where(ok, t, best)
            who = np.where(ok, i, who).astype(np.int16)
            axis = np.where(ok, ax, axis).astype(np.int8)
        return best, who, axis

    def look(self, o, d):
        """Punto, normal, color y luz propia de lo que ve cada rayo."""
        t, who, ax = self.hit(o, d)
        p, n, c, g = o + d * np.minimum(t, 1e5)[:, None], np.zeros_like(o), np.zeros_like(o), np.zeros_like(o)
        for i, q in enumerate(self.p):
            m = who == i
            if not m.any():
                continue
            pm, col = p[m], np.repeat(q[3][None], int(m.sum()), 0)
            if q[0] == "b":
                nm = np.zeros_like(pm)
                k = ax[m].astype(int)
                nm[np.arange(len(k)), k] = -np.sign(d[m][np.arange(len(k)), k])
                u, v = (np.where(k == 0, pm[:, 2], pm[:, 0]), np.where(k == 1, pm[:, 2], pm[:, 1]))
                if q[4] == "tablas":                                                          # suelo de madera
                    row = np.floor(pm[:, 0] / .16)
                    shade = .82 + .3 * np.modf(np.abs(np.sin(row * 12.99 + np.floor(pm[:, 2] / 1.3 + row * .37) * 78.2)) * 437.5)[0]
                    line = (np.mod(pm[:, 0], .16) < .006) | (np.mod(pm[:, 2] / 1.3 + row * .37, 1) < .005)
                    col = col * (shade * np.where(line, .45, 1))[:, None]
                elif q[4] == "azulejos":
                    col = np.where(((np.mod(u + (np.floor(v / .1) % 2) * .1, .2) < .006) | (np.mod(v, .1) < .006))[:, None], q[5], col)
                elif q[4] == "rayas":
                    col = np.where((np.mod(u, .24) < .12)[:, None], q[5], col)
                elif q[4] == "tapa":                                                          # cuadro: dos manchas
                    f = (u - q[1][0]) / max(q[2][0] - q[1][0], 1e-3), (v - q[1][1]) / max(q[2][1] - q[1][1], 1e-3)
                    col = np.where((((f[0] - .5) ** 2 + (f[1] - .62) ** 2 < .05) | (f[1] < .3 + .1 * np.sin(f[0] * 6)))[:, None], q[5], col)
            elif q[0] == "s":
                nm = (pm - q[1]) / q[2]
            else:
                nm = pm - q[1]
                nm[:, 1] = 0
                nm /= np.linalg.norm(nm, axis=1, keepdims=True) + 1e-9
                nm[ax[m] == 1] = (0, 1, 0)
            n[m], c[m], g[m] = nm, col, col * q[6]
        return p, n, c, g, t, who

    def light(self, p, n, who, r, bounces=2):
        """Luz que llega a cada punto: la del sol (limpia) y, aparte, la del cielo y lo que rebota (con grano)."""
        first, out, amount = np.zeros_like(p), np.zeros_like(p), np.ones_like(p)
        live = who >= 0
        for b in range(bounces + 1):
            s = self.sun + r.normal(0, .025, p.shape).astype(F)
            cos = np.maximum((n * s).sum(1), 0) * live
            see = np.zeros(len(p), bool)
            k = cos > 0
            if k.any():
                see[k] = self.hit(p[k] + n[k] * .002, s[k])[1] < 0
            out += amount * (cos * see)[:, None] * self.sun_c
            if b == 0:
                first, out = out, np.zeros_like(out)
                if not bounces:
                    break
            v = r.normal(size=p.shape).astype(F)
            d = n + v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)
            d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
            q, m, c, g, _t, w = self.look(p + n * .002, d)
            out += amount * (np.where((w < 0)[:, None], self.sky * self.sky_k, g) * live[:, None])
            amount = amount * c * live[:, None]
            p, n, live = q, m, live & (w >= 0)
        return first, np.minimum(out, 6)

    def shoot(self, eye, to, fov, w=720, h=900, spp=8, seed=3, gain=1.0):
        r = np.random.default_rng(seed)
        eye, to = np.array(eye, F), np.array(to, F)
        f = to - eye
        f /= np.linalg.norm(f)
        right = np.cross((0, 1, 0), f).astype(F)
        right /= np.linalg.norm(right)
        up = np.cross(f, right)
        k = np.tan(np.radians(fov / 2))

        def rays(jx, jy):
            y, x = np.mgrid[0:h, 0:w].astype(F)
            u, v = ((x + jx) / w * 2 - 1) * k * w / h, (1 - (y + jy) / h * 2) * k
            d = f + u.reshape(-1, 1) * right + v.reshape(-1, 1) * up
            return np.repeat(eye[None], w * h, 0), (d / np.linalg.norm(d, axis=1, keepdims=True)).astype(F)
        o, d = rays(.5, .5)
        p, n, c, g, t, who = self.look(o, d)
        n3, p3, w3 = n.reshape(h, w, 3), p.reshape(h, w, 3), who.reshape(h, w)
        sun = sum(self.light(p, n, who, r, 0)[0] for _ in range(12)).reshape(h, w, 3) / 12
        # lo que rebota es suave: a media resolución, y cada punto lo toma de sus vecinos de la misma pieza
        hn, hp, hw = (a[::2, ::2].copy() for a in (n3, p3, w3))
        soft = sum(self.light(hp.reshape(-1, 3), hn.reshape(-1, 3), hw.ravel(), r)[1] for _ in range(spp)).reshape(hp.shape) / spp
        soft = self.clean(soft, hn, hw)
        y, x = np.mgrid[0:h, 0:w]
        acc, tot = np.zeros((h, w, 3), F), np.full((h, w, 1), 1e-6, F)
        for dy, dx, q in ((0, 0, 1), (0, 1, .5), (1, 0, .5), (1, 1, .25), (0, -1, .2), (-1, 0, .2), (0, 2, .05), (2, 0, .05), (0, -2, .05), (-2, 0, .05)):
            a, b = np.clip(y // 2 + dy, 0, hw.shape[0] - 1), np.clip(x // 2 + dx, 0, hw.shape[1] - 1)
            if (dy, dx) in ((0, 1), (1, 0), (1, 1)):
                q = q * np.where((dy == 0) | (y % 2 == 1), 1, .02) * np.where((dx == 0) | (x % 2 == 1), 1, .02)
            q = (q * np.where((hw[a, b] == w3) & ((hn[a, b] * n3).sum(2) > .8), 1, 1e-4))[..., None].astype(F)
            acc += soft[a, b] * q
            tot += q
        lum = self.clean(sun, n3, w3, (1,), .5) + acc / tot
        # los bordes, con cuatro miradas por punto y la luz ya limpia
        img = np.zeros((h * w, 3), F)
        for jx, jy in ((.2, .35), (.7, .15), (.35, .8), (.85, .65)):
            o, d = rays(jx, jy)
            _p, n2, c2, g2, _t, w2 = self.look(o, d)
            L = lum.reshape(-1, 3)
            bad = np.nonzero((w2 != who) & (w2 >= 0))[0]
            if len(bad):                                                                    # un vecino de la misma pieza
                L = L.copy()
                for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
                    j = np.clip(bad // w + dy, 0, h - 1) * w + np.clip(bad % w + dx, 0, w - 1)
                    ok = who[j] == w2[bad]
                    L[bad[ok]] = lum.reshape(-1, 3)[j[ok]]
            img += np.where((w2 < 0)[:, None], self.sky * 1.5, c2 * L + g2) / 4
        img = img.reshape(h, w, 3) * gain
        img = img * (2.51 * img + .03) / (img * (2.43 * img + .59) + .14)                        # curva de película
        img = np.clip(img, 0, 1) ** (1 / 2.2)
        img += r.normal(0, .006, (h, w, 1))
        return (np.clip(img, 0, 1) * 255 + .5).astype(np.uint8)

    @staticmethod
    def clean(L, n, who, steps=(1, 2, 4, 8, 16), tol=99.0):
        """Quita el grano de la luz sin cruzar de una pieza ni de una cara a otra, y cada vez menos de una sombra a otra."""
        size, box = (L.shape[1], L.shape[0]), {"flags": cv2.INTER_NEAREST, "borderMode": cv2.BORDER_REPLICATE}
        who = who.astype(F)
        for i, step in enumerate(steps):
            acc, tot, base = L.copy(), np.ones(L.shape[:2], F), cv2.GaussianBlur(L.mean(2), (0, 0), 2.5)
            for dy in (-2, -1, 0, 1, 2):
                for dx in (-2, -1, 0, 1, 2):
                    if not (dx or dy):
                        continue
                    M = np.array([[1, 0, dx * step], [0, 1, dy * step]], F)
                    k = (cv2.warpAffine(who, M, size, **box) == who) & ((cv2.warpAffine(n, M, size, **box) * n).sum(2) > .85)
                    k = k * np.exp(-(dx * dx + dy * dy) / 3.0)
                    if i or tol < 9:
                        k = k * np.exp(-((cv2.warpAffine(base, M, size, **box) - base) / (min(tol, .5) * (.12 + base))) ** 2)
                    k = k.astype(F)
                    acc += cv2.warpAffine(L, M, size, **box) * k[..., None]
                    tot += k
            L = acc / tot[..., None]
        return L


def room(wall, floor, w=5.0, h=2.9, d=4.6, tex="tablas", win=True, back=None, **k):
    """Cuarto abierto por el lado de la cámara, con un ventanal a la izquierda."""
    s = Scene(**k)
    s.box(-.2, -.2, -3, w + .4, .2, d + 3.2, floor, tex).box(-.2, h, -.6, w + .4, .2, d + .8, "#FFFFFF")
    s.box(-.2, 0, d, w + .4, h, .2, back or wall).box(w, 0, -3, .2, h, d + 3, wall)
    if win:
        s.box(-.2, 0, -3, .2, .35, d + 3, wall).box(-.2, 2.45, -3, .2, h - 2.45, d + 3, wall).box(-.2, 0, d - .7, .2, h, .7, wall)
        for z in (.2, 1.5, 2.8):
            s.box(-.14, .35, z, .08, 2.1, .06, "#F7F7F4")
        s.box(-.14, 1.65, -3, .08, .05, d + 2.4, "#F7F7F4")
    else:
        s.box(-.2, 0, -3, .2, h, d + 3, wall)
    s.box(0, 0, d - .02, w, .1, .02, "#FFFFFF").box(w - .02, 0, -3, .02, .1, d + 3, "#FFFFFF")
    return s


def plant(s, x, z, k=1.0, pot="#F2EDE4", leaf="#3F6B45", y=0.0):
    s.tube(x, y, z, .17 * k, .34 * k, pot).tube(x, y + .3 * k, z, .02 * k, .6 * k, "#6B4A2C")
    r = np.random.default_rng(int(x * 100 + z * 7))
    for i in range(16):
        a, e = r.uniform(0, 6.3), r.uniform(.1, .32) * k
        s.ball(x + np.cos(a) * e, y + (.75 + r.uniform(-.2, .45)) * k, z + np.sin(a) * e, r.uniform(.08, .15) * k, leaf)
    return s


def sofa(s, x, z, w, c, c2, legs="#5A3A22"):
    for i in (x + .08, x + w - .14):
        s.box(i, 0, z + .08, .06, .16, .06, legs).box(i, 0, z + .74, .06, .16, .06, legs)
    s.box(x, .15, z, w, .24, .9, c).box(x, .15, z + .66, w, .66, .24, c)
    s.box(x, .15, z, .2, .46, .9, c).box(x + w - .2, .15, z, .2, .46, .9, c)
    n = 2 if w < 2.1 else 3
    for i in range(n):
        q = (w - .44) / n
        s.box(x + .22 + i * q + .01, .39, z - .02, q - .02, .15, .68, c)
    return s.box(x + .3, .54, z + .42, .42, .4, .16, c2)


def salon():
    s = room("#E9E0D2", "#B98A5A", back="#C9705A", sky="#D6E8F5", sun=(-.72, .5, -.35))
    sofa(s, 1.35, 3.45, 2.5, "#F1EBDF", "#E0A53A")
    s.box(1.0, 0, 1.75, 3.2, .015, 2.2, "#F6EFE2", "rayas", "#E3CDB0")
    s.tube(2.55, 0, 2.55, .05, .34, "#3B2A1E").tube(2.55, .34, 2.55, .48, .04, "#6B4529")
    s.tube(2.42, .38, 2.5, .07, .16, "#2F5D62").ball(2.75, .43, 2.65, .06, "#E0A53A")
    s.box(1.75, 1.45, 4.55, .72, .92, .04, "#2B211B").box(1.79, 1.49, 4.54, .64, .84, .02, "#F6EBDC", "tapa", "#2F5D62")
    s.box(2.65, 1.6, 4.55, .58, .7, .04, "#2B211B").box(2.69, 1.64, 4.54, .5, .62, .02, "#F2C14E", "tapa", "#C9705A")
    s.tube(4.45, 0, 3.9, .16, .03, "#2B211B").tube(4.45, 0, 3.9, .015, 1.5, "#2B211B").tube(4.45, 1.45, 3.9, .2, .3, "#FFE9C2", 1.6)
    plant(s, .55, 3.7, 1.25)
    return s.shoot((2.6, 1.42, -3.2), (2.5, 1.12, 4), 34, gain=.8)


def cocina():
    s = room("#EFEDE6", "#D9D3C7", tex="", back="#DDE6DD", sky="#DCEBF5", sun=(-.7, .55, -.4))
    s.box(.7, .95, 4.56, 4.3, .75, .04, "#FFFFFF", "azulejos", "#C8D3CB")
    for i in range(6):
        s.box(.72 + i * .71, .1, 3.98, .69, .78, .6, "#2F5B4C").box(.98 + i * .71, .78, 3.955, .18, .02, .03, "#D9A441")
    s.box(.68, 0, 4.05, 4.4, .1, .5, "#22332C").box(.66, .88, 3.94, 4.4, .05, .66, "#F4F0E6")
    s.box(1.5, 1.72, 4.25, 3.5, .05, .32, "#A8753F")
    for i, c in enumerate(("#F4F0E6", "#D9A441", "#C9705A", "#F4F0E6", "#2F5B4C", "#D9A441", "#F4F0E6")):
        s.tube(1.75 + i * .42, 1.77, 4.42, .09, .16 + .05 * (i % 3), c)
    s.tube(3.3, .93, 4.25, .13, .17, "#C9705A").tube(1.35, .93, 4.25, .07, .22, "#A8753F")
    s.box(1.15, 0, 1.75, 2.7, .86, .85, "#FFFFFF").box(1.05, .86, 1.65, 2.9, .06, 1.05, "#A8753F")
    for x in (1.7, 2.5, 3.3):
        s.tube(x, .6, 1.2, .18, .05, "#D9A441").tube(x, 0, 1.2, .03, .6, "#22332C").tube(x, 0, 1.2, .16, .02, "#22332C")
        s.tube(x, 1.95, 2.15, .008, 1, "#22332C").ball(x, 1.86, 2.15, .13, "#FFE9C2", 1.5)
    s.tube(2.15, .92, 2.1, .2, .06, "#F4F0E6")
    for a, b, c in ((2.08, 2.05, "#E8842A"), (2.23, 2.08, "#E8842A"), (2.15, 2.18, "#F2B33C"), (2.15, 2.1, "#E8842A")):
        s.ball(a, 1.02, b, .07, c)
    plant(s, 3.45, 2.15, .5, "#C9705A", y=.92)
    return s.shoot((2.55, 1.6, -3.2), (2.5, 1.12, 4), 34, gain=.72)


def dormitorio():
    s = room("#DDE3EA", "#C9A27A", back="#3F5673", sky="#E3EEF7", sun=(-.75, .45, -.35))
    s.box(1.2, 0, 4.42, 2.7, 1.15, .14, "#B7814E").box(1.4, .1, 2.2, 2.3, .28, 2.24, "#B7814E").box(1.42, .38, 2.2, 2.26, .24, 2.2, "#FFFFFF")
    s.box(1.36, .4, 2.12, 2.38, .28, 1.35, "#F3EEE6").box(1.35, .42, 2.1, 2.4, .28, .55, "#E2A24B")
    for x in (1.6, 2.6):
        s.box(x, .62, 3.95, .85, .4, .2, "#FFFFFF").box(x + .12, .62, 3.75, .6, .3, .16, "#8FB0C9")
    for x in (.62, 4.0):
        s.box(x, 0, 4.05, .48, .46, .42, "#B7814E").tube(x + .24, .46, 4.28, .06, .2, "#F3EEE6").tube(x + .24, .64, 4.28, .15, .22, "#FFE2B0", 2)
    s.box(1.0, 0, 1.3, 3.1, .02, 1.9, "#F6F1E8")
    s.box(1.95, 1.5, 4.55, 1.2, .82, .04, "#F3EEE6").box(2.0, 1.55, 4.54, 1.1, .72, .02, "#F6EBDC", "tapa", "#E2A24B")
    plant(s, 4.55, 3.2, 1.1, "#E2A24B")
    return s.shoot((2.55, 1.5, -3.2), (2.5, 1.05, 4), 33, gain=.8)


def vacio():
    s = room("#F1EEE8", "#C49A6C", back="#F1EEE8", sky="#D6E8F5", sun=(-.72, .5, -.35))
    s.box(3.3, 0, 4.57, .95, 2.15, .03, "#FFFFFF").box(3.36, .06, 4.55, .83, 2.03, .03, "#D8D2C6").ball(3.46, 1.02, 4.52, .035, "#C08A3A")
    s.box(1.0, 0, 3.6, .5, .4, .5, "#C99A63").box(1.62, 0, 3.75, .42, .32, .42, "#B98650").box(1.08, .4, 3.68, .38, .3, .38, "#D9AE78")
    return s.shoot((2.6, 1.42, -3.2), (2.5, 1.15, 4), 34, gain=.8)


def fachada():
    s = Scene("#8EC3EA", (-.55, .62, -.56), (4.6, 4.1, 3.4), 1.25)
    s.box(-40, -.2, -30, 80, .2, 80, "#7FA35B").box(2.6, -.19, -30, 2.2, .2, 32.6, "#D9D4CA")
    s.box(0, 0, 3, 8, 3, 6, "#F6F2EA").box(-1.2, 3, 2.2, 6.4, 2.9, 6.6, "#FFFFFF").box(-1.4, 5.9, 2.0, 6.8, .18, 7, "#3A3F47")
    s.box(5.2, 3, 2.8, 3.0, .16, 6.4, "#3A3F47").box(5.6, 0, 2.96, 2.4, 3, .1, "#A8713F")
    s.box(3.1, 0, 2.95, 1.1, 2.3, .1, "#D8604A").ball(4.0, 1.1, 2.9, .05, "#F2C14E").box(2.9, 2.6, 1.9, 1.5, .1, 1.1, "#3A3F47")
    for x, y, z, w, h in ((.4, .7, 2.96, 2.1, 1.7), (-.7, 3.6, 2.16, 2.3, 1.7), (2.3, 3.6, 2.16, 2.3, 1.7)):
        s.box(x - .08, y - .08, z - .03, w + .16, h + .16, .06, "#3A3F47").box(x, y, z - .06, w, h, .05, "#8FB4CC").box(x + w / 2 - .03, y, z - .09, .06, h, .05, "#3A3F47")
        s.box(x + .05, y + .05, z - .07, w * .3, h * .9, .02, "#F8E7C4")
    for i in range(3):
        s.box(2.9 - i * .15, 0, 2.6 - i * .35, 1.5 + i * .3, .36 - i * .12, .4, "#C9C3B7")
    for x, z, q in ((-3.2, 5.5, 1.9), (10.4, 6.5, 2.2), (9.4, 1.6, 1.1)):
        s.tube(x, 0, z, .14 * q, 2 * q, "#6B4A2C")
        r = np.random.default_rng(int(z * 10))
        for _ in range(14):
            v = r.normal(size=3)
            v = v / np.linalg.norm(v) * .6 * q
            s.ball(x + v[0], 2.5 * q + v[1] * .9, z + v[2], .55 * q, "#4F7F42")
    for x in (-1, -.3, .4, 1.1, 1.8, 5.4, 6.1, 6.8, 7.5):
        s.ball(x, .22, 2.1 if x < 3 else 2.4, .38, "#5C8C49")
    return s.shoot((-3.4, 1.7, -12.5), (3.4, 3.3, 4), 42, gain=.6)


ALL = {"salon": salon, "cocina": cocina, "dormitorio": dormitorio, "casa_vacia": vacio, "fachada": fachada}

if __name__ == "__main__":
    for name in sys.argv[1:] or ALL:
        path = os.path.join(OUT, name + ".jpg")
        cv2.imencode(".jpg", ALL[name]()[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tofile(path)
        print(path, os.path.getsize(path) // 1024, "KB")
