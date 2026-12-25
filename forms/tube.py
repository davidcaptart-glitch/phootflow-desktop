"""Un tubo a lo largo de un recorrido, en datos (sin Qt ni OCCT): por dónde pasa su centro, tramo a tramo, y si cabe.

Operación `tube`: {"op": new/add/cut, "diameter", "wall": grosor (None = macizo), "bend": radio de los codos, medido en el centro del tubo, "bends": {esquina: otro
radio}} y el recorrido, uno de los dos:
- "points": [[x, y, z]…] en el espacio (cada número, también una cuenta); la esquina n es el punto n, contando desde 1. "closed" = vuelve al primero.
- "helix": una hélice, una espiral o una trenza (`forms.helix`).
- "sketch": un croquis de rectas, arcos y curvas libres seguidos (`lines` = los elegidos; sin él, todos); la esquina es «e1~e2». Un círculo o un contorno cerrado da un aro.

Cada esquina entre dos rectas se redondea. Un tramo es {"name", "kind": line/arc/curve, "a", "b"} y, si es arco, "c", "n" (eje) y "angle" (> 0); una curva libre lleva
"at" = [[punto, dirección, curvatura]…] repartidos por igual, y su "long". Los puntos, con "smooth", se unen con una sola curva suave.
El recorrido vale también para el barrido de cualquier forma (`forms.sweep`).
"""
from __future__ import annotations

import math

import numpy as np

from sketch2d import geom as GE
from sketch2d import model as SK

from . import params as PA

FLAT = 1e-9                                            # radianes: menos que esto no es una esquina
TOL = 1e-6                                             # mm


def mm(v: float) -> str:
    return f"{v:.4g}".replace(".", ",")


def _fail(text: str, p=None, **info):
    e = ValueError(text)
    if info:
        e.info = info                                  # por qué no sale, para poder ofrecer el arreglo
    e.where = None if p is None else [float(x) for x in p]
    raise e


def _len(v) -> float:
    return float(np.linalg.norm(v))


def resolve(f: dict, vals: dict, solved: dict | None = None) -> dict:
    """Lo que necesita el motor: medidas y tramos. `solved` = el croquis resuelto, si va por uno. `ValueError` si no cabe."""
    def size(v, what):
        n = PA.number(v, vals)
        if not math.isfinite(n) or n <= 0:
            raise ValueError(f"{what} tiene que ser mayor que cero")
        return n
    d = size(f["diameter"], "El diámetro")
    wall = None if f.get("wall") in (None, "") else size(f["wall"], "El grosor")
    if wall is not None and wall >= d / 2 - TOL:
        raise ValueError(f"Con {mm(wall)} mm de grosor, un tubo de {mm(d)} mm no tiene hueco: como mucho {mm(d / 2)} mm, o hazlo macizo")
    own = {str(k): size(v, "El radio del codo") for k, v in (f.get("bends") or {}).items()}
    base = None if f.get("bend") in (None, "") else size(f["bend"], "El radio del codo")
    legs, closed = way_of(f, vals, solved)
    segs = _rounded(legs, closed, d, base, own)
    _bent(segs, d)
    _clear(segs, closed, d)
    return {"diameter": d, "wall": wall, "path": [_plain(s) for s in segs], "closed": closed, "length": sum(length(s) for s in segs)}


def way_of(f: dict, vals: dict, solved: dict | None) -> tuple[list, bool]:
    """Los tramos del recorrido de una operación, aún con sus esquinas, y si vuelve al principio."""
    if f.get("helix"):
        from . import helix
        return [helix.leg(f["helix"], vals)], False
    if solved is not None:
        return _sketched(solved, f.get("lines"))
    return _spatial(f.get("points") or [], vals, bool(f.get("closed")), bool(f.get("smooth")))


def _bent(segs: list, d: float) -> None:
    """¿Cabe el tubo en lo más cerrado de cada curva libre?"""
    for s in segs:
        if s["kind"] == "curve":
            k = np.linalg.norm(s["_d"][3], axis=1)
            i = int(np.argmax(k))
            if k[i] * d / 2 > 1 - 1e-6:
                _fail(f"La curva tiene {mm(1 / k[i])} mm de radio y un tubo de {mm(d)} mm necesita más de {mm(d / 2)}: ábrela o usa un tubo más fino", s["_d"][1][i])


