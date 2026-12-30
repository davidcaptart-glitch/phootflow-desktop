"""El esqueleto de una figura (Animate): 17 huesos, cuánto arrastra cada uno a la piel, y la figura en una postura. Sin Qt.

    doc["rigs"][objeto] = {"joints": {articulación: [x, y, z]}}         en mm y en los ejes del propio objeto, en reposo

Lo que dobla cada hueso son tres giros en grados (`TURN`): adelante y atrás (`x`), hacia fuera (`z`) y sobre sí mismo (`y`), en los ejes de la figura, que mira a
+Z. Así una postura vale para otra figura. El reparto de la piel no se guarda: sale de la malla y los huesos, y se recuerda mientras no cambien.
La piel se dobla con cuaternios duales: los codos y los hombros no se aplastan al girar."""
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np

from render3d import scene as SC

# articulación: (nombre, de cuál cuelga, dónde cae en una figura de pie, en partes de su alto y de medio ancho de brazos)
JOINTS = {
    "hips": ("Cadera", None), "waist": ("Cintura", "hips"), "chest": ("Pecho", "waist"), "neck": ("Cuello", "chest"), "head": ("Cabeza", "neck"),
    "shoulder_l": ("Hombro izquierdo", "chest"), "elbow_l": ("Codo izquierdo", "shoulder_l"), "wrist_l": ("Muñeca izquierda", "elbow_l"),
    "shoulder_r": ("Hombro derecho", "chest"), "elbow_r": ("Codo derecho", "shoulder_r"), "wrist_r": ("Muñeca derecha", "elbow_r"),
    "hip_l": ("Cadera izquierda", "hips"), "knee_l": ("Rodilla izquierda", "hip_l"), "ankle_l": ("Tobillo izquierdo", "knee_l"),
    "hip_r": ("Cadera derecha", "hips"), "knee_r": ("Rodilla derecha", "hip_r"), "ankle_r": ("Tobillo derecho", "knee_r"),
    "top": ("Coronilla", "head"), "hand_l": ("Punta de la mano izquierda", "wrist_l"), "hand_r": ("Punta de la mano derecha", "wrist_r"),
    "toe_l": ("Punta del pie izquierdo", "ankle_l"), "toe_r": ("Punta del pie derecho", "ankle_r"),
}
# hueso: (nombre, articulación en la que gira, hasta dónde llega). El hueso se llama como lo que mueve.
BONES = {
    "hips": ("Cadera", "hips", "waist"), "waist": ("Cintura", "waist", "chest"), "chest": ("Pecho", "chest", "neck"), "neck": ("Cuello", "neck", "head"), "head": ("Cabeza", "head", "top"),
    "arm_l": ("Brazo izquierdo", "shoulder_l", "elbow_l"), "forearm_l": ("Antebrazo izquierdo", "elbow_l", "wrist_l"), "hand_l": ("Mano izquierda", "wrist_l", "hand_l"),
    "arm_r": ("Brazo derecho", "shoulder_r", "elbow_r"), "forearm_r": ("Antebrazo derecho", "elbow_r", "wrist_r"), "hand_r": ("Mano derecha", "wrist_r", "hand_r"),
    "thigh_l": ("Muslo izquierdo", "hip_l", "knee_l"), "shin_l": ("Pierna izquierda", "knee_l", "ankle_l"), "foot_l": ("Pie izquierdo", "ankle_l", "toe_l"),
    "thigh_r": ("Muslo derecho", "hip_r", "knee_r"), "shin_r": ("Pierna derecha", "knee_r", "ankle_r"), "foot_r": ("Pie derecho", "ankle_r", "toe_r"),
}
ORDER = tuple(BONES)
UP = {b: next((k for k in BONES if BONES[k][1] == JOINTS[BONES[b][1]][1]), None) for b in BONES}
TURN = ("x", "z", "y")
COARSE = 20000                                                                           # puntos a partir de los que el reparto va por trozos
_skins: OrderedDict = OrderedDict()


