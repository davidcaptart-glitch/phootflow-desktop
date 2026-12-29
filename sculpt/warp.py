"""Doblar y retorcer partes por el sitio que se toca (numpy, sin Qt).

    w = start(points(model, ids), "bend", punto)      # por dónde, hacia dónde, cuánta zona y qué lado se mueve
    apply(model, ids, {**w, "angle": 40})     # lo que hay a un lado de la zona gira 40° y la zona hace la curva

La zona es la franja que hace la curva: a un lado nada se mueve, al otro todo va de una pieza. Lo tapado por la máscara se queda quieto. Una
parte que salía de un dibujo se queda con su propia malla, como al girarla; las líneas (`tube`) se doblan con su parte y siguen vivas.
"""
from __future__ import annotations

import math

import numpy as np

from . import doc as D
from . import place as PL

KINDS = {"bend": "Doblar", "twist": "Retorcer"}
SIDE = {0: (1, 2), 1: (0, 2), 2: (1, 0)}               # eje a lo largo → hacia dónde se dobla: primero lo más normal


def points(model, ids) -> np.ndarray:
    return np.concatenate([model.mesh(i)["pos"] for i in ids])


def start(p: np.ndarray, kind: str, at=None, axis: int | None = None) -> dict:
    """Lo de partida: a lo largo de lo que más mide, por el punto tocado, con zona bastante para que no se arrugue."""
    lo, hi = p.min(axis=0), p.max(axis=0)
    axis = int(np.argmax((hi - lo) * [1, 1.1, 1])) if axis is None else axis                  # si mide casi igual, de pie
    at = (lo + hi) / 2 if at is None else np.asarray(at, float)
    s = float(np.clip(at[axis], lo[axis], hi[axis]))
    long = float(hi[axis] - lo[axis])
    near = p[abs(p[:, axis] - s) <= 0.04 * long]
    a, b = (near.min(axis=0), near.max(axis=0)) if len(near) > 8 else (lo, hi)      # el medio de lo que hay justo ahí
    c = (a + b) / 2 if kind == "bend" else (lo + hi) / 2
    c[axis] = s if kind == "bend" else (lo + hi)[axis] / 2
    thick = float(np.delete(b - a, axis).min())
    zone = min(long, 1.3 * thick) if kind == "bend" else long
    return {"kind": kind, "axis": axis, "to": SIDE[axis][0], "at": c.tolist(), "zone": round(zone, 2), "angle": 0.0, "flip": bool(hi[axis] - s > s - lo[axis])}


def _frame(w: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a, d = np.eye(3)[w["axis"]] * (-1 if w["flip"] else 1), np.eye(3)[w["to"]]
    return np.asarray(w["at"], float), a, d


def warp(p: np.ndarray, w: dict) -> np.ndarray:
    """Los puntos, ya doblados o retorcidos."""
    c, a, d = _frame(w)
    p, turn, zone = np.asarray(p, float), math.radians(w["angle"]), max(float(w["zone"]), 1e-6)
    q = p - c
    s = q @ a
    u = np.clip(s + zone / 2, 0, zone)
    if w["kind"] == "twist":
        t = u / zone
        f = turn * (t if w.get("whole", True) else t * t * (3 - 2 * t))
        co, si = np.cos(f)[:, None], np.sin(f)[:, None]
        return c + q * co + np.cross(a, q) * si + np.outer(s, a) * (1 - co)
    f = turn * u / zone
    small = np.abs(f) < 1e-6
    g = np.where(small, 1.0, f)
    x = u * np.where(small, 1.0, np.sin(f) / g)
    y = u * np.where(small, f / 2, (1 - np.cos(f)) / g)
    rest, h = s + zone / 2 - u, q @ d
    co, si = np.cos(f), np.sin(f)
    along, up = x - zone / 2 + rest * co - h * si, y + rest * si + h * co
    return c + np.outer(along, a) + np.outer(up, d) + (q - np.outer(s, a) - np.outer(h, d))


def tight(p: np.ndarray, w: dict) -> bool:
    """¿Se arruga por dentro? Tanto ángulo no cabe en esa zona con lo gorda que es ahí."""
    if w["kind"] != "bend" or abs(w["angle"]) < 1:
        return False
    c, a, d = _frame(w)
    q = p - c
    h = (q @ d)[abs(q @ a) < max(w["zone"], 1e-6) / 2]
    r = w["zone"] / abs(math.radians(w["angle"]))
    return bool(len(h)) and r < 0.95 * float(h.max() if w["angle"] > 0 else -h.min())


def line(p: np.ndarray, w: dict, n: int = 60) -> np.ndarray:
    """El eje de lo que se dobla, para dibujarlo encima."""
    c, a, _d = _frame(w)
    s = (p - c) @ a
    return warp(c + np.outer(np.linspace(s.min(), s.max(), n), a), w)


def ends(p: np.ndarray, w: dict, n: int = 33) -> list[np.ndarray]:
    """Los dos bordes de la zona, como aros alrededor de lo que hay ahí."""
    c, a, d = _frame(w)
    b, q, out = np.cross(a, d), p - c, []
    t = np.linspace(0, 2 * math.pi, n)
    for s in (-w["zone"] / 2, w["zone"] / 2):
        near = q[abs(q @ a - s) < max(0.06 * w["zone"], 0.02 * float(np.ptp(q @ a)))]
        if len(near) > 4:
            hd, hb = near @ d, near @ b
            x = np.outer((hd.max() + hd.min()) / 2 + np.ptp(hd) * 0.55 * np.cos(t), d) + np.outer((hb.max() + hb.min()) / 2 + np.ptp(hb) * 0.55 * np.sin(t), b)
            out.append(warp(c + s * a + x, w))
    return out


def apply(model, ids: list[str], w: dict) -> bool:
    """Dobla esas partes. ¿Alguna ha dejado de salir de su dibujo?"""
    mesh, baked = {i: model.mesh(i) for i in ids}, False
    lo, hi = (f(points(model, ids)[:, w["axis"]]) for f in (np.min, np.max))
    w = {**w, "whole": w["zone"] >= 0.98 * float(hi - lo)}
    for i in ids:
        p, m = D.get(model.doc, i), mesh[i]
        free = (1 - m["mask"])[:, None]
        baked |= not p["own"]
        m = PL.with_uv(model, p, m)
        n = {**m, **{k: m[k] + free * (warp(m[k], w) - m[k]) for k in ("pos", "rest")}}
        own = dict(p["own"] or {"kind": "mesh"})
        if own.get("curves") and not own.get("worked"):
            own = {**own, "worked": True} if m["mask"].any() else {**own, "curves": [_bent(c, w) for c in own["curves"]]}
        if own["kind"] == "lathe":
            own["worked"] = True
        if own["kind"] != "mesh":
            p["rings"] = D._frame(np.vstack([n["pos"], n["pos"].min(axis=0) + 0.01]))
        model.set_mesh(i, n, own)
    return baked


def _bent(c: dict, w: dict) -> dict:
    line, up = np.asarray(c["line"], float), np.asarray(c["up"], float)
    e = 1e-3 * max(c["width"], 1e-3)
    p, u = warp(line, w), warp(line + e * up, w)
    u = (u - p) / np.maximum(np.linalg.norm(u - p, axis=1, keepdims=True), 1e-12)
    return {**c, "line": p.round(5).tolist(), "up": u.round(5).tolist()}