def free_leg(name: str, point, tangent, t0: float, t1: float, breaks=(), most: int = 400, side=None) -> dict:
    """Un tramo de curva libre a partir de su punto y su derivada (en 3D) en función de `t`. `side` = hacia dónde mira un lado de la forma; sin él, la forma no gira sola."""
    cuts = sorted({t0, t1, *breaks})
    ts = np.concatenate([np.linspace(a, b, max(60, 1200 // (len(cuts) - 1)))[: None if b == cuts[-1] else -1] for a, b in zip(cuts, cuts[1:])])
    P, D = np.array([point(t) for t in ts], float), np.array([tangent(t) for t in ts], float)
    M = np.array([np.linalg.norm(tangent(t)) for t in (ts[1:] + ts[:-1]) / 2])
    v = np.linalg.norm(D, axis=1)
    L = np.concatenate([[0.0], np.cumsum(np.diff(ts) * (v[1:] + v[:-1] + 4 * M) / 6)])       # Simpson
    whole = float(L[-1])
    if whole < TOL:
        raise ValueError("Una curva del recorrido no mide nada")
    if v.min() < 1e-9 * v.max():
        i = int(np.argmin(v))
        _fail("La curva del recorrido tiene un pico: suavízala", P[i])
    T = D / v[:, None]
    turn = np.linalg.norm(np.diff(T, axis=0), axis=1)
    if turn.max() > 0.2:
        _fail("La curva del recorrido tiene un pico: suavízala", P[int(np.argmax(turn))])
    K = np.gradient(T, L, axis=0)
    n = int(min(most, max(8, math.ceil(turn.sum() / math.radians(7)), math.ceil(np.linalg.norm(K, axis=1).max() * whole / 0.16))))
    n += n % 2
    at = np.linspace(0, whole, n + 1)
    pick = lambda A: np.stack([np.interp(at, L, A[:, i]) for i in range(3)], 1)  # noqa: E731
    tt = np.interp(at, L, ts)
    p, t, k = np.array([point(x) for x in tt], float), np.array([tangent(x) for x in tt], float), pick(K)
    t /= np.linalg.norm(t, axis=1)[:, None]
    at = [[list(map(float, q)) for q in x] for x in zip(p, t, k)]
    return {"name": name, "kind": "curve", "a": P[0], "b": P[-1], "long": whole, "at": at, "_d": (L, P, T, K), **({"sides": [list(map(float, side(x))) for x in tt]} if side else {})}


def through(points: list, closed: bool, name: str = "t1") -> dict:
    """Una curva suave por esos puntos (cúbica, de curvatura continua)."""
    P = np.array(points + (points[:1] if closed else []), float)
    u = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1) ** 0.5)])      # centrípeta: sin lazos
    h, n = np.diff(u), len(P)
    A, B, d = np.zeros((n, n)), np.zeros((n, 3)), np.diff(P, axis=0) / np.diff(u)[:, None]
    for i in range(1, n - 1):
        A[i, i - 1:i + 2] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        B[i] = 6 * (d[i] - d[i - 1])
    if closed:
        A[0, 0], A[0, 1], A[0, n - 2] = 2 * (h[-1] + h[0]), h[0], h[-1]
        B[0] = 6 * (d[0] - d[-1])
        A[n - 1, 0], A[n - 1, n - 1] = 1, -1
    else:
        A[0, 0] = A[n - 1, n - 1] = 1
    m = np.linalg.solve(A, B)

    def seg(t):
        i = min(max(int(np.searchsorted(u, t, "right")) - 1, 0), n - 2)
        return i, u[i + 1] - t, t - u[i]

    def point(t):
        i, a, b = seg(t)
        q = h[i]
        return (m[i] * a ** 3 + m[i + 1] * b ** 3) / (6 * q) + (P[i] / q - m[i] * q / 6) * a + (P[i + 1] / q - m[i + 1] * q / 6) * b

    def tangent(t):
        i, a, b = seg(t)
        q = h[i]
        return (m[i + 1] * b * b - m[i] * a * a) / (2 * q) + (P[i + 1] - P[i]) / q - (m[i + 1] - m[i]) * q / 6
    return {**free_leg(name, point, tangent, 0.0, float(u[-1]), [float(x) for x in u[1:-1]]), "corner": ""}


