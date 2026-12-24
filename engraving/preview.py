"""Cómo se ve el grabado antes de hacerlo (sin ventanas): lo quemado sobre el material y el recorrido en el tiempo.

- `burn(plan, px_mm, caja)` → 0..1 por punto: cuánta superficie pasa el láser encendido. Sale de los movimientos del plan, los
  mismos que van al archivo: **dónde** se quema es exacto. El tono no: depende de la máquina y de la tabla.
- `paint(burn, material)` → RGB con el color y la veta del material (`look` en assets/engraving/materiales.json).
- `Track(plan)` = el recorrido para verlo pasar. Una foto tiene cientos de miles de tramos: se queda con una línea de cada
  tantas, para que se vean separadas y se mueva sin tirones; `every` dice cuántas."""
from __future__ import annotations

import math

import numpy as np

from engraving import materials as MT
from engraving import toolpath as TP

BEAM_MM = 0.15                 # grosor con que se pinta una línea: orientativo
MAX_PX = 5_000_000
CHUNK = 1_000_000


def scale_for(size: tuple, long_px: float) -> float:
    """Puntos por mm para que la pieza ocupe `long_px`, sin pasarse de memoria."""
    return min(long_px / max(size), math.sqrt(MAX_PX / max(1e-6, size[0] * size[1])))


def burn(plan, px_mm: float, box: tuple | None = None, only: str = "") -> np.ndarray:
    """`box` = (x, y, ancho, alto) en mm de la pieza, desde arriba a la izquierda. `only` = solo un tipo de operación."""
    x0, y0, w, h = box or (0.0, 0.0, *plan.size)
    W, H = max(1, round(w * px_mm)), max(1, round(h * px_mm))
    out = np.zeros(W * H)
    for leg in plan.legs:
        if only and leg.op["kind"] != only:
            continue
        a, b, s = TP.lit_segments(leg, plan.place, plan.size)
        a, b = (a - (x0, y0)) * px_mm, (b - (x0, y0)) * px_mm
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        see = (hi[:, 0] > -1) & (hi[:, 1] > -1) & (lo[:, 0] < W + 1) & (lo[:, 1] < H + 1)
        a, b, s = a[see], b[see], s[see] / max(1e-9, leg.op["power"] / 100.0)
        if not len(a):
            continue
        if leg.step:
            wide = leg.step * px_mm
        else:
            wide = max(1.0, (3 if leg.op["kind"] == "cut" else 1) * BEAM_MM * px_mm)
            s = s / int(leg.op.get("passes") or 1)
        n = np.maximum(1, np.ceil(np.hypot(*(b - a).T) * 1.5)).astype(int)
        each = np.hypot(*(b - a).T) / n * wide * s / (int(leg.op.get("passes") or 1) if leg.step else 1)
        end = np.cumsum(n)
        i0 = 0
        while i0 < len(n):                                             # a trozos: una lámina entera son millones de puntos
            i1 = max(i0 + 1, int(np.searchsorted(end, (end[i0 - 1] if i0 else 0) + CHUNK)))
            m = n[i0:i1]
            j = np.repeat(np.arange(i0, i1), m)
            f = (np.arange(len(j)) - np.repeat(np.cumsum(m) - m, m) + .5) / n[j]
            p = a[j] + (b[j] - a[j]) * f[:, None]
            if leg.step:                                               # cada línea tapa su franja, de lado a lado
                rows = max(1, math.ceil(wide))
                side = ((b - a)[:, ::-1] * (-1, 1) / np.maximum(1e-9, np.hypot(*(b - a).T))[:, None])[j]
                for o in (np.arange(rows) + .5) / rows - .5:
                    _splat(out, W, H, *(p + side * o * wide).T, each[j] / rows)
            else:
                for dx, dy, k in _dab(wide / 2 if wide > 1.5 else 0.0):
                    _splat(out, W, H, p[:, 0] + dx, p[:, 1] + dy, each[j] * k)
            i0 = i1
    return np.minimum(out, 1.0).reshape(H, W).astype(np.float32)


def _dab(r: float) -> list[tuple]:
    if not r:
        return [(0.0, 0.0, 1.0)]
    n = math.ceil(r)
    pts = [(x * r / n, y * r / n) for x in range(-n, n + 1) for y in range(-n, n + 1) if x * x + y * y <= n * n]
    return [(x, y, 1.6 / len(pts)) for x, y in pts]


def _splat(out, W, H, x, y, v) -> None:
    x, y = x - .5, y - .5
    ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - ix, y - iy
    for dx, dy, k in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        cx, cy = ix + dx, iy + dy
        ok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H)
        out += np.bincount(cy[ok] * W + cx[ok], (v * k)[ok], len(out))


