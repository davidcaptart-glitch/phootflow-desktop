"""Rayo contra una malla por piezas (Möller–Trumbore vectorizado con numpy). Sin Qt.

Contrato de malla común: `{"pieces": {id: {"pos": (n, 3), "tri": (m, 3), "uv": (n, 2), …}}, "bbox": (lo, hi)}`.
`uv` está en mm del sistema propio de cada visor: el patrón en FASHION, la cara del vehículo (`proj`) en SIGNAGE.
"""
from __future__ import annotations

import numpy as np


def pick(mesh: dict, origin, direction, skip=None) -> tuple[str, np.ndarray, float] | None:
    """(pieza, punto `uv` del impacto, distancia) del primer impacto, o None. `skip`: piezas que no cuentan
    (ocultas, por ejemplo)."""
    o = np.asarray(origin, float)
    dvec = np.asarray(direction, float)
    n = np.linalg.norm(dvec)
    if n < 1e-12:
        return None
    dvec = dvec / n
    best = None
    for pid, pc in mesh["pieces"].items():
        if skip and pid in skip:
            continue
        P3, t = pc["pos"], pc["tri"]
        if len(t) == 0:
            continue
        v0, v1, v2 = P3[t[:, 0]], P3[t[:, 1]], P3[t[:, 2]]
        e1, e2 = v1 - v0, v2 - v0
        h = np.cross(dvec, e2)
        a = np.sum(e1 * h, axis=1)
        ok = np.abs(a) > 1e-9
        f = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
        s = o - v0
        u = f * np.sum(s * h, axis=1)
        q = np.cross(s, e1)
        v = f * np.sum(dvec * q, axis=1)
        dist = f * np.sum(e2 * q, axis=1)
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (dist > 1e-6)
        if not np.any(hit):
            continue
        i = int(np.argmin(np.where(hit, dist, np.inf)))
        if best is None or dist[i] < best[2]:
            uv = pc["uv"]
            w0 = 1 - u[i] - v[i]
            pt = w0 * uv[t[i, 0]] + u[i] * uv[t[i, 1]] + v[i] * uv[t[i, 2]]
            best = (pid, pt, float(dist[i]))
    return best
