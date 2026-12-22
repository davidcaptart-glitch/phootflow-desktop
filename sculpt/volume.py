"""La red plana, inflada por delante y por detrás: una parte con volumen y cerrada (numpy, sin Qt).

    receta = clean_recipe({"thickness": 40, "inflate": 1.0, "back": 1.0})
    m = build(plan(contorno, 2.0), receta)        # {"pos", "tri", "side", "xy"}

- `thickness`: mm de delante a atrás en lo más grueso. `inflate`: 1 = redondo como un globo; 0 = placa con el canto apenas
  redondeado. `back`: 1 = la espalda igual que el frente; 0 = plana.
- Un dibujo plano **no dice** nada de esto: lo elige el usuario. `start_thickness` es solo un valor de partida, el mismo
  para todo: tan grueso como ancho.

Cómo se infla: se resuelve una membrana sujeta por el contorno (∇²u = −1). `√(2u)` es un semicírculo exacto en una tira y,
en un círculo, media esfera: sin las crestas que deja la distancia al borde. Cada hoja es una altura sobre la red y el
frente va siempre por delante de la espalda, así que una parte recién hecha no puede cortarse a sí misma.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import mesh as M
from . import net as N
from .outline import Outline
from .progress import tick

RECIPE = {"thickness": 0.0, "inflate": 1.0, "back": 1.0}
MAX_MM = 100_000.0
RELAX = 40
EDGE = 0.15                      # redondeo mínimo del canto: una pared del todo vertical no se puede esculpir
LOST = 0.02                      # si la red no coincide con el dibujo en más de esta parte, se afina el detalle solo


def clean_recipe(r) -> dict:
    r = r if isinstance(r, dict) else {}

    def num(k, lo, hi):
        try:
            v = float(r.get(k, RECIPE[k]))
        except (TypeError, ValueError):
            v = RECIPE[k]
        return min(hi, max(lo, v)) if math.isfinite(v) else RECIPE[k]
    return {"thickness": num("thickness", 0.0, MAX_MM), "inflate": num("inflate", 0.0, 1.0), "back": num("back", 0.0, 1.0)}


# ------------------------------------------------------------------ membrana
def membrane(p: np.ndarray, t: np.ndarray, rim: np.ndarray, u0=None, tol: float = 1e-5) -> np.ndarray:
    """∇²u = −1 con u = 0 en el borde (elementos finitos, gradiente conjugado)."""
    ar = np.maximum(N.signed_areas(p, t), 1e-12)
    i, j, w = [], [], []
    for k in range(3):                                    # cotangente del ángulo opuesto a cada lado
        a, b, c = p[t[:, k]], p[t[:, (k + 1) % 3]], p[t[:, (k + 2) % 3]]
        i.append(t[:, k])
        j.append(t[:, (k + 1) % 3])
        w.append(np.sum((a - c) * (b - c), axis=1) / (4 * ar))
    i, j, w = np.concatenate(i), np.concatenate(j), np.concatenate(w)
    n = len(p)
    diag = np.bincount(i, w, n) + np.bincount(j, w, n)
    free = (~rim).astype(float)
    load = sum(np.bincount(t[:, k], ar / 3, n) for k in range(3)) * free
    pre = free / np.maximum(diag, 1e-12)

    def mul(x):
        return (diag * x - np.bincount(i, w * x[j], n) - np.bincount(j, w * x[i], n)) * free
    u = np.zeros(n) if u0 is None else u0 * free
    r = load - mul(u)
    z = pre * r
    d, rz = z.copy(), float(r @ z)
    stop = tol * tol * float(load @ (pre * load))
    for k in range(4000):
        if k % 25 == 0:
            tick(0.25)
        if rz <= stop:
            break
        q = mul(d)
        a = rz / max(float(d @ q), 1e-300)
        u += a * d
        r -= a * q
        z = pre * r
        rz, old = float(r @ z), rz
        d = z + d * (rz / old)
    return np.maximum(u, 0.0)


def plan(o: Outline, h: float, axis: float | None = None) -> dict:
    """La red con su membrana. No depende de la receta: cambiar el grosor no la rehace."""
    net, k = None, 0
    while net is None or (net["lost"] > LOST and k < 3):  # lo fino pide más detalle; hasta ocho veces
        tick(0.02)
        try:
            net = N.fill(o, h / 2 ** k, axis)
        except N.TooThin:
            if k >= 3:
                raise
        k += 1
    tick(0.2)
    return {**net, "u": membrane(net["p"], net["t"], net["rim"]), "axis": axis}


def start_thickness(net: dict) -> float:
    """El ancho de lo más ancho: con `inflate` 1, un círculo da una bola. Un valor de partida, no una medida del dibujo."""
    return float(2 * np.sqrt(2 * net["u"].max()) * _ROUND)


_ROUND = math.sqrt(2.0)          # √(2u) de un círculo de radio R vale R/√2 en el centro


# ------------------------------------------------------------------ inflar
def shape(u: np.ndarray, top: float, inflate: float) -> np.ndarray:
    """Altura 0..1 según la membrana. Con `inflate` bajo se aplana pronto: una placa de canto redondeado."""
    b = np.sqrt(np.maximum(u, 0.0) / max(top, 1e-300))
    if inflate >= 1.0:
        return b
    rho = EDGE + inflate / (1.0 - inflate)
    g = b / (b ** 4 + rho ** 4) ** 0.25
    return g * (1 + rho ** 4) ** 0.25


def _steps(p, t, rim, u, half: float, inflate: float, h: float) -> np.ndarray:
    """Dónde partir los lados que salen del borde: ahí la superficie sube casi en vertical y hacen falta más puntos.
    A trechos iguales sobre la superficie, medidos en un lado corriente. 0..1 desde el borde, sin las puntas."""
    e = M.edges(t)
    e = e[rim[e].sum(axis=1) == 1]
    s = np.linspace(0, 1, 2001) ** 4
    z = half * shape(s * float(np.median(u[e].max(axis=1))), float(u.max()), inflate)
    ln = np.concatenate([[0], np.cumsum(np.hypot(np.diff(z), np.diff(s) * h))])
    m = int(np.clip(np.ceil(ln[-1] / h), 1, 40))
    return np.interp(np.arange(1, m) / m * ln[-1], ln, s)


def _rows(p, t, rim, u, tt: np.ndarray):
    """Parte por `tt` los lados que salen del borde."""
    m = len(tt) + 1
    n = len(p)
    e = M.edges(t)
    e = e[rim[e].sum(axis=1) == 1]
    a, b = np.where(rim[e[:, 0]], e[:, 0], e[:, 1]), np.where(rim[e[:, 0]], e[:, 1], e[:, 0])
    key = a * n + b
    order = np.argsort(key)
    a, b, key = a[order], b[order], key[order]
    q = (p[a][:, None] + (p[b] - p[a])[:, None] * tt[None, :, None]).reshape(-1, 2)
    uu = (u[b][:, None] * tt[None]).reshape(-1)

    def at(x, y, k):                                      # el punto k (0 = borde … m = dentro) del lado x→y
        if k == 0:
            return x
        return y if k == m else n + np.searchsorted(key, x * n + y) * (m - 1) + k - 1
    c = rim[t].sum(axis=1)
    out = [t[c == 0]]
    xy = np.vstack([p, q])

    def strip(a0, a1, b0, b1):
        """Dos triángulos por el lado corto; a igualdad, lo que decida la altura: así lo reflejado se parte reflejado."""
        d = np.sum((xy[a0] - xy[b1]) ** 2, axis=1) - np.sum((xy[b0] - xy[a1]) ** 2, axis=1)
        tie = np.abs(d) < 1e-9 * np.sum((xy[a0] - xy[b1]) ** 2, axis=1)
        k = np.where(tie, xy[a0][:, 1] + xy[b1][:, 1] < xy[b0][:, 1] + xy[a1][:, 1], d < 0)
        return [np.column_stack([a0, b0, np.where(k, b1, a1)]), np.column_stack([np.where(k, a0, b0), b1, a1])]
    for r in range(3):
        x = np.roll(t, -r, axis=1)
        k = (c == 1) & rim[x[:, 0]]                       # una punta en el borde
        A, I, J = x[k].T
        out.append(np.column_stack([A, at(A, I, 1), at(A, J, 1)]))
        for s in range(1, m):
            a0, a1, b0, b1 = at(A, I, s), at(A, I, s + 1), at(A, J, s), at(A, J, s + 1)
            out += strip(b0, b1, a0, a1)
        k = (c == 2) & ~rim[x[:, 2]]                      # un lado en el borde
        A, B, I = x[k].T
        for s in range(m - 1):
            a0, a1, b0, b1 = at(A, I, s), at(A, I, s + 1), at(B, I, s), at(B, I, s + 1)
            out += strip(a0, a1, b0, b1)
        out.append(np.column_stack([at(A, I, m - 1), at(B, I, m - 1), I]))
    return np.vstack([p, q]), np.vstack(out), np.concatenate([rim, np.zeros(len(q), bool)]), np.concatenate([u, uu])


def _slope(p, t, u) -> np.ndarray:
    ar = np.maximum(N.signed_areas(p, t), 1e-12)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    ua, ub, uc = u[t[:, 0]], u[t[:, 1]], u[t[:, 2]]
    gx = (ua * (b[:, 1] - c[:, 1]) + ub * (c[:, 1] - a[:, 1]) + uc * (a[:, 1] - b[:, 1])) / 2
    gy = (ua * (c[:, 0] - b[:, 0]) + ub * (a[:, 0] - c[:, 0]) + uc * (b[:, 0] - a[:, 0])) / 2
    w = sum(np.bincount(t[:, k], ar, len(p)) for k in range(3))
    return np.column_stack([sum(np.bincount(t[:, k], g, len(p)) for k in range(3)) for g in (gx, gy)]) / w[:, None]


def _relax(p, t, rim, u, top, half: float, inflate: float, h: float) -> tuple[np.ndarray, np.ndarray]:
    """Mueve los puntos en el plano para que los triángulos salgan parecidos **con volumen**, no en plano. El borde no se toca."""
    e = M.edges(t)
    free = ~rim
    for k in range(RELAX):
        tick(0.3 + 0.6 * k / RELAX)
        z = half * shape(u, top, inflate)
        w = np.sqrt(np.sum((p[e[:, 0]] - p[e[:, 1]]) ** 2, axis=1) + (z[e[:, 0]] - z[e[:, 1]]) ** 2)
        s = np.bincount(e[:, 0], w, len(p)) + np.bincount(e[:, 1], w, len(p))
        avg = np.column_stack([np.bincount(e[:, 0], w * p[e[:, 1], k], len(p)) + np.bincount(e[:, 1], w * p[e[:, 0], k], len(p))
                               for k in (0, 1)]) / np.maximum(s, 1e-12)[:, None]
        move, g = np.where(free[:, None], 0.5 * (avg - p), 0.0), _slope(p, t, u)
        # en el canto, un paso pequeño en plano es un salto en altura: se acorta para que ningún punto se caiga de la pared
        dz = np.abs(half * shape(np.maximum(u + np.sum(g * move, axis=1), 0.0), top, inflate) - z)
        new = p + move * np.minimum(1.0, 0.3 * h / np.maximum(dz, 1e-12))[:, None] ** 2
        M.no_flips(p, new, t, 1e-7 * h * h)
        u = np.where(free, np.maximum(u + np.sum(g * (new - p), axis=1), 1e-9 * top), 0.0)
        p = new
    return p, u


def _twins(p: np.ndarray, axis: float, h: float) -> np.ndarray:
    """De cada punto, su reflejo en el eje. El que no lo tiene, −1."""
    a = p.astype(np.float32)
    b = np.column_stack([2 * axis - p[:, 0], p[:, 1]]).astype(np.float32)
    i, d = cv2.flann.Index(a, {"algorithm": 4}).knnSearch(b, 1, params={"checks": -1})
    i, own = i.reshape(-1), np.arange(len(p))
    return np.where((d.reshape(-1) < (1e-3 * h) ** 2) & (i[i] == own), i, -1)


def build(net: dict, recipe: dict) -> dict:
    """La malla de la parte, centrada en z = 0. `side` (por triángulo): 0 frente, 1 espalda. `xy` (por punto): su sitio en el dibujo."""
    r = clean_recipe(recipe)
    p, t, rim, u, h = net["p"], net["t"], net["rim"], net["u"], net["h"]
    half = (r["thickness"] or start_thickness(net)) / 2
    top = float(u.max())
    tt = _steps(p, t, rim, u, half, r["inflate"], h)
    if len(tt):
        p, t, rim, u = _rows(p, t, rim, u, tt)
    axis = net.get("axis")
    tw = None if axis is None else _twins(p, axis, h)
    p, u = _relax(p, t, rim, u, top, half, r["inflate"], h)
    if tw is not None:                                    # lo que es igual a los dos lados, igual hasta el final
        k = np.nonzero(tw >= 0)[0]
        even = p.copy()
        even[k] = (p[k] + np.column_stack([2 * axis - p[tw[k], 0], p[tw[k], 1]])) / 2
        M.no_flips(p, even, t, 1e-7 * h * h)
        p = even
    u = membrane(p, t, rim, u)
    if tw is not None:
        u[k] = (u[k] + u[tw[k]]) / 2
    z = half * shape(u, float(u.max()), r["inflate"])
    n = len(p)
    inner = np.nonzero(~rim)[0]
    twin = np.arange(n)
    twin[inner] = n + np.arange(len(inner))
    pos = np.vstack([np.column_stack([p, z]), np.column_stack([p[inner], -r["back"] * z[inner]])])
    tri = np.vstack([t, twin[t][:, ::-1]])
    return {"pos": pos, "tri": tri, "side": np.repeat(np.array([0, 1], np.uint8), len(t)), "xy": np.vstack([p, p[inner]])}