def _rgb(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def surface(material: dict | None, w: int, h: int, px_mm: float) -> np.ndarray:
    """La pieza sin grabar, RGB. La veta es siempre la misma: no cambia al volver a mirar."""
    import cv2
    look = MT.type_of((material or {}).get("type")).get("look") if material else None
    base, _burn, grain = look or ("#E9E6DF", "#3A3530", 0)
    img = np.empty((h, w, 3), np.float32)
    img[:] = _rgb(base)
    if grain:
        gh, gw = max(8, int(h / px_mm / 1.2)), max(4, int(w / px_mm / 45))
        n = np.random.default_rng(7).normal(0, 1, (gh, gw)).astype(np.float32)
        img *= (1 + .035 * np.clip(cv2.resize(n, (w, h), interpolation=cv2.INTER_CUBIC), -2.5, 2.5))[..., None]
    return np.clip(img, 0, 255)


def paint(b: np.ndarray, material: dict | None, px_mm: float) -> np.ndarray:
    look = MT.type_of((material or {}).get("type")).get("look") if material else None
    dark = _rgb((look or ("", "#3A3530"))[1])
    img = surface(material, b.shape[1], b.shape[0], px_mm)
    k = (b * .92)[..., None]
    return np.ascontiguousarray(img * (1 - k) + dark * k + .5).astype(np.uint8)


def spot(plan) -> tuple[float, float]:
    """Dónde acercarse de entrada: donde más se quema de la foto; si no hay, de lo primero que se graba."""
    leg = next((x for x in plan.legs if x.op["kind"] == "image"), plan.legs[0] if plan.legs else None)
    if leg is None:
        return plan.size[0] / 2, plan.size[1] / 2
    a, b, _s = TP.lit_segments(leg, plan.place, plan.size)
    c = np.median((a + b) / 2, 0)
    return float(c[0]), float(c[1])


class Track:
    """Tramos a la vista, en mm de la pieza desde arriba a la izquierda, con el segundo en que acaba cada uno."""

    def __init__(self, plan, px_mm: float = 4.0, apart_px: float = 6.0):
        self.plan, self.every = plan, {}
        org, flip = np.array([plan.place[0], plan.place[1] + plan.size[1]]), np.array([1.0, -1.0])
        P, Q, T, L, K, base, prev = [], [], [], [], [], 0.0, np.zeros(2)
        self.starts = []
        self.ends: list[np.ndarray] = []
        for n, leg in enumerate(plan.legs):
            self.starts.append(base)
            q, p = leg.moves[:, :2], np.vstack([prev, leg.moves[:-1, :2]])
            t = base + np.cumsum(leg.times)
            self.ends.append(t)
            base, prev = float(t[-1]), q[-1]
            lit, slow = leg.moves[:, 2] > 0, leg.moves[:, 3] > 0
            keep = slow.copy()
            off = np.zeros(len(q), bool)
            if leg.step:
                row = np.cumsum(~slow)                                 # cada línea empieza llegando deprisa
                k = max(1, round(apart_px / max(1e-6, leg.step * px_mm)))
                self.every[leg.op["id"]] = k
                keep &= row % k == 0
                last = np.r_[~slow[1:], True]
                off = slow & ~lit & (last | np.r_[True, ~slow[:-1]])   # solo las carrerillas; los huecos de dentro no
            keep &= lit | off
            P.append(p[keep])
            Q.append(q[keep])
            T.append(t[keep])
            L.append(np.full(int(keep.sum()), n))
            K.append(lit[keep])
        self.total = base
        z = np.zeros((0, 2))
        self.p, self.q = (np.vstack(x or [z]) for x in (P, Q))
        self.p, self.q = (self.p - org) * flip, (self.q - org) * flip
        self.t, self.leg = np.concatenate(T or [np.zeros(0)]), np.concatenate(L or [np.zeros(0, int)])
        self.lit = np.concatenate(K or [np.zeros(0, bool)])
        self._org, self._flip = org, flip

    def leg_at(self, s: float) -> int:
        return max(0, int(np.searchsorted(self.starts, s, "right")) - 1)

    def head(self, s: float) -> tuple[float, float] | None:
        """Por dónde va, en mm de la pieza."""
        if not self.plan.legs:
            return None
        n = self.leg_at(s)
        leg, t = self.plan.legs[n], self.ends[n]
        i = min(int(np.searchsorted(t, s)), len(t) - 1)
        b = leg.moves[i, :2]
        a = leg.moves[i - 1, :2] if i else self.plan.legs[n - 1].moves[-1, :2] if n else np.zeros(2)
        f = min(1.0, max(0.0, 1 - (t[i] - s) / leg.times[i])) if leg.times[i] > 0 else 1.0
        x = (a + (b - a) * f - self._org) * self._flip
        return float(x[0]), float(x[1])

    def draw(self, w: int, h: int, seconds: float, colors: dict) -> np.ndarray:
        """RGBA con fondo transparente. `colors` = {done, todo, off}: (r, g, b)."""
        import cv2
        img = np.zeros((h, w, 4), np.uint8)
        k = np.array([w / self.plan.size[0], h / self.plan.size[1]])
        s = np.round(np.stack([self.p, self.q], 1) * k * 8).astype(np.int32)
        done = self.t <= seconds
        thick = max(1, round(w / 700))
        for mask, c in ((self.lit & ~done, colors["todo"]), (~self.lit, colors["off"]), (self.lit & done, colors["done"])):
            if mask.any():
                cv2.polylines(img, list(s[mask]), False, (*c, 255), thick, cv2.LINE_AA, 3)
        return img
