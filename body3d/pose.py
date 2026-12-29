"""El esqueleto y las posturas (numpy, sin Qt).

    move(f, {"elbow.L": 90, "arm_out.L": 30})    # los puntos de la figura en esa postura

Cada mando es un ángulo en grados que se entiende sin saber del esqueleto (`CONTROLS`): el codo recto es 0 y doblado del todo, 145. Lo
que no se dice se queda como en la figura de partida. Fuera de lo que dobla una persona no se pasa: se queda en el tope.

Los puntos se mueven con cuaterniones duales: con la mezcla normal de giros, el codo doblado pierde grosor.
"""
from __future__ import annotations

import functools
import math

import numpy as np

# mando: (nombre, mínimo, máximo). Los que acaban en «.» van por lado: `.L` es la izquierda de la persona.
CONTROLS = {
    "arm_out.": ("Brazo hacia fuera", 5, 170), "arm_forward.": ("Brazo hacia delante", -45, 170), "arm_turn.": ("Giro del brazo", -80, 80),
    "elbow.": ("Codo", 0, 145), "forearm_turn.": ("Giro del antebrazo", -80, 80),
    "wrist.": ("Muñeca hacia la palma", -60, 75), "fingers.": ("Dedos", 0, 85),
    "leg_out.": ("Pierna hacia fuera", -15, 45), "leg_forward.": ("Pierna hacia delante", -25, 110), "knee.": ("Rodilla", 0, 140),
    "ankle.": ("Punta del pie hacia arriba", -45, 25),
    "bend": ("Torso hacia delante", -25, 70), "side": ("Torso de lado", -30, 30), "turn": ("Giro del torso", -40, 40),
    "nod": ("Cabeza hacia delante", -35, 40), "look": ("Giro de la cabeza", -65, 65),
}
POSES = {
    "rest": ("De partida", {}),
    "stand": ("De pie", {"arm_out.": 12, "arm_forward.": 0, "elbow.": 12}),
    "open": ("Brazos abiertos", {"arm_out.": 88, "arm_forward.": 0, "elbow.": 4}),
    "flex": ("Codos doblados", {"arm_out.": 25, "arm_forward.": 10, "elbow.": 105}),
}


def clean(pose: dict | None) -> dict:
    """{mando: grados} con lado y dentro de sus topes. «elbow.» sin lado vale para los dos."""
    out = {}
    for k, v in (pose or {}).items():
        stem = k[:-1] if k.endswith((".L", ".R")) else k
        if stem not in CONTROLS:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v):
            continue
        v = min(max(v, CONTROLS[stem][1]), CONTROLS[stem][2])
        for name in ([k] if k != stem or not stem.endswith(".") else [stem + "L", stem + "R"]):
            out[name] = v
    return out


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-30)


def _rot(axis, deg: float) -> np.ndarray:
    x, y, z = _unit(np.asarray(axis, float))
    a = math.radians(deg)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def _short(a, b) -> np.ndarray:
    """El giro más corto de la dirección `a` a la `b`."""
    a, b = _unit(a), _unit(b)
    c = np.cross(a, b)
    if np.linalg.norm(c) < 1e-9:
        return np.eye(3) if a @ b > 0 else _rot(np.cross(a, [0.3, 0.5, 0.8]), 180)
    return _rot(c, math.degrees(math.atan2(np.linalg.norm(c), a @ b)))


def _signed(a, b, axis) -> float:
    axis = _unit(axis)
    return math.degrees(math.atan2(np.cross(a, b) @ axis, a @ b))


def _hinge(f, up: str, low: str, end: str, axis=None):
    """Una bisagra: (eje, cuánto está ya doblada). El eje sale del propio miembro."""
    u, d = f.joint(low) - f.joint(up), f.joint(end) - f.joint(low)
    axis = np.cross(u, d) if axis is None else np.asarray(axis, float) - _unit(u) * (np.asarray(axis, float) @ _unit(u))
    axis = _unit(axis)
    return axis, _signed(u, d, axis)


def flexion(f, v, side: str = "L") -> dict:
    """Lo que están doblados el codo y la rodilla en unos puntos ya movidos (para comprobar)."""
    def j(b):
        return v[f.base.bones[b]["head"]].mean(axis=0)
    out = {}
    for k, (a, b, c) in {"elbow": ("upperarm01", "lowerarm01", "wrist"), "knee": ("upperleg01", "lowerleg01", "foot")}.items():
        a, b, c = (j(f"{x}.{side}") for x in (a, b, c))
        out[k] = math.degrees(math.acos(np.clip(_unit(b - a) @ _unit(c - b), -1, 1)))
    return out