def other(name: str) -> str:
    """El del otro lado; los del medio, ellos mismos."""
    return name[:-2] + {"_l": "_r", "_r": "_l"}[name[-2:]] if name[-2:] in ("_l", "_r") else name


# ------------------------------------------------------------------ la malla del objeto, entera y en sus ejes
def parts(sc: dict, root: str) -> list[tuple]:
    """[(nodo, su matriz hasta el objeto)] de lo que hay dentro, con malla."""
    wm = SC.world_matrices(sc)
    back = np.linalg.inv(np.asarray(wm[root], float))
    inside = set(SC.children(sc, [root]))
    return [(n, back @ np.asarray(wm[n["id"]], float)) for n in sc["nodes"] if n["id"] in inside and n.get("mesh")]


def points(sc: dict, root: str) -> np.ndarray:
    out = [np.asarray(p["pos"], float) @ m[:3, :3].T + m[:3, 3] for n, m in parts(sc, root) for p in sc["meshes"][n["mesh"]]["prims"]]
    return np.concatenate(out) if out else np.zeros((0, 3))


def guess(sc: dict, root: str) -> dict | None:
    """Dónde caen las articulaciones de una figura de pie que mira a +Z. Es una propuesta: la persona las corrige. None si no parece de pie."""
    p = points(sc, root)
    if len(p) < 50:
        return None
    lo, hi = p.min(0), p.max(0)
    h = hi[1] - lo[1]
    if h <= 0 or h < .8 * (hi[0] - lo[0]) or h < 1.2 * (hi[2] - lo[2]):
        return None
    y = lambda k: lo[1] + h * k
    band = lambda a, b: p[(p[:, 1] >= y(a)) & (p[:, 1] <= y(b))]
    trunk = band(.52, .62)
    mid = float(np.median((band(.85, 1.0))[:, 0]))                                  # la cabeza dice dónde está el medio
    depth = float(np.median(trunk[:, 2])) if len(trunk) else float((lo[2] + hi[2]) / 2)
    out = {"hips": (mid, .52, depth), "waist": (mid, .59, depth), "chest": (mid, .70, depth), "neck": (mid, .825, depth), "head": (mid, .87, depth), "top": (mid, 1.0, depth)}
    out = {k: [x, y(a), z] for k, (x, a, z) in out.items()}
    for side, s in (("_l", 1), ("_r", -1)):                                         # su izquierda cae a +X
        far = (p[:, 0] - mid) * s
        tip = p[far >= far.max() - .015 * h]
        hand = np.median(tip, axis=0)
        shoulder = np.array([mid + s * .105 * h, y(.80), depth])
        low = p[(far > .8 * far.max()) & (p[:, 1] < shoulder[1])]
        if len(low) and far.max() < .36 * h:                                        # brazos bajados: la mano es lo más bajo de ese lado, no lo que más sobresale
            hand = np.median(low[low[:, 1] <= low[:, 1].min() + .02 * h], axis=0)
        way = hand - shoulder
        out.update({"shoulder" + side: shoulder, "elbow" + side: shoulder + way * .42, "wrist" + side: shoulder + way * .80, "hand" + side: hand})
        leg = band(0, .06)
        leg = leg[(leg[:, 0] - mid) * s > 0]
        foot = np.median(leg, axis=0) if len(leg) else np.array([mid + s * .06 * h, y(0), depth])
        ankle = np.array([foot[0], y(.045), min(foot[2], depth)])
        hip = np.array([mid + s * .05 * h, y(.50), depth])
        out.update({"hip" + side: hip, "ankle" + side: ankle, "knee" + side: hip + (ankle - hip) * .5 + [0, 0, .008 * h],
                    "toe" + side: np.array([foot[0], y(.01), float(leg[:, 2].max()) if len(leg) else depth + .08 * h])})
    return {"joints": {k: [round(float(v), 3) for v in out[k]] for k in JOINTS}}


