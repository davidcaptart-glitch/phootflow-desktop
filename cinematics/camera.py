"""Por dónde va la cámara (sin Qt): la toma de RENDER que toca en cada instante.

El recorrido es el de `render3d.motion.along`: una curva suave que pasa por todos los puntos. Aquí se decide **cuándo** está en cada uno: la curva de
tiempo del plano se respeta y, a la vez, cada punto se cumple a su hora exacta."""
from __future__ import annotations

import math

import numpy as np

import cinematics.model as M
import motion.moves as MV
from render3d import motion as MO
from render3d import scene as SC
from render3d import shots as SH

_boxes: dict = {}                                  # primitiva → (ella, sus ocho esquinas)


def as_shot(doc: dict, s: dict, k: dict) -> dict:
    """La toma de `render3d.shots` de un punto del plano."""
    return SH.clean({"id": s["id"], "name": s["name"], "size": [doc["w"], doc["h"]], **s["look"], **{n: k[n] for n in M.LENS}})


# ------------------------------------------------------------------ cuándo
def _slopes(x: list[float]) -> list[float]:
    """Pendientes de una curva que pasa por (x[i], i) sin volver nunca atrás (Fritsch–Carlson)."""
    d = [1 / (b - a) for a, b in zip(x, x[1:])]
    m = [d[0], *(2 * a * b / (a + b) for a, b in zip(d, d[1:])), d[-1]]
    return m


def _through(x: list[float], v: float) -> float:
    """El valor de esa curva en `v`; fuera, sigue recta."""
    n, m = len(x), _slopes(x)
    if v <= x[0]:
        return (v - x[0]) * m[0]
    if v >= x[-1]:
        return n - 1 + (v - x[-1]) * m[-1]
    i = next(i for i in range(n - 1) if v <= x[i + 1])
    h = x[i + 1] - x[i]
    u = (v - x[i]) / h
    return (2 * u**3 - 3 * u**2 + 1) * i + (u**3 - 2 * u**2 + u) * h * m[i] + (3 * u**2 - 2 * u**3) * (i + 1) + (u**3 - u**2) * h * m[i + 1]


def progress(s: dict, t) -> float:
    """En qué punto del recorrido va (0 = el primero, 1 = el segundo…). Antes del primero, quieta en él; después del último, igual."""
    ks = s["keys"]
    a, b = float(ks[0]["t"]), float(ks[-1]["t"])
    t = float(t)
    if len(ks) == 1 or t <= a:
        return 0.0
    if t >= b:
        return float(len(ks) - 1)
    x = [MV.ease(s["ease"], (float(k["t"]) - a) / (b - a)) for k in ks]
    e = s["ease"]
    if any(q - p < 1e-6 for p, q in zip(x, x[1:])):       # una curva que va y viene no puede cumplir las horas: se cumplen las horas
        x, e = [(float(k["t"]) - a) / (b - a) for k in ks], "linear"
    return _through(x, MV.ease(e, (t - a) / (b - a)))


# ------------------------------------------------------------------ dónde
def _corners(p: dict) -> np.ndarray:
    got = _boxes.get(id(p))
    if got is None or got[0] is not p["pos"]:
        lo, hi = p["pos"].min(axis=0), p["pos"].max(axis=0)
        if len(_boxes) > 4000:
            _boxes.clear()
        got = _boxes[id(p)] = (p["pos"], np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]))
    return got[1]


def box(sc: dict, nid: str, wm: dict | None = None) -> tuple[np.ndarray, np.ndarray] | None:
    """La caja en el mundo de un objeto con lo que lleva dentro. Rápida: se pregunta en cada fotograma."""
    wm = wm or SC.world_matrices(sc)
    ids, pts = SC.children(sc, [nid]), []
    for n in sc["nodes"]:
        if n["id"] in ids and n["mesh"] in sc["meshes"]:
            pts += [(_corners(p) @ np.asarray(wm[n["id"]], float).T)[:, :3] for p in sc["meshes"][n["mesh"]]["prims"] if len(p["pos"])]
    if not pts:
        return None
    q = np.concatenate(pts)
    return q.min(axis=0), q.max(axis=0)


def center(sc: dict, nid: str) -> np.ndarray | None:
    b = box(sc, nid) if nid else None
    return None if b is None else (b[0] + b[1]) / 2


def aim_at(view: dict, point) -> dict:
    """La misma cámara, desde el mismo sitio, mirando a ese punto."""
    c = SH.ViewCamera()
    c.restore(view)
    d = c.eye() - np.asarray(point, float)
    dist = float(np.linalg.norm(d))
    if dist < 1e-6:
        return view
    yaw = math.degrees(math.atan2(d[0], d[2]))
    c.yaw = yaw + 360 * round((c.yaw - yaw) / 360)
    c.pitch = max(-89.9, min(89.9, math.degrees(math.asin(max(-1.0, min(1.0, d[1] / dist))))))
    c.target, c.dist = np.asarray(point, float).copy(), dist
    return c.state()


def look(doc: dict, s: dict, t, sc: dict | None = None) -> dict:
    """La toma de un plano cuando lleva `t`. `sc` = la escena en ese instante, para mirar o enfocar a un objeto."""
    ks = [as_shot(doc, s, k) for k in s["keys"]]
    out = MO.along(ks, progress(s, t)) if len(ks) > 1 else ks[0]
    if sc is not None:
        p = center(sc, s["aim"])
        if p is not None:
            out["view"] = aim_at(out["view"], p)
        p = center(sc, s["focus_on"])
        if p is not None:
            out["focus"] = [float(v) for v in p]
    return out


def at(doc: dict, t, sc: dict | None = None) -> dict | None:
    """La toma que se ve en ese instante del proyecto."""
    got = M.shot_at(doc, t)
    return got and look(doc, got[0], got[1], sc)


def path(doc: dict, s: dict, sc: dict | None = None, n: int = 48) -> np.ndarray:
    """Por dónde pasa la cámara, en mm: para dibujar el recorrido."""
    if len(s["keys"]) < 2:
        return np.array([SH.camera(look(doc, s, 0, sc)).eye()])
    a, b = float(s["keys"][0]["t"]), float(s["keys"][-1]["t"])
    ks = [as_shot(doc, s, k) for k in s["keys"]]
    return np.array([SH.camera(MO.along(ks, progress(s, a + (b - a) * i / n))).eye() for i in range(n + 1)])
