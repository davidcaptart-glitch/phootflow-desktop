"""Retoque a mano de un recorte (sin Qt): la IA propone y quien retoca manda.

`MaskEditor` guarda el alfa de la IA (`ai`) y, aparte, lo pintado (`own` = el alfa pedido y `w` = cuánto manda lo
pintado, 0..1): el resultado es `ai·(1−w) + own·w`. Nada recalcula la IA encima de lo pintado; cambiar un ajuste no lo
borra. Pinceles: añadir y quitar con tamaño, dureza y fuerza (la presión del lápiz la da quien llama), «pegado al
borde» (al soltar, lo pintado se ajusta al contorno de la foto con un filtro guiado, sin salirse del trazo), «pelo»
(lo mismo con radio fino y sin endurecer: saca los mechones) y duro (píxel a píxel). Tocar una persona, balón u objeto
lo mete o lo saca entero (`toggle_at`); el lazo rellena un polígono (`lasso`). `doubtful` = zonas donde no está
claro, para saltar de una a otra. Deshacer por trozos (solo el rectángulo que cambió), con un tope grande.
Coordenadas en píxeles de la imagen."""
from __future__ import annotations

import math

import cv2
import numpy as np

ADD, REMOVE = "add", "remove"
PLAIN, SNAP, HAIR = "plain", "snap", "hair"
UNDO_MB = 600                       # memoria del deshacer (en lugar de un número corto de pasos)