def length(s: dict) -> float:
    if s["kind"] == "curve":
        return s["long"]
    return math.dist(s["a"], s["b"]) if s["kind"] == "line" else math.dist(s["a"], s["c"]) * s["angle"]


def _spatial(points: list, vals: dict, closed: bool, smooth: bool = False) -> tuple[list, bool]:
    if any(not isinstance(p, (list, tuple)) or len(p) != 3 for p in points):
        raise ValueError("Cada punto del recorrido lleva tres medidas: x, y, z")
    ps = [np.array([PA.number(c, vals) for c in p], float) for p in points]
    if not all(np.isfinite(p).all() for p in ps):
        raise ValueError("Un punto del recorrido no es un número válido")
    n = len(ps)
    if n < (3 if closed else 2):
        raise ValueError(f"El recorrido necesita al menos {'tres' if closed else 'dos'} puntos")
    out = []
    for i in range(n if closed else n - 1):
        a, b = ps[i], ps[(i + 1) % n]
        if _len(b - a) < TOL:
            _fail(f"Los puntos {i + 1} y {(i + 1) % n + 1} del recorrido son el mismo", a)
        out.append({"name": f"t{i + 1}", "kind": "line", "a": a, "b": b, "corner": str((i + 1) % n + 1)})
    if smooth and n > 2:
        return [through([list(p) for p in ps], closed)], closed
    return out, closed


def _sketched(sk: dict, pick) -> tuple[list, bool]:
    """Las rectas y arcos del croquis, puestos en fila."""
    have = {e["id"]: e for e in sk["entities"]}
    if pick and any(k not in have for k in pick):
        e = ValueError("Una línea del recorrido ya no existe")
        e.code = "lost"
        raise e
    es = [have[k] for k in pick] if pick else [e for e in sk["entities"] if e["type"] != "point" and not e.get("construction")]
    if not es:
        raise ValueError("El croquis no tiene ninguna línea que seguir")
    at = lambda k: np.array([*SK.xy(sk, k), 0.0], float)  # noqa: E731
    up, down = np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, -1.0])
    if any(e["type"] == "circle" for e in es):
        if len(es) > 1:
            raise ValueError("El recorrido tiene un círculo y algo más: elige solo lo que va seguido")
        c = at(es[0]["c"])
        a = c + [es[0]["r"], 0, 0]
        return [{"name": es[0]["id"], "kind": "arc", "a": a, "b": a, "c": c, "n": up, "angle": 2 * math.pi, "corner": ""}], True
    legs = []
    for e in es:
        if e["type"] == "line":
            legs.append({"name": e["id"], "kind": "line", "a": at(e["a"]), "b": at(e["b"])})
            continue
        if e["type"] != "arc":
            cv = GE.curve(sk, e)
            legs.append(free_leg(e["id"], lambda t, c=cv: (*c.point(t), 0.0), lambda t, c=cv: (*c.tangent(t), 0.0), cv.t0, cv.t1, cv.breaks()))
            if _len(legs[-1]["a"] - legs[-1]["b"]) < 1e-5:
                if len(es) > 1:
                    raise ValueError("El recorrido tiene una curva cerrada y algo más: elige solo lo que va seguido")
                if _len(_way(legs[-1], "a") - _way(legs[-1], "b")) > 1e-5:
                    _fail("La curva cerrada del recorrido tiene un pico donde se junta: suavízala", legs[-1]["a"])
                return [{**legs[-1], "corner": ""}], True
            continue
        a, b, c, n = at(e["s"]), at(e["e"]), at(e["c"]), up if e.get("ccw", True) else down
        legs.append({"name": e["id"], "kind": "arc", "a": a, "b": b, "c": c, "n": n, "angle": _sweep(a - c, b - c, n)})
    near = lambda p, q: _len(p - q) < 1e-5  # noqa: E731
    ends = [(i, k, s[k]) for i, s in enumerate(legs) for k in "ab"]
    touch = {(i, k): [j for j, _m, q in ends if (j, _m) != (i, k) and near(p, q)] for i, k, p in ends}
    for (i, k), js in touch.items():
        if len(js) > 1:
            _fail("El recorrido se ramifica: un tubo va por un solo camino", legs[i][k])
    free = [(i, k) for (i, k), js in touch.items() if not js]
    if len(free) > 2:
        raise ValueError("El recorrido está partido: hay líneas que no se tocan")
    i, k = min(free) if free else (0, "a")
    out, left = [], dict(enumerate(legs))
    while i is not None:
        s = left.pop(i)
        out.append(s if k == "a" else _back(s))
        p = out[-1]["b"]
        i, k = next(((j, m) for j, x in left.items() for m in "ab" if near(x[m], p)), (None, "a"))
    if left:
        raise ValueError("El recorrido está partido: hay líneas que no se tocan")
    closed = not free
    for s, nxt in zip(out, out[1:] + (out[:1] if closed else [])):
        s["corner"] = "~".join(sorted((s["name"], nxt["name"])))
    out[-1].setdefault("corner", "")
    return out, closed


