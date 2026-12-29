"""Tubos, mechones, cuerdas, trenzas y cuentas a lo largo de una línea dibujada sobre la figura: mallas cerradas (numpy, sin Qt).

    c = curve("lock", puntos, hacia_fuera, anchos, 12)      # lo que se guarda: la línea simplificada y sus reguladores
    m = build(c, 0.8)                                       # {"pos", "tri", "side", "mask"}; h = lado de los triángulos en mm

`line` va por la superficie y `up` dice hacia dónde sale; la pieza se apoya en ella (`lift`: 0 = medio metida, 1 = posada encima). Con un
lápiz, la presión da el ancho de cada punto (`w`). Todo se puede cambiar después sin volver a dibujar.
"""
from __future__ import annotations

import math

import numpy as np

from . import mesh as M

# width = ancho en mm; root y tip = ancho en el arranque y en la punta; flat = alto respecto al ancho; turns = vueltas; lift = cuánto se despega
KINDS = {"tube": ("Tubo", {"root": 1.0, "tip": 1.0, "flat": 1.0, "turns": 0.0, "lift": 0.8}),
         "lock": ("Mechón", {"root": 0.55, "tip": 0.05, "flat": 0.55, "turns": 0.0, "lift": 0.5}),
         "rope": ("Cuerda", {"root": 1.0, "tip": 1.0, "flat": 1.0, "turns": 0.0, "lift": 0.8}),
         "braid": ("Trenza", {"root": 0.9, "tip": 0.35, "flat": 1.0, "turns": 0.0, "lift": 0.8}),
         "beads": ("Cuentas", {"root": 1.0, "tip": 1.0, "flat": 1.0, "turns": 0.0, "lift": 0.8})}
LIMITS = {"width": (0.05, 2000.0), "root": (0.05, 1.0), "tip": (0.03, 1.0), "flat": (0.2, 1.0), "turns": (-200.0, 200.0), "lift": (-1.0, 6.0)}
PITCH = {"rope": 2.6, "braid": 2.4}                 # lo que avanza una vuelta, en anchos: de ahí salen las vueltas si no se dicen
MOST = 120_000                                      # triángulos de una pieza, como mucho
KEEP = 80                                           # puntos que se guardan de la línea


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _along(p: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])


def _even(s: np.ndarray, n: int, *cols) -> list[np.ndarray]:
    """Las columnas, en `n` sitios repartidos por igual a lo largo de la línea."""
    t = np.linspace(0, s[-1], n)
    return [np.column_stack([np.interp(t, s, c[:, k]) for k in range(c.shape[1])]) for c in cols]