def _palm(f, s: str) -> tuple[np.ndarray, np.ndarray]:
    """(hacia dónde mira la palma, eje con el que la mano se cierra hacia ella)."""
    along = _unit(f.joint(f"finger3-1.{s}") - f.joint(f"wrist.{s}"))
    ax = _unit(np.cross(along, f.joint(f"finger2-1.{s}") - f.joint(f"finger5-1.{s}")))
    tip = f.joint(f"finger3-3.{s}", "tail") - f.joint(f"finger3-1.{s}")
    if ax @ tip < 0:                                                                         # los dedos, relajados, ya van hacia la palma
        ax = -ax
    return ax, np.cross(along, ax)


def _hand_fingers(f, s: str, deg: float, out: dict) -> None:
    """Cierra los dedos: la punta dobla menos que los nudillos, y el pulgar cruza por delante."""
    face, close = _palm(f, s)
    for i in range(2, 6):
        for j, k in ((1, 0.9), (2, 1.0), (3, 0.65)):
            d = _unit(f.joint(f"finger{i}-{j}.{s}", "tail") - f.joint(f"finger{i}-{j}.{s}"))
            ax = close - d * (close @ d)
            out[f"finger{i}-{j}.{s}"] = _rot(ax, deg * k)
    for j, k in ((2, 0.45), (3, 0.7)):
        d = _unit(f.joint(f"finger1-{j}.{s}", "tail") - f.joint(f"finger1-{j}.{s}"))
        across = f.joint(f"finger5-1.{s}") - f.joint(f"finger2-1.{s}")
        out[f"finger1-{j}.{s}"] = _rot(np.cross(d, _unit(across) + 0.4 * face), deg * k)


def turns(f, pose: dict) -> dict[str, np.ndarray]:
    """{hueso: giro} en los ejes del mundo de la figura de partida."""
    p, out = clean(pose), {}
    for bones, k in ((("spine05", "spine04", "spine03", "spine02", "spine01"), ("bend", "side", "turn")),
                     (("neck01", "neck02", "neck03", "head"), ("nod", None, "look"))):
        a = [p.get(x, 0.0) / len(bones) if x else 0.0 for x in k]
        if any(a):
            for b in bones:
                out[b] = _rot([0, 1, 0], a[2]) @ _rot([0, 0, 1], a[1]) @ _rot([1, 0, 0], a[0])
    for s, sg in (("L", 1.0), ("R", -1.0)):
        def g(k, default=None):
            return p.get(f"{k}.{s}", default)
        if any(g(k) is not None for k in ("arm_out", "arm_forward", "arm_turn")):
            u = f.joint(f"lowerarm01.{s}") - f.joint(f"upperarm01.{s}")
            rest_out, rest_fwd = math.degrees(math.atan2(sg * u[0], math.hypot(u[1], u[2]))), math.degrees(math.atan2(u[2], -u[1]))
            o, w = g("arm_out", rest_out), g("arm_forward", rest_fwd)
            d = _rot([1, 0, 0], -w) @ (_rot([0, 0, 1], sg * o) @ np.array([0, -1.0, 0]))
            whole = _rot(d, sg * g("arm_turn", 0.0)) @ _short(u, d)
            lift = math.degrees(math.acos(np.clip(-d[1], -1, 1))) - 45.0             # la clavícula sube con el brazo
            c = _rot([0, 0, 1], sg * (0.33 * lift if lift > 0 else 0.12 * lift))
            out[f"clavicle.{s}"] = c
            out[f"upperarm01.{s}"] = c.T @ whole
        if g("elbow") is not None:
            ax, now = _hinge(f, f"upperarm01.{s}", f"lowerarm01.{s}", f"wrist.{s}")
            out[f"lowerarm01.{s}"] = _rot(ax, g("elbow") - now)
        if g("forearm_turn"):
            d = f.joint(f"wrist.{s}") - f.joint(f"lowerarm01.{s}")
            for b in ("lowerarm02", "wrist"):
                out[f"{b}.{s}"] = _rot(d, sg * g("forearm_turn") / 2)
        if g("wrist"):
            ax = _palm(f, s)[1]
            out[f"wrist.{s}"] = out.get(f"wrist.{s}", np.eye(3)) @ _rot(ax, g("wrist"))
        if g("fingers"):
            _hand_fingers(f, s, g("fingers"), out)
        if g("leg_out") is not None or g("leg_forward") is not None:
            out[f"upperleg01.{s}"] = _rot([1, 0, 0], -g("leg_forward", 0.0)) @ _rot([0, 0, 1], sg * g("leg_out", 0.0))
        if g("knee") is not None:
            ax, now = _hinge(f, f"upperleg01.{s}", f"lowerleg01.{s}", f"foot.{s}", [1, 0, 0])
            out[f"lowerleg01.{s}"] = _rot(ax, g("knee") - now)
        if g("ankle"):
            out[f"foot.{s}"] = _rot([1, 0, 0], -g("ankle"))
    return out


