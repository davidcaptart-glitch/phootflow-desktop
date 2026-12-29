"""Rayo contra una malla por piezas (Möller–Trumbore vectorizado con numpy). Sin Qt.

Contrato de malla común: `{"pieces": {id: {"pos": (n, 3), "tri": (m, 3), "uv": (n, 2), …}}, "bbox": (lo, hi)}`.
`uv` está en mm del sistema propio de cada visor: el patrón en FASHION, la cara del vehículo (`proj`) en SIGNAGE.
"""
from __future__ import annotations

import numpy as np


def ray_hit(pos, tri, o: np.ndarray, dvec: np.ndarray, away=None) -> tuple[int, float, float, float] | None:
    """(triángulo, u, v, distancia) del primer impacto del rayo con una malla, o None. `dvec` marca la unidad.
    `away`: un plano que quita la mitad donde da más de cero."""
    if len(tri) == 0:
        return None
    near = _around(pos, tri, o, dvec) if len(tri) > 2000 else None
    if near is not None:                                                    # casi ninguno está en el camino del rayo: las cuentas, solo con esos
        if len(near) == 0:
            return None
        h = _hit(pos, tri[near], o, dvec, away)
        return None if h is None else (int(near[h[0]]), *h[1:])
    return _hit(pos, tri, o, dvec, away)


def _around(pos, tri, o, dvec) -> np.ndarray:
    """Los triángulos cuya caja, vista a lo largo del rayo, contiene al rayo (con un pelo de margen)."""
    d = np.asarray(dvec, float) / max(float(np.linalg.norm(dvec)), 1e-300)
    x = np.cross(d, np.eye(3)[int(np.argmin(np.abs(d)))])
    x /= np.linalg.norm(x)
    keep = np.arange(len(tri))
    p = np.asarray(pos, float) - np.asarray(o, float)
    eps = 1e-6 * max(float(np.abs(p).max()), 1e-300)
    for axis in (x, np.cross(d, x)):
        c = (p @ axis)[tri[keep]]
        keep = keep[(c.min(axis=1) <= eps) & (c.max(axis=1) >= -eps)]
    return keep


def _hit(pos, tri, o, dvec, away) -> tuple[int, float, float, float] | None:
    v0, v1, v2 = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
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
    if away is not None:
        hit &= dist * float(away[:3] @ dvec) + float(away[:3] @ o + away[3]) <= 0
    if not np.any(hit):
        return None
    i = int(np.argmin(np.where(hit, dist, np.inf)))
    return i, float(u[i]), float(v[i]), float(dist[i])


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
        t = pc["tri"]
        hit = ray_hit(pc["pos"], t, o, dvec)
        if hit and (best is None or hit[3] < best[2]):
            i, u, v, dist = hit
            uv = pc["uv"]
            best = (pid, (1 - u - v) * uv[t[i, 0]] + u * uv[t[i, 1]] + v * uv[t[i, 2]], dist)
    return best


def pick_scene(sc: dict, origin, direction, hidden=()) -> dict | None:
    """Primer objeto de una escena (`render3d.scene`) que toca el rayo: {"node", "prim", "tri", "point", "normal",
    "uv", "dist"} en el mundo, o None."""
    from render3d import exploded as EX
    from render3d import scene as SC
    o, d = np.asarray(origin, float), np.asarray(direction, float)
    n = np.linalg.norm(d)
    if n < 1e-12:
        return None
    d, best, wm = d / n, None, SC.world_matrices(sc)
    for nd in SC.visible_nodes(sc, hidden):
        me = sc["meshes"].get(nd["mesh"])
        if me is None:
            continue
        m = wm[nd["id"]]
        if abs(np.linalg.det(m[:3, :3])) < 1e-15:
            continue
        inv = np.linalg.inv(m)
        lo, ld = inv[:3, :3] @ o + inv[:3, 3], inv[:3, :3] @ d
        cut = (sc.get("away") or {}).get(nd["id"])
        side = None
        size = float(np.linalg.norm(ld))              # se busca con dirección unitaria: el margen es el de siempre
        for k, p in enumerate(me["prims"]):
            hit = ray_hit(p["pos"], p["tri"], lo, ld / size, None if cut is None else cut @ m)
            if hit and cut is not None and sc.get("full"):          # por la cara del corte se ve el interior macizo: se toca ahí, no en su fondo
                a, b, c = (p["pos"][j] for j in p["tri"][hit[0]])
                away = np.asarray(cut) @ m
                down = float(away[:3] @ ld)
                if side is None:
                    side = EX.side(me["prims"])
                if down < 0 and float(np.cross(b - a, c - a) @ ld) * side > 0:
                    at = -float(away[:3] @ lo + away[3]) / down
                    if at > 0 and (best is None or at < best["dist"]):
                        n = np.asarray(cut[:3], float)
                        best = {"node": nd["id"], "prim": k, "tri": hit[0], "dist": at, "uv": np.zeros(2), "point": o + d * at, "normal": n / np.linalg.norm(n), "cap": True}
                    continue
            if hit and (best is None or hit[3] / size < best["dist"]):
                i, u, v, dist = hit
                t = p["tri"][i]
                w = np.array([1 - u - v, u, v])
                a, b, c = (m[:3, :3] @ p["pos"][j] for j in t)
                nr = np.cross(b - a, c - a)
                nr /= max(np.linalg.norm(nr), 1e-30)
                best = {"node": nd["id"], "prim": k, "tri": i, "dist": dist / size, "uv": w @ p["uv"][t],
                        "point": o + d * dist / size, "normal": -nr if nr @ d > 0 else nr}
    return best
