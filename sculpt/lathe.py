"""Tornear: un perfil de VECTOR girado una vuelta entera alrededor de un eje vertical (numpy + Qt para juntar contornos, sin ventanas).

    m = lathe([{"pts": [[x, y], …], "closed": False}], "auto", detail)      # mm, Y arriba

- Una **línea abierta** es media silueta: se cierra hasta el eje y sale maciza. Una **forma cerrada** pegada al eje sale maciza; separada
  de él, un aro, y con el grueso dibujado, un cuenco hueco. Dibujada entera, con sus dos lados, se gira por el medio (`center`).
- El eje va por el lado izquierdo, el derecho o el medio de lo dibujado. `auto` elige: el medio si los dos lados son iguales; si no, el
  lado donde acaba la línea o donde la forma tiene su borde recto.
- La malla sale cerrada, con triángulos parecidos y las aristas del perfil en su sitio.
"""
from __future__ import annotations

import numpy as np

from . import mesh as M
from . import remesh as RM
from .outline import Outline, clean, fill, ring_area
from .progress import tick

AXES = {"left": "Por la izquierda", "center": "Por el medio", "right": "Por la derecha"}
SHARP = 30.0                     # grados de giro a partir de los que un punto del perfil se conserva


def _box(subs) -> tuple[np.ndarray, np.ndarray]:
    q = np.concatenate([np.asarray(s["pts"], float) for s in subs])
    return q.min(axis=0), q.max(axis=0)


def guess(subs: list[dict]) -> str:
    """Por dónde pasa el eje, si no se dice."""
    lo, hi = _box(subs)
    w = max(float(hi[0] - lo[0]), 1e-9)
    shut = [np.asarray(s["pts"], float) for s in subs if s["closed"]]
    if shut:
        o = Outline(shut)
        m, q, org = o.mask(256)
        x = org[0] + q * m.shape[1]
        twin = fill([np.column_stack([lo[0] + hi[0] - r[:, 0], r[:, 1]]) for r in o.rings], org, q, m.shape[::-1])
        if x > hi[0] and M.overlap(m, twin) > 0.93:
            return "center"
        up = np.abs(o.b[:, 1] - o.a[:, 1])
        at = [float(up[(np.abs(o.a[:, 0] - e) < 0.01 * w) & (np.abs(o.b[:, 0] - e) < 0.01 * w)].sum()) for e in (lo[0], hi[0])]
        return "right" if at[1] > at[0] else "left"
    ends = np.array([np.asarray(s["pts"], float)[k] for s in subs for k in (0, -1)])
    low = ends[ends[:, 1].argmin(), 0]                    # la base suele acabar en el centro
    for e in (low, *ends[:, 0]):
        if min(e - lo[0], hi[0] - e) < 0.02 * w:
            return "left" if e - lo[0] < hi[0] - e else "right"
    return "left" if ends[:, 0].mean() < (lo[0] + hi[0]) / 2 else "right"