def clean(rigs, roots: set) -> dict:
    """Los esqueletos que valen: enteros, con números, y de algo que sigue en la escena."""
    out = {}
    for rid, r in rigs.items() if isinstance(rigs, dict) else ():
        j = r.get("joints") if isinstance(r, dict) else None
        if rid in roots and isinstance(j, dict) and all(isinstance(j.get(k), (list, tuple)) and len(j[k]) == 3 and
                                                         all(isinstance(v, (int, float)) and math.isfinite(v) for v in j[k]) for k in JOINTS):
            out[rid] = {**{k: v for k, v in r.items() if k != "move" or isinstance(v, dict)}, "joints": {k: [float(v) for v in j[k]] for k in JOINTS}}
    return out


def mirrored(rig: dict, joint: str) -> dict:
    """El otro lado, como este: solo lo que cuelga del centro de la figura."""
    j = dict(rig["joints"])
    if other(joint) != joint:
        x, y, z = j[joint]
        j[other(joint)] = [2 * j["hips"][0] - x, y, z]
    return {**rig, "joints": j}


# ------------------------------------------------------------------ cuánto arrastra cada hueso
def _near(p: np.ndarray, n: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Lo lejos que queda un hueso de cada punto. Un hueso que cae por fuera de la piel (el del brazo, visto desde el costado) cuenta como cuatro veces más lejos."""
    d = b - a
    t = np.clip((p - a) @ d / max(float(d @ d), 1e-12), 0, 1)
    way = a + t[:, None] * d - p
    far = np.linalg.norm(way, axis=1)
    return far * np.where(np.einsum("ij,ij->i", way, n) > .1 * far, 4.0, 1.0)


def _normals(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    n = np.zeros_like(p)
    f = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    for i in range(3):
        np.add.at(n, t[:, i], f)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def _welded(pos: np.ndarray, size: float) -> tuple:
    """Los puntos repetidos, como uno: las costuras de color o de dibujo no se abren."""
    q = np.round(pos / max(size * 1e-5, 1e-9)).astype(np.int64)
    _u, first, back = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return first, back.reshape(-1)


def _median(p: np.ndarray, e: np.ndarray) -> float:
    return max(float(np.median(np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1))), 1e-9)


def _spread(w: np.ndarray, e: np.ndarray, long: float, reach: float, times: int = 0) -> np.ndarray:
    """Suaviza por la piel: cada punto, a medias con la media de sus vecinos."""
    a, b = np.concatenate([e[:, 0], e[:, 1]]), np.concatenate([e[:, 1], e[:, 0]])
    order = np.argsort(a, kind="stable")
    a, b = a[order], b[order]
    many = np.bincount(a, minlength=len(w))
    has = many > 0
    at = np.searchsorted(a, np.flatnonzero(has))
    for _ in range(times or int(np.clip((reach / long) ** 2, 4, 200))):
        got = w.copy()
        got[has] = np.add.reduceat(w[b], at, axis=0) / many[has, None]
        w = .5 * w + .5 * got
    return w


def weights(pos: np.ndarray, tri: np.ndarray, rig: dict) -> np.ndarray:
    """(puntos, 17): lo que tira cada hueso de cada punto; suma 1. Manda el hueso más cercano y se suaviza por la piel, no por el aire: un brazo pegado al cuerpo
    no se lo lleva."""
    j = {k: np.asarray(v, float) for k, v in rig["joints"].items()}
    size = float(np.linalg.norm(j["top"] - (j["ankle_l"] + j["ankle_r"]) / 2)) or 1.0
    first, back = _welded(pos, size)
    p, t = pos[first], back[np.asarray(tri, np.int64)]
    n = _normals(p, t)
    d = np.stack([_near(p, n, j[a], j[b]) for _n, a, b in BONES.values()], 1)
    w = np.zeros_like(d)
    w[np.arange(len(p)), d.argmin(1)] = 1.0
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = np.unique(np.sort(e[e[:, 0] != e[:, 1]], 1), axis=0)
    if not len(e):
        return w[back]
    reach = .035 * size                                                                  # el paso de un hueso a otro mide unos centímetros, sea cual sea la malla
    if len(p) <= COARSE:
        w = _spread(w, e, _median(p, e), reach)
    else:                                                                                # una malla muy fina: primero por trozos de un centímetro, y de ahí a sus puntos
        h = .012 * size
        cell = np.column_stack([np.floor(p / h).astype(np.int64), w.argmax(1)])
        _u, mine = np.unique(cell, axis=0, return_inverse=True)
        mine = mine.reshape(-1)
        many = np.bincount(mine)[:, None]
        mean = lambda v: np.stack([np.bincount(mine, v[:, i]) for i in range(v.shape[1])], 1) / many
        cp, cw = mean(p), mean(w)
        ce = mine[e]
        ce = np.unique(np.sort(ce[ce[:, 0] != ce[:, 1]], 1), axis=0)
        cw = _spread(cw, ce, _median(cp, ce), reach)
        near_ = np.tile(np.arange(len(cp))[:, None], (1, 9))                             # cada trozo, con los que tiene al lado
        a, b = np.concatenate([ce[:, 0], ce[:, 1]]), np.concatenate([ce[:, 1], ce[:, 0]])
        o = np.argsort(a, kind="stable")
        a, b = a[o], b[o]
        nth = np.arange(len(a)) - np.searchsorted(a, a)
        near_[a[nth < 8], nth[nth < 8] + 1] = b[nth < 8]
        for q in range(0, len(p), 50000):
            ids = near_[mine[q:q + 50000]]
            k = np.maximum(0, 1 - np.linalg.norm(cp[ids] - p[q:q + 50000, None], axis=2) / (2.5 * h)) ** 2 + 1e-6
            w[q:q + 50000] = np.einsum("ij,ijk->ik", k, cw[ids]) / k.sum(1, keepdims=True)
        w = _spread(w, e, 1.0, 1.0, 3)
    keep = np.argsort(w, 1)[:, -4:]                                                      # cuatro huesos por punto bastan
    out = np.zeros_like(w)
    np.put_along_axis(out, keep, np.take_along_axis(w, keep, 1), 1)
    return (out / out.sum(1, keepdims=True))[back]


# ------------------------------------------------------------------ la postura
def rotation(turn) -> np.ndarray:
    """De los tres giros a una matriz: primero sobre sí mismo, luego hacia fuera y por último adelante y atrás."""
    x, z, y = (math.radians(float(v)) for v in turn)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return (np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]))


def turns(r: np.ndarray) -> list[float]:
    """Al revés que `rotation`."""
    z = math.asin(max(-1.0, min(1.0, float(r[0, 1]) * -1)))
    if math.cos(z) > 1e-6:
        x, y = math.atan2(r[2, 1], r[1, 1]), math.atan2(r[0, 2], r[0, 0])
    else:
        x, y = math.atan2(-r[1, 2], r[2, 2]), 0.0
    return [math.degrees(v) for v in (x, z, y)]


def solve(rig: dict, pose: dict) -> dict:
    """{hueso: matriz 4×4 que lleva lo de reposo a su sitio}. `pose` = {hueso: [x, z, y] en grados, "move": [x, y, z] en mm}; lo que falta, recto."""
    j, out = rig["joints"], {}
    for b in ORDER:
        c, m = np.asarray(j[BONES[b][1]], float), np.eye(4)
        r = rotation(pose.get(b) or (0, 0, 0))
        m[:3, :3], m[:3, 3] = r, c - r @ c
        if UP[b] is not None:
            m = out[UP[b]] @ m
        elif pose.get("move"):
            m[:3, 3] += np.asarray(pose["move"], float)
        out[b] = m
    return out


def joints(rig: dict, pose: dict) -> dict:
    """{articulación: dónde está en esa postura}, en los ejes del objeto."""
    ms, out = solve(rig, pose), {}
    of = {a: b for b, (_n, a, _z) in BONES.items()} | {z: b for b, (_n, _a, z) in BONES.items() if z in ("top", "hand_l", "hand_r", "toe_l", "toe_r")}
    for k, v in rig["joints"].items():
        m = ms[of[k]]
        out[k] = m[:3, :3] @ np.asarray(v, float) + m[:3, 3]
    return out


def _quats(ms: np.ndarray) -> tuple:
    """Cuaternios duales (parte real, parte dual) de matrices rígidas."""
    r, t = ms[:, :3, :3], ms[:, :3, 3]
    q = np.empty((len(ms), 4))
    for i, m in enumerate(r):
        k = np.array([m[0, 0] + m[1, 1] + m[2, 2], m[0, 0] - m[1, 1] - m[2, 2], m[1, 1] - m[0, 0] - m[2, 2], m[2, 2] - m[0, 0] - m[1, 1]])
        n = int(k.argmax())
        s = math.sqrt(max(k[n] + 1, 1e-12)) * 2
        q[i] = ((s / 4, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s), ((m[2, 1] - m[1, 2]) / s, s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s),
                ((m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s), ((m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4))[n]
    w, v = q[:, :1], q[:, 1:]
    return q, .5 * np.concatenate([-(t * v).sum(1, keepdims=True), w * t + np.cross(t, v)], 1)


def bend(pos: np.ndarray, nrm, w: np.ndarray, ms: dict) -> tuple:
    """Los puntos (y sus normales) en la postura."""
    q, d = _quats(np.stack([ms[b] for b in ORDER]))
    lead = q[w.argmax(1)]
    sign = np.where(lead @ q.T < 0, -1.0, 1.0) * w                                     # todos por el camino corto respecto al que más tira
    a, b = sign @ q, sign @ d
    n = np.linalg.norm(a, axis=1, keepdims=True)
    a, b = a / n, b / n
    s, v = a[:, :1], a[:, 1:]
    turn = lambda x: x + 2 * np.cross(v, np.cross(v, x) + s * x)
    t = 2 * (s * b[:, 1:] - b[:, :1] * v + np.cross(v, b[:, 1:]))
    return turn(pos) + t, None if nrm is None else turn(nrm)


def _skin(sc: dict, root: str, rig: dict) -> list[tuple]:
    """[(nodo, su matriz, [(trozo, puntos y normales en los ejes del objeto, reparto)])], recordado mientras no cambien la malla ni los huesos. El reparto se hace
    con la figura entera: si no, se abriría donde cambia de color."""
    ps = parts(sc, root)
    prims = [(n, m, p) for n, m in ps for p in sc["meshes"][n["mesh"]]["prims"]]
    key = (root, tuple((id(p["pos"]), m.tobytes()) for _n, m, p in prims), repr(rig["joints"]))
    got = _skins.get(key)
    if got is None or any(a is not p["pos"] for a, (_n, _m, p) in zip(got[0], prims)):
        pos, nrm, tri, at = [], [], [], 0
        for _n, m, p in prims:
            pos.append(np.asarray(p["pos"], float) @ m[:3, :3].T + m[:3, 3])
            q = p.get("nrm")
            if q is not None:
                q = np.asarray(q, float) @ np.linalg.inv(m[:3, :3])
                q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
            nrm.append(q)
            tri.append(np.asarray(p["tri"], np.int64) + at)
            at += len(pos[-1])
        w = np.split(weights(np.concatenate(pos), np.concatenate(tri), rig), np.cumsum([len(p) for p in pos])[:-1]) if prims else []
        got = _skins[key] = ([p["pos"] for _n, _m, p in prims], list(zip(pos, nrm, w)))
        while len(_skins) > 6:
            _skins.popitem(last=False)
    _skins.move_to_end(key)
    rest = iter(got[1])
    return [(n, m, [(p, *next(rest)) for p in sc["meshes"][n["mesh"]]["prims"]]) for n, m in ps]


def bent(sc: dict, root: str, rig: dict, pose: dict) -> tuple[dict, dict]:
    """(mallas nuevas, {objeto: su malla}) de esa figura en esa postura; nada si está recta. La escena no se toca."""
    if not any(any(v) for v in pose.values()):
        return {}, {}
    ms, meshes, on = solve(rig, pose), {}, {}
    for n, m, own in _skin(sc, root, rig):
        back, prims = np.linalg.inv(m), []
        for pr, p, q, w in own:
            p, q = bend(p, q, w, ms)
            if q is not None:
                q = q @ m[:3, :3]
                q = (q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)).astype(np.asarray(pr["nrm"]).dtype)
            prims.append({**pr, "pos": (p @ back[:3, :3].T + back[:3, 3]).astype(np.asarray(pr["pos"]).dtype), "nrm": q})
        on[n["id"]] = f"{n['mesh']}~{n['id']}"
        meshes[on[n["id"]]] = {**sc["meshes"][n["mesh"]], "prims": prims}
    return meshes, on


def posed(sc: dict, root: str, rig: dict, pose: dict) -> dict:
    """La escena con esa figura en esa postura."""
    meshes, on = bent(sc, root, rig, pose)
    return {**sc, "meshes": {**sc["meshes"], **meshes}, "nodes": [{**n, "mesh": on[n["id"]]} if n["id"] in on else n for n in sc["nodes"]]} if on else sc


# ------------------------------------------------------------------ arrastrar una mano o un pie
PULL = {"hand_l": ("arm_l", "forearm_l"), "hand_r": ("arm_r", "forearm_r"), "foot_l": ("thigh_l", "shin_l"), "foot_r": ("thigh_r", "shin_r")}


def pull(rig: dict, pose: dict, end: str, to) -> dict:
    """La postura con esa muñeca o ese tobillo en `to` (ejes del objeto); si no llega, lo más cerca que puede. El codo o la rodilla se queda del lado en que ya
    estaba, y si iba recto, el codo dobla hacia atrás y la rodilla hacia delante."""
    up, low = PULL[end]
    now, ms = joints(rig, pose), solve(rig, pose)
    a, b, c = (now[k] for k in (BONES[up][1], BONES[low][1], BONES[low][2]))
    la, lb = np.linalg.norm(b - a), np.linalg.norm(c - b)
    to = np.asarray(to, float)
    way = to - a
    d = float(np.linalg.norm(way))
    if d < 1e-6 or la < 1e-6 or lb < 1e-6:
        return pose
    way = way / d
    d = min(max(d, abs(la - lb) + 1e-3 * (la + lb)), (la + lb) * .9995)
    frame = ms[UP[up]][:3, :3]
    line = (c - a) / max(float(np.linalg.norm(c - a)), 1e-9)
    side = (b - a) - line * ((b - a) @ line)                                              # hacia dónde dobla ahora, llevado a la dirección nueva
    side = _between(line, way) @ side
    side = side - way * (side @ way)
    if np.linalg.norm(side) < .05 * la:
        hint = frame @ np.array([0, 0, -1.0 if end.startswith("hand") else 1.0])
        side = hint - way * (hint @ way)
        if np.linalg.norm(side) < 1e-6:
            side = np.cross(way, [1.0, 0, 0])
    side = side / np.linalg.norm(side)
    k = (la * la + d * d - lb * lb) / (2 * d)
    elbow = a + way * k + side * math.sqrt(max(0.0, la * la - k * k))
    out = dict(pose)
    for bone, was, want in ((up, b - a, elbow - a), (low, None, a + way * d - elbow)):
        r = solve(rig, out)[bone][:3, :3]
        if was is None:
            j = joints(rig, out)
            was = j[BONES[low][2]] - j[BONES[low][1]]
        base = solve(rig, out)[UP[bone]][:3, :3]
        out[bone] = turns(base.T @ _between(was, want) @ r)
    return out


def _between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """El giro más corto que lleva una dirección a otra."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -1 + 1e-9:
        n = np.cross(a, [1.0, 0, 0] if abs(a[0]) < .9 else [0, 1.0, 0])
        n /= np.linalg.norm(n)
        return 2 * np.outer(n, n) - np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def flipped(pose: dict) -> dict:
    """La misma postura del otro lado."""
    out = {}
    for b, v in pose.items():
        out[other(b)] = [v[0], -v[1], -v[2]] if b != "move" else [-v[0], v[1], v[2]]
    return out