def guided(guide: np.ndarray, src: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Filtro guiado (He et al.) con la luminancia como guía; float32."""
    I = guide.astype(np.float32)
    p = src.astype(np.float32)
    k = (2 * r + 1, 2 * r + 1)
    mI = cv2.boxFilter(I, -1, k)
    mp = cv2.boxFilter(p, -1, k)
    cov = cv2.boxFilter(I * p, -1, k) - mI * mp
    var = cv2.boxFilter(I * I, -1, k) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    return cv2.boxFilter(a, -1, k) * I + cv2.boxFilter(b, -1, k)


class MaskEditor:
    def __init__(self, rgb: np.ndarray, ai: np.ndarray, objs=None, candidate=None):
        self.rgb = np.ascontiguousarray(rgb[..., :3]).astype(np.uint8)
        self.h, self.w = self.rgb.shape[:2]
        self.ai = np.clip(ai.astype(np.float32), 0, 1)
        self.own = np.zeros((self.h, self.w), np.float32)
        self.wt = np.zeros((self.h, self.w), np.float32)
        self.objs = list(objs or [])
        self.candidate = candidate           # función(caja px) -> alfa de esa caja, para meter a alguien entero
        self.gray = cv2.cvtColor(self.rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
        self.lab = cv2.cvtColor(self.rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        self._undo, self._redo = [], []
        self._stroke = None                  # trazo en curso: rectángulo, modo y huella

    # ------------------------------------------------------------------ resultado
    def alpha(self, box=None) -> np.ndarray:
        if box is None:
            return np.clip(self.ai * (1 - self.wt) + self.own * self.wt, 0, 1)
        x0, y0, x1, y1 = box
        a, o, w = self.ai[y0:y1, x0:x1], self.own[y0:y1, x0:x1], self.wt[y0:y1, x0:x1]
        return np.clip(a * (1 - w) + o * w, 0, 1)

    def edited(self) -> bool:
        return bool(self.wt.any())

    # ------------------------------------------------------------------ deshacer
    def _box(self, x0, y0, x1, y1):
        x0, y0 = max(0, int(math.floor(x0))), max(0, int(math.floor(y0)))
        x1, y1 = min(self.w, int(math.ceil(x1))), min(self.h, int(math.ceil(y1)))
        return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None

    def _save(self, box, stack=None):
        x0, y0, x1, y1 = box
        (self._undo if stack is None else stack).append(
            (box, self.own[y0:y1, x0:x1].copy(), self.wt[y0:y1, x0:x1].copy()))
        if stack is None:
            self._redo.clear()
            size = sum(o.nbytes * 2 for _, o, _ in self._undo)
            while size > UNDO_MB * 2 ** 20 and len(self._undo) > 1:
                b, o, _ = self._undo.pop(0)
                size -= o.nbytes * 2

    def _swap(self, src, dst):
        if not src:
            return None
        box, o, w = src.pop()
        self._save(box, dst)
        x0, y0, x1, y1 = box
        self.own[y0:y1, x0:x1], self.wt[y0:y1, x0:x1] = o, w
        return box

    def undo(self):
        return self._swap(self._undo, self._redo)

    def redo(self):
        return self._swap(self._redo, self._undo)

    def can_undo(self) -> bool:
        return bool(self._undo)

    # ------------------------------------------------------------------ pincel
    def begin(self, mode=ADD, kind=PLAIN):
        self._stroke = {"mode": mode, "kind": kind, "box": None, "foot": None, "saved": []}

    def _grow(self, box):
        st = self._stroke
        if st["box"] is None:
            st["box"] = list(box)
        else:
            b = st["box"]
            st["box"] = [min(b[0], box[0]), min(b[1], box[1]), max(b[2], box[2]), max(b[3], box[3])]

    def dab(self, x: float, y: float, radius: float, hardness: float = 0.8, strength: float = 1.0):
        """Un toque del pincel. Devuelve el rectángulo que cambió (para repintar solo eso)."""
        if self._stroke is None:
            self.begin()
        st = self._stroke
        r = max(0.5, float(radius))
        box = self._box(x - r - 1, y - r - 1, x + r + 2, y + r + 2)
        if box is None:
            return None
        x0, y0, x1, y1 = box
        self._save(box)
        st["saved"].append(len(self._undo) - 1)
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        d = np.sqrt((xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2) / r
        hard = min(0.999, max(0.0, float(hardness)))
        k = np.clip((1 - d) / max(1e-3, 1 - hard), 0, 1) if r > 1 else (d <= 1).astype(np.float32)
        k = (k * min(1.0, max(0.0, float(strength)))).astype(np.float32)
        target = 1.0 if st["mode"] == ADD else 0.0
        w = self.wt[y0:y1, x0:x1]
        o = self.own[y0:y1, x0:x1]
        cur = np.clip(self.ai[y0:y1, x0:x1] * (1 - w) + o * w, 0, 1)
        new = cur + (target - cur) * k                 # va hacia lo pedido sin saltos
        self.own[y0:y1, x0:x1] = np.where(k > 0, new, o)
        self.wt[y0:y1, x0:x1] = np.where(k > 0, 1.0, w)
        self._grow(box)
        if st["kind"] != PLAIN:
            f = st.setdefault("foot", None)
            m = np.zeros((self.h, self.w), np.uint8) if f is None else f
            m[y0:y1, x0:x1] = np.maximum(m[y0:y1, x0:x1], (k > 0).astype(np.uint8))
            st["foot"] = m
            if st.get("before") is None:
                st["before"] = {}
            st["seeds"] = st.get("seeds", [])
            cy, cx = min(self.h - 1, max(0, int(y))), min(self.w - 1, max(0, int(x)))
            st["seeds"].append(self.lab[cy, cx])
        return box

    def line(self, p0, p1, radius, hardness=0.8, s0=1.0, s1=1.0, r1=None):
        """Toques seguidos de p0 a p1 (radio y fuerza que cambian por el camino, para la presión)."""
        r1 = radius if r1 is None else r1
        dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n = max(1, int(dist / max(0.5, min(radius, r1) * 0.25)))
        boxes = []
        for i in range(1, n + 1):
            t = i / n
            b = self.dab(p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t, radius + (r1 - radius) * t,
                         hardness, s0 + (s1 - s0) * t)
            if b:
                boxes.append(b)
        return _union(boxes)

    def end(self):
        """Al soltar: con «pegado al borde» o «pelo», lo pintado se ajusta a la foto dentro del trazo. Todo el trazo
        es un solo paso de deshacer."""
        st, self._stroke = self._stroke, None
        if not st or st["box"] is None:
            return None
        idx = st["saved"]
        if len(idx) > 1:                                # un paso: el primer estado de cada píxel
            first = idx[0]
            parts = self._undo[first:]
            del self._undo[first:]
            box = self._box(*st["box"])
            own = self.own[box[1]:box[3], box[0]:box[2]].copy()
            wt = self.wt[box[1]:box[3], box[0]:box[2]].copy()
            for b, o, w in reversed(parts):
                x0, y0, x1, y1 = b
                self.own[y0:y1, x0:x1], self.wt[y0:y1, x0:x1] = o, w
            self._save(box)
            self.own[box[1]:box[3], box[0]:box[2]], self.wt[box[1]:box[3], box[0]:box[2]] = own, wt
        box = self._box(*st["box"])
        if st["kind"] in (SNAP, HAIR) and st["foot"] is not None:
            self._refine(box, st["foot"], st["kind"], st["mode"], st.get("seeds") or [])
        return box

    def _refine(self, box, foot, kind, mode, seeds):
        """El trazo, ajustado a la foto: dentro de la huella, cada píxel se parece más a los colores que tocó el
        centro del pincel (lo que se quiere meter o sacar) o a los del otro lado (lo de fuera del trazo con el alfa
        contrario). Luego un filtro guiado lo pega al contorno; «pelo» con radio fino y sin endurecer."""
        r = 6 if kind == SNAP else 2
        x0, y0, x1, y1 = box
        pad = 6 * r + 8
        bx = self._box(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        X0, Y0, X1, Y1 = bx
        f = foot[Y0:Y1, X0:X1].astype(bool)
        if not f.any() or not seeds:
            return
        lab = self.lab[Y0:Y1, X0:X1]
        cur = self.alpha(bx)
        ai = self.ai[Y0:Y1, X0:X1]
        mine = _centers(np.array(seeds, np.float32), 16)
        other_mask = (~f) & ((ai < 0.1) if mode == ADD else (ai > 0.9))
        other = _centers(lab[other_mask], 24) if other_mask.sum() >= 8 else np.empty((0, 3), np.float32)
        px = lab[f]

        def nearest(cols):
            if not len(cols):
                return np.full(len(px), 1e3, np.float32)
            return np.sqrt(((px[:, None, :] - cols[None]) ** 2).sum(-1).min(1))

        dm, do = nearest(mine), nearest(other)
        # 1 = se parece más a lo tocado; si se parece igual a los dos lados, manda lo que se pintó
        p = 1.0 / (1.0 + np.exp(np.clip(-(do - dm + 4.0) / (2.0 if kind == SNAP else 5.0), -60, 60)))
        want = cur.copy()
        want[f] = p if mode == ADD else 1 - p
        g = np.clip(guided(self.gray[Y0:Y1, X0:X1], want, r, 1e-3 if kind == SNAP else 2e-4), 0, 1)
        if kind == SNAP:
            g = np.clip((g - 0.3) / 0.4, 0, 1)
            g = g * g * (3 - 2 * g)
        if mode == ADD:
            g = np.maximum(g, np.where(f, 0, cur))
        o, w = self.own[Y0:Y1, X0:X1], self.wt[Y0:Y1, X0:X1]
        self.own[Y0:Y1, X0:X1] = np.where(f, g, o)
        self.wt[Y0:Y1, X0:X1] = np.where(f, 1.0, w)

    # ------------------------------------------------------------------ lazo y objetos
    def lasso(self, pts, mode=ADD, feather: float = 0.8):
        """Rellena el polígono (bordes rectos: pantalón, zapatilla)."""
        if len(pts) < 3:
            return None
        p = np.array(pts, np.float32)
        box = self._box(p[:, 0].min() - 2, p[:, 1].min() - 2, p[:, 0].max() + 3, p[:, 1].max() + 3)
        if box is None:
            return None
        x0, y0, x1, y1 = box
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        cv2.fillPoly(m, [np.round((p - (x0, y0)) * 4).astype(np.int32)], 255, cv2.LINE_AA, shift=2)
        k = m.astype(np.float32) / 255.0
        if feather > 0:
            k = cv2.GaussianBlur(k, (0, 0), feather)
        self._save(box)
        self._paint(box, k, 1.0 if mode == ADD else 0.0)
        return box

    def _paint(self, box, k, target):
        x0, y0, x1, y1 = box
        cur = self.alpha(box)
        self.own[y0:y1, x0:x1] = np.where(k > 0, cur + (target - cur) * k, self.own[y0:y1, x0:x1])
        self.wt[y0:y1, x0:x1] = np.where(k > 0, 1.0, self.wt[y0:y1, x0:x1])

    def object_at(self, x: float, y: float):
        """La caja detectada (persona, balón, objeto) más pequeña que contiene el punto, en píxeles."""
        best = None
        for o in self.objs:
            bx = (o[2] * self.w, o[3] * self.h, o[4] * self.w, o[5] * self.h)
            if bx[0] <= x <= bx[2] and bx[1] <= y <= bx[3]:
                area = (bx[2] - bx[0]) * (bx[3] - bx[1])
                if best is None or area < best[0]:
                    best = (area, bx, o[0])
        return None if best is None else (best[1], best[2])

    def toggle_at(self, x: float, y: float):
        """Tocar algo: si está dentro, sale entero (la mancha que toca dentro de su caja); si no, entra (el alfa de la
        caja que da `candidate`, o la caja si no hay)."""
        hit = self.object_at(x, y)
        a = self.alpha()
        if hit is None:                                 # sin caja: la mancha que toca
            n, lab = cv2.connectedComponents((a > 0.5).astype(np.uint8), connectivity=8)
            v = lab[int(y), int(x)] if 0 <= int(y) < self.h and 0 <= int(x) < self.w else 0
            if not v:
                return None
            ys, xs = np.nonzero(lab == v)
            box = self._box(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
            self._save(box)
            k = (lab[box[1]:box[3], box[0]:box[2]] == v).astype(np.float32)
            self._paint(box, k, 0.0)
            return box
        (bx0, by0, bx1, by1), _ = hit
        box = self._box(bx0, by0, bx1, by1)
        x0, y0, x1, y1 = box
        sub = a[y0:y1, x0:x1]
        inside = sub[int(y) - y0, int(x) - x0] > 0.5 if 0 <= int(y) - y0 < sub.shape[0] and 0 <= int(x) - x0 < sub.shape[1] else False
        self._save(box)
        if inside:
            n, lab = cv2.connectedComponents((sub > 0.5).astype(np.uint8), connectivity=8)
            v = lab[int(y) - y0, int(x) - x0]
            k = cv2.dilate((lab == v).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
            self._paint(box, k, 0.0)
        else:
            cand = self.candidate(box) if self.candidate else None
            if cand is None:
                cand = np.ones((y1 - y0, x1 - x0), np.float32)
            k = np.clip(cand.astype(np.float32), 0, 1)
            target = np.maximum(sub, k)
            self.own[y0:y1, x0:x1] = np.where(k > 0.02, target, self.own[y0:y1, x0:x1])
            self.wt[y0:y1, x0:x1] = np.where(k > 0.02, 1.0, self.wt[y0:y1, x0:x1])
        return box

    # ------------------------------------------------------------------ zonas dudosas
    def doubtful(self, min_px: int | None = None, limit: int = 40) -> list[tuple[float, float, int]]:
        """Zonas donde el borde no está claro (alfa a medias en una mancha grande), de la mayor a la menor:
        (x, y, tamaño). Lo ya pintado a mano no cuenta."""
        a = self.alpha()
        side = max(self.w, self.h)
        s = min(1.0, 1200 / side)
        small = cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else a
        wt = cv2.resize(self.wt, small.shape[::-1], interpolation=cv2.INTER_AREA) if s < 1 else self.wt
        mid = ((small > 0.12) & (small < 0.88) & (wt < 0.5)).astype(np.uint8)
        mid = cv2.dilate(mid, np.ones((5, 5), np.uint8))
        n, lab, stats, cent = cv2.connectedComponentsWithStats(mid, connectivity=8)
        m = (min_px if min_px is not None else max(30, int(small.size * 4e-5)))
        out = [(float(cent[i][0] / s), float(cent[i][1] / s), int(stats[i, cv2.CC_STAT_AREA] / (s * s)))
               for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= m]
        out.sort(key=lambda t: -t[2])
        return out[:limit]


def _centers(cols: np.ndarray, k: int) -> np.ndarray:
    """Hasta `k` colores que representan `cols` (k-medias en Lab)."""
    cols = np.asarray(cols, np.float32).reshape(-1, 3)
    if len(cols) <= k:
        return cols
    if len(cols) > 4000:
        cols = cols[np.random.default_rng(0).choice(len(cols), 4000, replace=False)]
    _, _, c = cv2.kmeans(cols, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0), 1,
                         cv2.KMEANS_PP_CENTERS)
    return c.astype(np.float32)


def _union(boxes):
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