def _section(subs: list[dict], axis: str) -> tuple[list[np.ndarray], float]:
    """(lo que gira: anillos en (distancia al eje, altura), la x del eje)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPolygonF

    from .source import _rings
    lo, hi = _box(subs)
    ax = float({"left": lo[0], "right": hi[0], "center": (lo[0] + hi[0]) / 2}[axis])
    size = max(float((hi - lo).max()), 1e-9)
    z, way = 4000.0 / size, -1.0 if axis == "right" else 1.0

    def poly(pts):
        p = QPainterPath()
        p.setFillRule(Qt.OddEvenFill)
        for r in pts:
            p.addPolygon(QPolygonF([QPointF(x, y) for x, y in r.tolist()]))
            p.closeSubpath()
        return p
    paths, shut = [], []
    for s in subs:
        q = np.asarray(s["pts"], float)
        r = np.column_stack([(q[:, 0] - ax) * way, q[:, 1] - lo[1]]) * z
        if s["closed"]:
            shut.append(r)
        else:
            paths.append(poly([np.vstack([[0.0, r[0, 1]], r, [0.0, r[-1, 1]]])]))
    if shut:
        paths.append(poly(shut))
    half = QPainterPath()
    half.addRect(QRectF(0, -10, 4100, 4100))
    out = []
    for r in clean(_rings([p.simplified().intersected(half) for p in paths])):
        r = r / z
        r[r[:, 0] < 1e-4 * size, 0] = 0.0
        out.append(r + [0.0, lo[1]])
    if not out:
        raise ValueError("Ese perfil no encierra nada al girar: una línea recta sobre el eje no da ninguna figura")
    return out, ax


def _even(r: np.ndarray, h: float) -> np.ndarray:
    """El anillo con puntos cada `h`, conservando esquinas y lo que toca el eje."""
    a, b = np.roll(r, 1, axis=0), np.roll(r, -1, axis=0)
    d0, d1 = r - a, b - r
    turn = np.abs(np.degrees(np.arctan2(d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0], np.sum(d0 * d1, axis=1))))
    on = r[:, 0] == 0
    keep = (turn > SHARP) | on & ~(np.roll(on, 1) & np.roll(on, -1))
    if keep.sum() < 2:
        keep[[0, len(r) // 2]] = True
    r = np.roll(r, -int(np.argmax(keep)), axis=0)
    keep = np.nonzero(np.roll(keep, -int(np.argmax(keep))))[0]
    r = np.vstack([r, r[:1]])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(r, axis=0), axis=1))])
    out = []
    for i, j in zip(keep, [*keep[1:], len(r) - 1]):
        n = max(1, round((s[j] - s[i]) / h))
        t = s[i] + (s[j] - s[i]) * np.arange(n) / n
        q = np.column_stack([np.interp(t, s, r[:, k]) for k in (0, 1)])
        q[0] = r[i]
        out.append(q)
    return np.concatenate(out)


def _turned(rings: list[np.ndarray], h: float) -> tuple[np.ndarray, np.ndarray]:
    """La vuelta entera: (puntos con el eje en x = 0, triángulos)."""
    top = max(float(r[:, 0].max()) for r in rings)
    n = int(np.clip(4 * np.ceil(np.pi * top / h / 2), 24, 720))
    c, s = np.cos(np.arange(n) * 2 * np.pi / n), np.sin(np.arange(n) * 2 * np.pi / n)
    c[[0, n // 4, n // 2, 3 * n // 4]], s[[0, n // 4, n // 2, 3 * n // 4]] = (1, 0, -1, 0), (0, 1, 0, -1)
    pos, tri, base, k = [], [], 0, np.arange(n)
    for r in rings:
        pos.append(np.stack([r[:, :1] * c, np.repeat(r[:, 1:], n, axis=1), r[:, :1] * s], axis=-1).reshape(-1, 3))
        for i in range(len(r)):
            j = (i + 1) % len(r)
            a, b = base + i * n, base + j * n
            ka, kb = (np.zeros_like(k), np.zeros_like(k)) if r[i, 0] == 0 else (k, (k + 1) % n)
            la, lb = (np.zeros_like(k), np.zeros_like(k)) if r[j, 0] == 0 else (k, (k + 1) % n)
            if r[i, 0]:
                tri.append(np.column_stack([a + ka, a + kb, b + la]))
            if r[j, 0]:
                tri.append(np.column_stack([a + kb, b + lb, b + la]))
        base += len(r) * n
    p, t = np.concatenate(pos), np.concatenate(tri)
    ids, inv = np.unique(t, return_inverse=True)
    p, t = p[ids], inv.reshape(-1, 3)
    return p, t if M.volume(p, t) > 0 else t[:, ::-1]


def lathe(subs: list[dict], axis: str, h: float) -> dict:
    """La malla torneada, como las de `doc.Model`. `h` = lado de los triángulos en mm."""
    axis = guess(subs) if axis not in AXES else axis
    rings, ax = _section(subs, axis)
    # los agujeros, al revés que su contorno: lo de dentro es hueco
    rings = [r if (ring_area(r) > 0) == (sum(o is not r and Outline([o]).inside(r[:1])[0] for o in rings) % 2 == 0) else r[::-1] for r in rings]
    turn = sum(float(np.sum(np.linalg.norm(np.roll(r, -1, axis=0) - r, axis=1) * (r[:, 0] + np.roll(r[:, 0], -1)))) for r in rings) * np.pi
    h = max(h, (turn / 250_000) ** 0.5)
    tick(0.2)
    p, t = _turned([_even(r, h) for r in rings], h)
    m = {"pos": p, "rest": p, "mask": np.zeros(len(p)), "tri": t, "side": np.zeros(len(t), np.uint8)}
    goal = int(turn / (np.sqrt(3) / 4 * h * h))
    if len(t) > goal * 1.05:                              # junto al eje salen muchos y muy finos
        m = RM.reduce(m, goal, even=True)
    if not M.closed(m["tri"]):
        m = RM.remesh(m, goal)[0]
    m["pos"] = m["pos"] + [ax, 0.0, 0.0]
    return {**m, "rest": m["pos"].copy(), "side": np.zeros(len(m["tri"]), np.uint8)}
