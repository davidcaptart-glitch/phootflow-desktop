"""Mechanics, lo que se dice y se mide de un mecanismo (sin Qt): sus uniones, los límites propios de este rodaje, por dónde pasa una pieza, hacia dónde
gira el motor y cuánto hueco queda entre dos piezas. No sabe nada de planos ni de cámaras: solo del documento y de sus motores.

Solo mide movimiento y distancia: no calcula fuerzas ni si aguanta."""
from __future__ import annotations

import math
from fractions import Fraction as F

import numpy as np

import cinematics.anim as A
import cinematics.camera as C
import engineering.clash as CL
import engineering.mech as X
import cinematics.model as M
from render3d import scene as SC

KINDS = {"fixed": "Fija", "gear": "Engrane", "angle": "Ángulo", "faces": "Cara con cara", "axes": "Eje con eje"}      # los nombres de FORMS
AROUND = 24                                            # puntos del recorrido por segundo, como mucho
NEAR = 200.0                                           # mm: más lejos no se busca el hueco


# ------------------------------------------------------------------ uniones y límites
def joints(doc: dict) -> list[dict]:
    """[{"kind", "names", "nodes", "teeth"}] de todo lo unido, como llegó de FORMS."""
    out = []
    for mid, c in doc["mechs"].items():
        m = X.get(c)
        rows = [("fixed", a, b) for a, b in c["tied"]] + [(j.type, j.a, j.b) for j in m.joints if j.type != "fixed"]
        for kind, a, b in rows:
            out.append({"kind": kind, "title": KINDS.get(kind, "Unión"), "names": [m.names.get(a, ""), m.names.get(b, "")], "nodes": [X.node_of(doc, mid, k) for k in (a, b)],
                        "teeth": [c["wheels"][k]["teeth"] for k in (a, b)] if kind == "gear" else None})
    return out


def limits(doc: dict, nid: str) -> tuple | None:
    """(desde, hasta) que vale ahora, contado desde el reposo; None en cada lado sin tope."""
    d = X.driver_of(doc, nid)
    return None if d is None else (d["lo"], d["hi"])


def set_limits(doc: dict, nid: str, lo: float | None, hi: float | None) -> None:
    """Un límite para este rodaje, sin tocar el ensamblaje de FORMS. Puede estrechar los topes de FORMS, nunca abrirlos. (None, None) = los de FORMS."""
    got, d = X.find(doc, nid), X.driver_of(doc, nid)
    if d is None:
        raise M.CinemaError("Esa pieza no puede moverse con un motor.")
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    c = {k: v for k, v in doc["mechs"][got[0]].items() if k != "sig"}
    own = {k: v for k, v in c.get("own", {}).items() if k != d["id"]}
    if lo is not None or hi is not None:
        own[d["id"]] = [None if lo is None else min(0.0, float(lo)), None if hi is None else max(0.0, float(hi))]
    c.pop("own", None)
    doc["mechs"][got[0]] = X.signed({**c, **({"own": own} if own else {})})


def is_own(doc: dict, nid: str) -> bool:
    got, d = X.find(doc, nid), X.driver_of(doc, nid)
    return d is not None and d["id"] in doc["mechs"][got[0]].get("own", {})


# ------------------------------------------------------------------ por dónde pasa y hacia dónde gira
def _world(sc: dict, nid: str) -> np.ndarray:
    return np.asarray(SC.world_matrices(sc)[nid], float)


def tip(sc: dict, nid: str, axis=None) -> np.ndarray | None:
    """El punto de la pieza que más lejos llega de su eje (o de su centro), en sus propios ejes."""
    n = next((n for n in sc["nodes"] if n["id"] == nid), None)
    if n is None or n["mesh"] not in sc["meshes"]:
        return None
    pts = np.concatenate([p["pos"] for p in sc["meshes"][n["mesh"]]["prims"]]).astype(float)
    w = _world(sc, nid)
    q = pts @ w[:3, :3].T + w[:3, 3]
    p, d = axis if axis is not None else (q.mean(axis=0), None)
    v = q - p
    if d is not None:
        v = v - np.outer(v @ d, d)
    return pts[int(np.argmax((v * v).sum(axis=1)))]


def trace(doc: dict, sc: dict, nid: str) -> dict | None:
    """Lo que recorre la punta de una pieza en todo el rodaje: {"way" (n × 3), "length", "size" (ancho, alto, fondo)} en mm. None si no se mueve."""
    total = M.duration(doc)
    if not total or nid not in {n["id"] for n in sc["nodes"]}:
        return None
    n = max(2, min(400, int(float(total) * AROUND)))
    ts = [total * F(i, n) for i in range(n + 1)]
    ws = [_world(A.pose(doc, sc, min(t, total - M.frame_dur(doc))), nid) for t in ts]
    turn = next((w @ np.linalg.inv(ws[0]) for w in ws if np.abs(w - ws[0]).max() > 1e-3), None)
    if turn is None:
        return None
    ax = _axis(turn)
    p = tip(sc if np.allclose(ws[0], _world(sc, nid)) else A.pose(doc, sc, 0), nid, ax)
    if p is None:
        return None
    way = np.array([w[:3, :3] @ p + w[:3, 3] for w in ws])
    return {"way": way, "length": float(np.linalg.norm(np.diff(way, axis=0), axis=1).sum()), "size": tuple(float(v) for v in np.ptp(way, axis=0))}