def _sweep(p, q, n) -> float:
    t = math.atan2(float(np.dot(np.cross(p, q), n)), float(np.dot(p, q))) % (2 * math.pi)
    return t if t > 1e-12 else 2 * math.pi


def _back(s: dict) -> dict:
    s = {**s, "a": s["b"], "b": s["a"]}
    if s["kind"] == "arc":
        s["n"] = -s["n"]
    elif s["kind"] == "curve":
        L, P, T, K = s["_d"]
        s["_d"] = (L[-1] - L[::-1], P[::-1], -T[::-1], K[::-1])
        s["at"] = [[p, [-x for x in t], k] for p, t, k in reversed(s["at"])]
    return s


def _way(s: dict, end: str):
    """Hacia dónde va el recorrido en esa punta del tramo."""
    if s["kind"] == "curve":
        return s["_d"][2][0 if end == "a" else -1]
    v = s["b"] - s["a"] if s["kind"] == "line" else np.cross(s["n"], s[end] - s["c"])
    return v / _len(v)


def _rounded(legs: list, closed: bool, d: float, base, own: dict, sharp: bool = False) -> list:
    """Los tramos con sus codos puestos. Dice qué codo no cabe y cuánto como mucho. `sharp` = las esquinas entre rectas se quedan en pico."""
    n, out = len(legs), [dict(s) for s in legs]
    bends, eaten = {}, [0.0] * n
    pairs = [(i, (i + 1) % n) for i in range(n if closed and n > 1 else n - 1)]
    names = set()
    for i, j in pairs:
        s, t = legs[i], legs[j]
        u, v = _way(s, "b"), _way(t, "a")
        turn = math.atan2(_len(np.cross(u, v)), float(np.dot(u, v)))
        names.add(s["corner"])
        if turn < 1e-6:
            continue
        p = s["b"]
        if turn > math.pi - 1e-6:
            _fail("El recorrido vuelve sobre sí mismo: ahí no cabe ningún codo", p)
        if {s["kind"], t["kind"]} != {"line"}:
            _fail("Hay un pico donde empieza o acaba una curva: haz que siga a lo de antes", p)
        if sharp:
            continue
        r = own.get(s["corner"], base)
        if r is None:
            _fail("Falta el radio de los codos", p)
        if r <= d / 2 + TOL:
            _fail(f"Un codo de {mm(r)} mm es demasiado cerrado para un tubo de {mm(d)} mm: tiene que pasar de {mm(d / 2)} mm", p)
        k = math.tan(turn / 2)
        bends[(i, j)] = (r, turn, k, u, v)
        eaten[i] += r * k
        eaten[j] += r * k
    for k in own:
        if k not in names:
            raise ValueError("Un codo con su propio radio ya no está en el recorrido")
    for (i, j), (r, turn, k, u, v) in bends.items():
        for m in (i, j):
            room = _len(legs[m]["b"] - legs[m]["a"])
            if eaten[m] > room + TOL:
                most = r * room / eaten[m]                     # si todos los codos de ese tramo se cierran por igual
                _fail(f"Un codo de {mm(r)} mm no cabe: el tramo mide {mm(room)} mm y los codos ocupan {mm(eaten[m])} mm. "
                      + (f"Como mucho, {mm(math.floor(most * 100) / 100)} mm" if most > d / 2 else "Alarga el tramo o usa un tubo más fino"), legs[i]["b"], why="bend", most=math.floor(most * 100) / 100)
    for s in out:
        if s["kind"] == "arc" and math.dist(s["a"], s["c"]) <= d / 2 + TOL:
            _fail(f"Un arco de {mm(math.dist(s['a'], s['c']))} mm de radio es demasiado cerrado para un tubo de {mm(d)} mm: tiene que pasar de {mm(d / 2)} mm", s["a"])
    path = []
    for i, s in enumerate(out):
        for (a, b), (r, turn, k, u, v) in bends.items():
            if a == i:
                s["b"] = legs[i]["b"] - u * r * k
            if b == i:
                s["a"] = legs[i]["a"] + v * r * k
        if s["kind"] != "line" or _len(s["b"] - s["a"]) > TOL:
            path.append(s)
        got = next(((key, x) for key, x in bends.items() if key[0] == i), None)
        if got:
            (_i, j), (r, turn, k, u, v) = got
            axis = np.cross(u, v)
            axis = axis / _len(axis)
            p = legs[i]["b"]
            a, b = p - u * r * k, p + v * r * k
            path.append({"name": f"{s['name']}~{legs[j]['name']}", "kind": "arc", "a": a, "b": b, "c": a + np.cross(axis, u) * r, "n": axis, "angle": turn})
    return path