def bones(f, pose: dict) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Dónde acaba cada hueso: (nombres, giros (b, 3, 3), traslados (b, 3)); un punto x va a R·x + t."""
    t, where = turns(f, pose), {}
    for b, d in f.base.bones.items():
        r0, t0 = where[d["parent"]] if d["parent"] else (np.eye(3), np.zeros(3))
        if b in t:
            h = f.joint(b)
            r0, t0 = r0 @ t[b], t0 + r0 @ (h - t[b] @ h)
        where[b] = (r0, t0)
    names = list(where)
    return names, np.array([where[b][0] for b in names]), np.array([where[b][1] for b in names])


@functools.lru_cache(maxsize=2)
def _weights(b) -> tuple[np.ndarray, np.ndarray]:
    """Por punto, los huesos que lo mueven y cuánto, en dos tablas."""
    names = {n: i for i, n in enumerate(b.bones)}
    p = np.concatenate([i for i, _w in b.weights.values()] + [b.loose])
    h = np.concatenate([np.full(len(i), names[n]) for n, (i, _w) in b.weights.items()] + [np.full(len(b.loose), names["root"])]).astype(np.int64)
    w = np.concatenate([w for _i, w in b.weights.values()] + [np.ones(len(b.loose))])
    o = np.lexsort((-w, p))
    p, h, w = p[o], h[o], w[o]
    n = np.bincount(p, minlength=len(b.v))
    k = np.arange(len(p)) - np.repeat(np.cumsum(n) - n, n)
    ih, iw = np.zeros((len(b.v), n.max()), np.int64), np.zeros((len(b.v), n.max()))
    ih[p, k], iw[p, k] = h, w
    return ih, iw


def _quat(r: np.ndarray) -> np.ndarray:
    """Matrices de giro a cuaterniones (w, x, y, z)."""
    out = np.zeros((len(r), 4))
    for i, m in enumerate(r):
        k = np.array([[m[0, 0] - m[1, 1] - m[2, 2], 0, 0, 0], [m[0, 1] + m[1, 0], m[1, 1] - m[0, 0] - m[2, 2], 0, 0],
                      [m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], m[2, 2] - m[0, 0] - m[1, 1], 0],
                      [m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], np.trace(m)]]) / 3
        _w, v = np.linalg.eigh(k)
        out[i] = v[[3, 0, 1, 2], 3]
    return out


def _mul(a, b):
    w, v, x, u = a[..., :1], a[..., 1:], b[..., :1], b[..., 1:]
    return np.concatenate([w * x - np.sum(v * u, -1, keepdims=True), w * u + x * v + np.cross(v, u)], axis=-1)


UPPER = ("arm_", "elbow.", "forearm_", "wrist.", "fingers.", "neck", "head")                # doblarlo no cambia en qué se apoya el cuerpo


def some(f, pose: dict | None, ids: np.ndarray) -> np.ndarray:
    """Solo esos puntos, donde los pone `move`: para seguir un arrastre sin mover la figura entera."""
    k = clean(pose)
    if not all(x.startswith(UPPER) for x in k):
        return move(f, pose)[ids]
    feet = np.nonzero(f.v[:f.base.nb, 1] < f.v[:f.base.nb, 1].min() + 60)[0]
    return move(f, pose, np.concatenate([feet, ids]), len(feet))[len(feet):]


def move(f, pose: dict | None = None, ids: np.ndarray | None = None, low: int = 0) -> np.ndarray:
    """Todos los puntos de la figura en esa postura, con lo más bajo del cuerpo en y = 0. Con `ids`, solo esos, y lo más bajo está en los
    primeros `low` (`some`)."""
    at = f.v if ids is None else f.v[ids]
    if not clean(pose):
        return at.copy()
    _n, r, t = bones(f, pose)
    ih, iw = _weights(f.base)
    if ids is not None:
        ih, iw = ih[ids], iw[ids]
    q = _quat(r)
    dual = _mul(np.concatenate([np.zeros((len(t), 1)), t], axis=1), q) / 2
    a = q[ih]
    s = np.where(np.sum(a * a[:, :1], axis=-1) < 0, -1.0, 1.0) * iw                          # todos por el camino corto
    a, d = np.einsum("nk,nkj->nj", s, a), np.einsum("nk,nkj->nj", s, dual[ih])
    ln = np.linalg.norm(a, axis=1, keepdims=True)
    a, d = a / ln, d / ln
    w, u = a[:, :1], a[:, 1:]
    v = at + 2 * np.cross(u, np.cross(u, at) + w * at)
    v += 2 * (w * d[:, 1:] - d[:, :1] * u + np.cross(u, d[:, 1:]))
    v[:, 1] -= v[:f.base.nb if ids is None else low, 1].min()
    return v