def _soft(p: np.ndarray, times: int) -> np.ndarray:
    """Alisa sin mover los extremos."""
    for _ in range(times):
        q = p.copy()
        q[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
        p = q
    return p


def curve(kind: str, line, up, w, width: float, **kw) -> dict:
    """Lo que se guarda en la parte. `line` y `up`: (N, 3) en mm; `w`: 0..1 por punto (la presión), o None."""
    p, u = np.asarray(line, float), np.asarray(up, float)
    keep = np.concatenate([[True], np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-6]) if len(p) > 1 else np.ones(len(p), bool)
    p, u = p[keep], u[keep]
    w = np.ones(len(p)) if w is None else np.clip(np.asarray(w, float)[keep], 0.05, 1.0)
    s = _along(p)
    if kind not in KINDS or len(p) < 2 or s[-1] < 0.5 * width:
        raise ValueError("El trazo es demasiado corto: arrastra un poco más, o usa un pincel más pequeño")
    n = int(np.clip(s[-1] / (0.35 * width), 4, KEEP))
    p, u, q = _even(s, max(4 * n, 16), p, u, w[:, None])
    p, u, q = _soft(p, 6), _soft(u, 12), _soft(q, 6)
    p, u, q = _even(_along(p), n, p, u, q)
    c = {"type": kind, "line": p.round(4).tolist(), "up": _unit(u).round(4).tolist(), "w": q[:, 0].round(3).tolist(), "width": float(width), **KINDS[kind][1]}
    if kind in PITCH:
        c["turns"] = float(max(1, round(s[-1] / (PITCH[kind] * width))))
    return clean({**c, **kw})


def clean(c: dict) -> dict:
    """Completa y con todo dentro de sus límites. Lo que no conoce se conserva."""
    k = c.get("type")
    if k not in KINDS or len(c.get("line") or ()) < 2 or len(c["line"]) != len(c.get("up") or ()):
        raise ValueError("Esa curva no se puede leer")
    out = {**KINDS[k][1], "w": [1.0] * len(c["line"]), **c}
    for n, (lo, hi) in LIMITS.items():
        v = float(out[n])
        out[n] = min(hi, max(lo, v)) if math.isfinite(v) else lo
    if len(out["w"]) != len(out["line"]):
        out["w"] = [1.0] * len(out["line"])
    return out


def moved(c: dict, a: np.ndarray) -> dict | None:
    """La misma curva después de una matriz del mundo; None si la estira por un solo eje: ya no es un tubo."""
    r = np.asarray(a, float)[:3, :3]
    k = abs(np.linalg.det(r)) ** (1 / 3)
    if k < 1e-9 or not np.allclose(r.T @ r, k * k * np.eye(3), atol=1e-6 * k * k):
        return None
    side = 1.0 if np.linalg.det(r) > 0 else -1.0                                   # un espejo gira al revés
    return {**c, "line": (np.asarray(c["line"]) @ r.T + np.asarray(a, float)[:3, 3]).round(5).tolist(), "up": (np.asarray(c["up"]) @ r.T / k).round(5).tolist(),
            "width": c["width"] * k, "turns": c["turns"] * side}


# ------------------------------------------------------------------ hacer la malla
def _spine(c: dict, step: float) -> dict:
    """La línea fina con sus ejes: `p` centro, `t` hacia delante, `u` hacia fuera, `v` a lo ancho, `a` medio ancho, `s` de 0 a 1."""
    line, up, w = np.asarray(c["line"], float), np.asarray(c["up"], float), np.asarray(c["w"], float)[:, None]
    n = int(np.clip(_along(line)[-1] / step, 12, 1600))
    p, u, w = _even(_along(line), n, line, up, w)
    p = _soft(p, max(2, n // (2 * len(line))) ** 2)
    s = _along(p) / max(_along(p)[-1], 1e-9)
    root, tip = np.clip(1 - s / 0.3, 0, 1), np.clip((s - 0.3) / 0.7, 0, 1)
    a = c["width"] / 2 * w[:, 0] * (1 - (1 - c["root"]) * root ** 2) * (1 - (1 - c["tip"]) * tip ** 1.7)
    p = p + _unit(u) * (c["lift"] * a * c["flat"])[:, None]
    for _ in range(400):                                                      # una curva más cerrada que la pieza se cortaría a sí misma
        d = np.diff(p, axis=0)
        e = np.linalg.norm(d, axis=1)
        turn = np.arccos(np.clip(np.sum(_unit(d[1:]) * _unit(d[:-1]), axis=1), -1, 1)) / np.maximum((e[1:] + e[:-1]) / 2, 1e-9)
        bad = turn * a[1:-1] > 0.8
        if not bad.any():
            break
        near = np.convolve(bad, np.ones(7), "same") > 0
        q = 0.5 * p[1:-1] + 0.25 * (p[:-2] + p[2:])
        p[1:-1][near] = q[near]
    t = _unit(np.gradient(p, axis=0))
    u = _unit(u - np.sum(u * t, axis=1)[:, None] * t)
    for i in range(1, n):                                                     # al salirse de la figura, «hacia fuera» puede coincidir con la línea
        if u[i] @ u[i - 1] < 0.2:
            u[i] = _unit(u[i - 1] - (u[i - 1] @ t[i]) * t[i])
    u = _soft(u, 4)
    u = _unit(u - np.sum(u * t, axis=1)[:, None] * t)
    return {"p": p, "t": t, "u": u, "v": np.cross(t, u), "a": a, "s": s, "n": n}


def _round(k: dict, shape, n: int, base: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """La piel de una línea: anillos de `n` puntos con la sección `shape(ángulo) → (a lo ancho, hacia fuera)` y las dos puntas redondas."""
    phi = np.arange(n) * 2 * np.pi / n
    p, t, u, v, a = k["p"], k["t"], k["u"], k["v"], k["a"]
    x, y = shape(phi[None, :], k)                                             # (estaciones o 1, n), en medios anchos
    x, y = np.broadcast_to(x, (len(p), n)), np.broadcast_to(y, (len(p), n))
    ring = p[:, None] + a[:, None, None] * (x[..., None] * v[:, None] + y[..., None] * u[:, None])
    caps = np.linspace(0, np.pi / 2, max(3, n // 8) + 1)[1:-1]
    flat = float(np.abs(y).max())

    def cap(i, way):
        c = ring[i] - p[i]
        return [p[i] + c * math.cos(f) + way * t[i] * a[i] * flat * math.sin(f) for f in caps], p[i] + way * t[i] * a[i] * flat
    head, top = cap(0, -1.0)
    tail, end = cap(-1, 1.0)
    rows = np.concatenate([np.array(head[::-1]).reshape(-1, n, 3), ring, np.array(tail).reshape(-1, n, 3)])
    m = len(rows)
    pos = np.concatenate([rows.reshape(-1, 3), [top, end]])
    j = np.arange(n)
    q = (j + 1) % n
    r = np.arange(m - 1)[:, None] * n
    tri = [np.stack([r + j, r + q, r + n + j], axis=-1).reshape(-1, 3), np.stack([r + q, r + n + q, r + n + j], axis=-1).reshape(-1, 3),
           np.column_stack([np.full(n, m * n), q, j]), np.column_stack([np.full(n, m * n + 1), (m - 1) * n + j, (m - 1) * n + q])]
    return pos, np.concatenate(tri) + base


def _spin(k: dict, turns: float) -> dict:
    """Los ejes, girando alrededor de la línea."""
    f = (2 * np.pi * turns * k["s"])[:, None]
    return {**k, "u": np.cos(f) * k["u"] + np.sin(f) * k["v"], "v": np.cos(f) * k["v"] - np.sin(f) * k["u"]}


def _strand(phi):
    """El contorno de tres cabos juntos, con su surco entre uno y otro; el más saliente, a 1."""
    d, r = 1.05, 1.0
    f = (phi + np.pi / 3) % (2 * np.pi / 3) - np.pi / 3
    return (d * np.cos(f) + np.sqrt(r * r - (d * np.sin(f)) ** 2)) / (d + r)


def build(c: dict, h: float, most: int = MOST) -> dict:
    """La malla de la curva. `h` = lado de los triángulos; se afina en las piezas finas y se abre si serían demasiados."""
    c = clean(c)
    kind, wide = c["type"], c["width"]
    long = _along(np.asarray(c["line"], float))[-1]
    h = min(h, wide / (10 if kind in ("rope", "braid") else 7))
    skin = long * wide * math.pi * {"rope": 1.2, "braid": 1.6}.get(kind, 1.0)
    h = max(h, math.sqrt(skin * 2.4 / most))
    k = _spine(c, h)
    around = lambda r, low=12: int(np.clip(4 * round(2 * math.pi * r / h / 4), low, 240))          # noqa: E731
    flat = c["flat"]
    parts = []
    if kind in ("tube", "lock"):
        parts.append(_round(_spin(k, c["turns"]), lambda f, _k: (np.cos(f), flat * np.sin(f)), around(wide / 2)))
    elif kind == "rope":
        n = 6 * max(4, round(around(wide / 2) / 6))
        parts.append(_round(_spin(k, c["turns"]), lambda f, _k: (np.cos(f) * _strand(f), np.sin(f) * _strand(f)), n))
    elif kind == "braid":
        thin, far, deep = 0.37, 0.62, 0.42                                   # cabo, lo que se abre y lo que pasa por encima, en medios anchos
        for i in range(3):
            f = 2 * np.pi * (c["turns"] * k["s"] + i / 3)
            p = k["p"] + (k["a"] * far * np.sin(f))[:, None] * k["v"] + (k["a"] * deep * np.sin(2 * f))[:, None] * k["u"]
            t = _unit(np.gradient(p, axis=0))
            u = _unit(k["u"] - np.sum(k["u"] * t, axis=1)[:, None] * t)
            one = {**k, "p": p, "t": t, "u": u, "v": np.cross(t, u), "a": k["a"] * thin}
            parts.append(_round(one, lambda f, _k: (np.cos(f), np.sin(f)), around(wide / 2 * thin)))
    else:
        from .shapes import shape
        at, x = [], 0.0
        size = k["s"] * _along(k["p"])[-1]
        while x <= size[-1] + 1e-6 and len(at) < 400:                       # una detrás de otra, tocándose
            at.append(x)
            x += 2 * float(np.interp(x, size, k["a"])) * 1.0
        ball = shape("sphere", 1.0, int(np.clip(math.pi * wide ** 2 * 2.3 / (h * h), 200, max(200, most / max(len(at), 1)))))
        for x in at:
            o = np.array([np.interp(x, size, k["p"][:, i]) for i in range(3)])
            parts.append((ball["pos"] * 2 * float(np.interp(x, size, k["a"])) + o, ball["tri"]))
    base, pos, tri = 0, [], []
    for p, t in parts:
        pos.append(p)
        tri.append((t if M.volume(p, t) > 0 else t[:, ::-1]) + base)
        base += len(p)
    pos, tri = np.concatenate(pos), np.concatenate(tri)
    return {"pos": pos, "tri": tri, "side": np.zeros(len(tri), np.uint8), "mask": np.zeros(len(pos))}