def _axis(m: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """(punto, dirección) alrededor de los que gira ese cambio; None si solo corre."""
    R = m[:3, :3]
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    if np.linalg.norm(v) < 1e-6:
        return None
    return np.linalg.lstsq(np.eye(3) - R, m[:3, 3], rcond=None)[0], v / np.linalg.norm(v)


def arrow(doc: dict, sc: dict, tr: dict, t) -> dict | None:
    """La flecha del motor, donde está la pieza a esa hora: {"way" (n × 3, acaba en la punta), "top": dónde va su etiqueta}."""
    d = X.driver_of(doc, tr["on"])
    if d is None or len(tr["keys"]) < 2:
        return None
    way = 1 if tr["keys"][-1]["amount"] >= tr["keys"][0]["amount"] else -1
    now = A.value(tr, t)["amount"]
    a, b = (X.matrices(doc, {tr["on"]: v}).get(tr["on"], np.eye(4)) for v in (now, now + 2.0 * way))
    n = next((n for n in sc["nodes"] if n["id"] == tr["on"]), None)
    if n is None or np.allclose(a, b):                                         # ya está en su tope
        a, b = (X.matrices(doc, {tr["on"]: v}).get(tr["on"], np.eye(4)) for v in (now - 2.0 * way, now))
    if n is None or np.allclose(a, b):
        return None
    up = SC.world_matrices(sc).get(n.get("parent"))
    up = np.eye(4) if up is None else np.asarray(up, float)
    step = up @ b @ np.linalg.inv(a) @ np.linalg.inv(up)
    box = C.box(sc, tr["on"])
    if box is None:
        return None
    mid, half = (box[0] + box[1]) / 2, (box[1] - box[0]) / 2
    ax = _axis(step)
    if ax is None:
        go = step[:3, 3] / max(np.linalg.norm(step[:3, 3]), 1e-9)
        size = float(np.abs(half) @ np.abs(go))
        return {"way": np.array([mid + go * size * k for k in np.linspace(1.15, 2.2, 12)]), "top": mid + np.array([0, half[1], 0])}
    p, d3 = ax
    c = p + d3 * float((mid - p) @ d3)
    out = float(np.abs(half) @ np.abs(d3))
    side = np.sign(d3[1]) or 1.0                                              # por la cara de arriba, que es la que se ve
    c = c + d3 * side * out * 1.02
    q = np.array(tip(sc, tr["on"], ax), float)
    w = _world(sc, tr["on"])
    r = w[:3, :3] @ q + w[:3, 3] - p
    rad = 1.14 * float(np.linalg.norm(r - d3 * (r @ d3)))
    u = np.cross(d3, [0.0, 0.0, 1.0] if abs(d3[2]) < .9 else [1.0, 0.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(d3, u)
    return {"way": np.array([c + rad * (u * math.cos(k) + v * math.sin(k)) for k in np.linspace(math.radians(100), math.radians(250), 40)]), "top": c}


# ------------------------------------------------------------------ medir
def gap(doc: dict, sc: dict, a: str, b: str, stop=lambda: False, now=None) -> dict:
    """El hueco entre dos objetos: {"now": mm a la hora `now`, "least": el menor de todo el rodaje, "at": cuándo}. 0 = se tocan; None = más de `NEAR`, o sin forma cerrada ("why")."""
    from sculpt import exact
    lib = exact._lib()
    if lib is None:
        raise M.CinemaError("En este equipo no se puede medir el hueco: falta una parte del programa.")
    by = {n["id"]: n for n in sc["nodes"]}
    try:
        solid = {k: CL._solid(lib, sc, by[k]) for k in (a, b)}
    except (KeyError, ValueError, RuntimeError):
        solid = {}
    if len(solid) < 2 or any(v is None for v in solid.values()):
        return {"now": None, "least": None, "at": None, "why": "No se puede medir: la forma de una de las dos no está cerrada."}

    def one(t) -> float | None:
        s = A.pose(doc, sc, t)
        x, y = (solid[k].transform(_world(s, k)[:3]) for k in (a, b))
        g = float(x.min_gap(y, NEAR))
        return None if g >= NEAR - 1e-6 else g
    here = one(M.T(now or 0))
    frames = M.frames(doc)
    f, best = M.frame_dur(doc), (math.inf, None)
    step = max(1, frames // 48)

    def look(ks) -> None:
        nonlocal best
        for k in ks:
            if stop():
                return
            g = one(f * k)
            if g is not None and g < best[0] - 1e-9:
                best = g, k
    look(range(0, max(1, frames), step))
    if best[1] is not None and step > 1:                                      # y fotograma a fotograma alrededor del más cercano
        look(range(max(0, best[1] - step + 1), min(frames, best[1] + step)))
    return {"now": here, "least": None if best[1] is None else best[0], "at": None if best[1] is None else f * best[1], "why": ""}