def _plain(s: dict) -> dict:
    return {k: [float(x) for x in v] if isinstance(v, np.ndarray) else v for k, v in s.items() if k != "corner" and k[0] != "_"}


def spot(s: dict, t):
    """Los puntos del tramo a `t` mm de su principio (uno por fila)."""
    t = np.atleast_1d(np.asarray(t, float))[:, None]
    if s["kind"] == "curve":
        L, P, *_ = s["_d"]
        return np.stack([np.interp(t[:, 0], L, P[:, i]) for i in range(3)], 1)
    a = np.array(s["a"])
    if s["kind"] == "line":
        return a + (np.array(s["b"]) - a) / length(s) * t
    c, n = np.array(s["c"]), np.array(s["n"])
    x = a - c
    w = t / _len(x)
    return c + np.cos(w) * x + np.sin(w) * np.cross(n, x)


def _clear(segs: list, closed: bool, d: float) -> None:
    """¿Se toca el tubo consigo mismo? Dos sitios separados más de media vuelta de su propio grueso por el recorrido no pueden estar a menos de un diámetro.
    (Con los codos ya comprobados, más cerca que eso nunca se tocan.)"""
    ls = [length(s) for s in segs]
    whole, near = sum(ls), math.pi * d / 2
    if whole <= near:
        return
    step = max(d / 6, whole / 4000)
    pos, pts, who = [], [], []
    at = 0.0
    for i, (s, n) in enumerate(zip(segs, ls)):
        t = np.linspace(0, n, max(2, math.ceil(n / step) + 1))
        pts.append(spot(s, t))
        pos.append(at + t)
        who += [i] * len(t)
        at += n
    P, A = np.concatenate(pts), np.concatenate(pos)
    best = (math.inf, 0, 0)
    for k in range(0, len(P), 500):
        far = np.abs(A[k:k + 500, None] - A[None])
        if closed:
            far = np.minimum(far, whole - far)
        dist = np.linalg.norm(P[k:k + 500, None] - P[None], axis=2)
        dist[far < near] = math.inf
        i = int(np.argmin(dist))
        m = float(dist.flat[i])
        if m < best[0]:
            best = (m, k + i // dist.shape[1], i % dist.shape[1])
    gap, i, j = best
    if gap > d + step:
        return
    starts = np.cumsum([0.0, *ls])
    a, b = A[i] - starts[who[i]], A[j] - starts[who[j]]       # y ahora, afinando alrededor
    w = step
    for _k in range(12):
        ta, tb = (np.clip(np.linspace(x - w, x + w, 9), 0, ls[who[q]]) for x, q in ((a, i), (b, j)))
        dist = np.linalg.norm(spot(segs[who[i]], ta)[:, None] - spot(segs[who[j]], tb)[None], axis=2)
        far = np.abs((starts[who[i]] + ta)[:, None] - (starts[who[j]] + tb)[None])
        dist[(np.minimum(far, whole - far) if closed else far) < near] = math.inf
        if not np.isfinite(dist).any():
            break
        m = int(np.argmin(dist))
        a, b, gap, w = float(ta[m // 9]), float(tb[m % 9]), min(gap, float(dist.flat[m])), w / 3
    if gap < d - 1e-4:
        _fail(f"El tubo se cruza consigo mismo: dos partes del recorrido pasan a {mm(gap)} mm y el tubo mide {mm(d)} mm", spot(segs[who[i]], a)[0])
