"""El contorno de una parte: anillos cerrados en mm (Y arriba), rellenos por la regla par-impar. Un agujero es otro anillo.

`Outline.nearest` da el punto del contorno más cercano a cada punto: primero por una imagen de distancias (rápido) y luego
exacto sobre los tramos de alrededor.
"""
from __future__ import annotations

import cv2
import numpy as np

RASTER = 1536                    # lado largo de la imagen de distancias
CORNER = 35.0                    # grados de giro a partir de los que un punto es una esquina


def clean(rings) -> list[np.ndarray]:
    """Anillos sin puntos repetidos ni los que no encierran nada."""
    out = []
    for r in rings:
        r = np.asarray(r, float).reshape(-1, 2)
        if not np.isfinite(r).all():
            raise ValueError("El contorno tiene puntos que no son números")
        if len(r) > 1:
            size = max(float(np.ptp(r, axis=0).max()), 1e-12)
            r = r[np.linalg.norm(r - np.roll(r, 1, axis=0), axis=1) > 1e-7 * size]
        if len(r) >= 3 and abs(ring_area(r)) > 1e-9:
            out.append(r)
    return out


def ring_area(r: np.ndarray) -> float:
    q = r - r[0]
    n = np.roll(q, -1, axis=0)
    return float(np.sum(q[:, 0] * n[:, 1] - n[:, 0] * q[:, 1]) / 2)


class Outline:
    def __init__(self, rings):
        self.rings = clean(rings)
        if not self.rings:
            raise ValueError("La parte no tiene ninguna zona rellena")
        self.a = np.vstack(self.rings)
        self.b = np.vstack([np.roll(r, -1, axis=0) for r in self.rings])
        base, prev, nxt = 0, [], []
        for r in self.rings:
            i = np.arange(len(r))
            prev.append(base + (i - 1) % len(r))
            nxt.append(base + (i + 1) % len(r))
            base += len(r)
        self.prev, self.next = np.concatenate(prev), np.concatenate(nxt)
        self.lo, self.hi = self.a.min(axis=0), self.a.max(axis=0)
        self._dt = None

    @property
    def size(self) -> float:
        return float((self.hi - self.lo).max())

    # ------------------------------------------------------------------ dentro o fuera
    def inside(self, p: np.ndarray) -> np.ndarray:
        """Par-impar exacto. Rápido si muchos puntos comparten altura (las filas de la red)."""
        p = np.asarray(p, float)
        ys, row = np.unique(p[:, 1], return_inverse=True)
        lo, hi = np.minimum(self.a[:, 1], self.b[:, 1]), np.maximum(self.a[:, 1], self.b[:, 1])
        i0, i1 = np.searchsorted(ys, lo, "left"), np.searchsorted(ys, hi, "left")
        cnt = i1 - i0
        seg = np.repeat(np.arange(len(lo)), cnt)
        r = np.arange(len(seg)) - np.repeat(np.cumsum(cnt) - cnt, cnt) + np.repeat(i0, cnt)
        a, b = self.a[seg], self.b[seg]
        x = a[:, 0] + (ys[r] - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
        order = np.lexsort((np.concatenate([np.zeros(len(x)), np.ones(len(p))]), np.concatenate([x, p[:, 0]]),
                            np.concatenate([r, row.reshape(-1)])))
        cross = order < len(x)
        rank = np.cumsum(cross)
        n = np.empty(len(order), np.int64)
        n[order] = rank
        first = np.searchsorted(np.sort(r), row.reshape(-1), "left")
        return (n[len(x):] - first) % 2 == 1

    # ------------------------------------------------------------------ el punto más cercano
    def _raster(self):
        if self._dt is None:
            q = self.size / RASTER
            org = self.lo - 6 * q
            ln = np.linalg.norm(self.b - self.a, axis=1)
            k = np.maximum(1, np.ceil(ln / (0.5 * q)).astype(np.int64))
            seg = np.repeat(np.arange(len(k)), k)
            t = (np.arange(len(seg)) - np.repeat(np.cumsum(k) - k, k)) / np.repeat(k, k)
            pt = self.a[seg] + (self.b[seg] - self.a[seg]) * t[:, None]
            ij = np.floor((pt - org) / q).astype(np.int64)
            w, h = (np.ceil((self.hi - org) / q).astype(np.int64) + 6).tolist()
            img, who = np.full((h, w), 255, np.uint8), np.zeros((h, w), np.int64)
            img[ij[:, 1], ij[:, 0]], who[ij[:, 1], ij[:, 0]] = 0, seg
            _d, lab = cv2.distanceTransformWithLabels(img, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            zero = img == 0
            table = np.zeros(int(lab.max()) + 1, np.int64)
            table[lab[zero]] = who[zero]
            self._dt = q, org, table[lab]
        return self._dt

    def nearest(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(punto del contorno, distancia)."""
        p = np.asarray(p, float)
        q, org, near = self._raster()
        c = (p - org) / q - 0.5
        best, foot = np.full(len(p), np.inf), np.zeros_like(p)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            x = np.clip(np.floor(c[:, 0]).astype(np.int64) + dx, 0, near.shape[1] - 1)
            y = np.clip(np.floor(c[:, 1]).astype(np.int64) + dy, 0, near.shape[0] - 1)
            s = near[y, x]
            for k in (self.prev[s], s, self.next[s]):
                a, d = self.a[k], self.b[k] - self.a[k]
                t = np.clip(np.sum((p - a) * d, axis=1) / np.maximum(np.sum(d * d, axis=1), 1e-30), 0, 1)
                f = a + d * t[:, None]
                e = np.sum((p - f) ** 2, axis=1)
                w = e < best
                best[w], foot[w] = e[w], f[w]
        return foot, np.sqrt(best)

    # ------------------------------------------------------------------ medidas
    def corners(self) -> np.ndarray:
        """Los puntos donde el contorno gira de golpe."""
        d0, d1 = self.a - self.a[self.prev], self.b - self.a
        turn = np.abs(np.arctan2(d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0], np.sum(d0 * d1, axis=1)))
        return self.a[turn > np.radians(CORNER)]

    def mask(self, px: int = 1024) -> tuple[np.ndarray, float, np.ndarray]:
        """(imagen 0/1, mm por píxel, esquina de abajo a la izquierda). Fila 0 = abajo."""
        q = self.size / px
        org = self.lo - 4 * q
        w, h = (np.ceil((self.hi - org) / q).astype(int) + 4).tolist()
        return fill(self.rings, org, q, (w, h)), q, org

    def area(self) -> float:
        m, q, _o = self.mask(2048)
        return float(m.sum()) * q * q


def fill(rings, org, q: float, size) -> np.ndarray:
    """Los anillos rellenos (par-impar) en una imagen 0/1."""
    img = np.zeros((size[1], size[0]), np.uint8)
    polys = [np.round(((r - org) / q - 0.5) * 256).astype(np.int32) for r in rings]
    cv2.fillPoly(img, polys, 1, cv2.LINE_8, 8)
    return img
