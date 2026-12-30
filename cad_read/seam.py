"""Las costuras: en XT un cilindro entero son dos aros sueltos; OCCT quiere una línea que los una y un vértice en cada aro.

`sew(pieza)` cambia la pieza neutra: parte (para las dos caras a la vez) las aristas donde cae la costura y une los dos aros en
un solo contorno. La línea de la costura es exacta: una recta, un arco o el propio perfil. No quita ni añade caras.
"""
from __future__ import annotations

import copy

import numpy as np

from . import geom as G
from .errors import CadError, untrusted

N = 33                                  # muestras por arista para contar vueltas
TAU = 2 * np.pi
ROUND = ("cylinder", "cone", "sphere", "torus", "revolution", "extrusion")


def lumps(part: dict) -> list[dict]:
    """Un cuerpo de varios trozos separados (`lump` de cada cara) → una pieza neutra por trozo, con sus aristas y vértices."""
    kinds = sorted({f["lump"] for f in part["faces"]})
    if len(kinds) < 2:
        return [part]
    out = []
    for k in kinds:
        faces = [f for f in part["faces"] if f["lump"] == k]
        es = {i: n for n, i in enumerate(sorted({i for f in faces for q in f["loops"] if isinstance(q, list) for i, _ in q}))}
        ends = {v for i in es for v in (part["edges"][i]["a"], part["edges"][i]["b"]) if v is not None}
        vs = {v: n for n, v in enumerate(sorted(ends | {q["vertex"] for f in faces for q in f["loops"] if isinstance(q, dict)}))}
        out.append({**part, "vertices": [part["vertices"][v] for v in vs],
                    "edges": [{**(e := part["edges"][i]), "a": vs.get(e["a"]), "b": vs.get(e["b"])} for i in es],
                    "faces": [{**f, "loops": [{"vertex": vs[q["vertex"]]} if isinstance(q, dict) else [[es[i], w] for i, w in q]
                                              for q in f["loops"]]} for f in faces]})
    return out


@untrusted
def sew(part: dict) -> dict:
    for f in part["faces"]:
        # la punta suelta de un cono la pone la costura; una línea que va y vuelve dentro de la cara no separa nada
        f["loops"] = [z for q in f["loops"] if not isinstance(q, dict) and (z := _no_slits(q))]
    for i, e in enumerate(part["edges"]):
        if e["a"] is None and e["curve"]["type"] == "bspline":              # un aro libre: su principio, donde empieza la curva
            e["a"] = e["b"] = _vertex(part, G.curve_points(e["curve"], _range(e["curve"])[0])[0])
    for i, e in enumerate(list(part["edges"])):
        if e["a"] != e["b"] and _looped(e["curve"]):                        # una arista que pasa por donde la curva cerrada empieza
            a, b = (_param(e["curve"], part["vertices"][k]["p"]) for k in ((e["b"], e["a"]) if e["flip"] else (e["a"], e["b"])))
            lo, hi = _range(e["curve"])
            if b < a and b - lo > 1e-9 * (hi - lo) and hi - a > 1e-9 * (hi - lo):
                _split(part, i, _vertex(part, G.curve_points(e["curve"], lo)[0]))
    for f in part["faces"]:
        s = f["surface"]
        if s["type"] in ROUND and f["loops"] and (s["type"] != "extrusion" or c_round(s["curve"]) or _looped(s["curve"])):
            _face(part, f)
    for e in part["edges"]:
        if e["a"] is None:
            e["a"] = e["b"] = _vertex(part, G.curve_points(e["curve"], 0.0)[0])
    for i, e in enumerate(part["edges"]):
        t = span(part, i)
        e["t"] = [min(t), max(t)]
    for f in part["faces"]:
        _reach(part, f)
    return part


def _reach(part, f) -> None:
    """Si una cara se sale del borde de su superficie, se la prolonga: el archivo cuenta con que sigue recta y el motor de sólidos
    la seguiría a su manera."""
    s = f["surface"]
    base = s["base"] if s["type"] == "offset" else s
    if base["type"] != "bspline" or s.get("spine"):
        return
    pts = []
    for loop in f["loops"]:
        for i, _ in loop if isinstance(loop, list) else ():
            e = part["edges"][i]
            pts.append(G.curve_points(e["curve"], np.linspace(*e["t"], 9)))
    if not pts:
        return
    uv, _ = G.foot(base, np.concatenate(pts))
    lo, hi = np.array([[base[w][0], base[w][-1]] for w in ("uknots", "vknots")]).T
    uv = np.where((uv < lo - 1e-6 * (hi - lo)) | (uv > hi + 1e-6 * (hi - lo)), uv, np.clip(uv, lo, hi))
    if np.all((uv >= lo) & (uv <= hi)):
        return
    more = G.longer(base, uv)
    if more is None:
        raise CadError("unknown", "una cara fuera del borde de su superficie")
    f["surface"] = {**s, "base": more} if s["type"] == "offset" else more


def _no_slits(loop: list) -> list:
    k = 0
    while len(loop) > 1 and k < len(loop):
        if loop[k][0] == loop[k - 1][0] and loop[k][1] != loop[k - 1][1]:
            loop, k = [q for j, q in enumerate(loop) if j not in (k, (k - 1) % len(loop))], 0
        else:
            k += 1
    return loop


def _vertex(part, p) -> int:
    part["vertices"].append({"p": [float(x) for x in p], "tol": 0.0})
    return len(part["vertices"]) - 1


def _range(c) -> tuple[float, float]:
    f = G.flat_knots(c)
    return f[c["degree"]], f[-c["degree"] - 1]


def _param(c, p) -> float:
    p = np.asarray(p, float)
    d = p - np.asarray(c.get("p", (0, 0, 0)), float)
    if c["type"] == "line":
        return float(d @ np.array(c["d"]))
    if c["type"] == "bspline":
        return float(G.nearest(c, p[None])[0])
    _, _, x, y = G._axes(c)
    return float(np.arctan2(d @ y / c.get("r2", c["r"]), d @ x / c["r"]))


def span(part, i: int) -> tuple[float, float]:
    """Los parámetros de una arista en su curva, de principio a fin (al revés si va contra ella)."""
    e = part["edges"][i]
    c, closed = e["curve"], c_round(e["curve"])
    if e["a"] is None:
        t = (0.0, TAU)
    elif e["a"] == e["b"] and c["type"] == "bspline":
        t = _range(c)
    else:
        a, b = (_param(c, part["vertices"][k]["p"]) for k in ((e["b"], e["a"]) if e["flip"] else (e["a"], e["b"])))
        if closed and b <= a + 1e-9:
            b += TAU
        elif b <= a and _looped(c):     # el principio y el fin de una curva cerrada son el mismo punto
            lo, hi = _range(c)
            a, b = (lo, b) if hi - a < b - lo else (a, hi)
        t = (a, b)
    return (t[1], t[0]) if e["flip"] else t


def _looped(c) -> bool:
    return c["type"] == "bspline" and bool(np.linalg.norm(np.subtract(*G.curve_points(c, np.array(_range(c))))) < 1e-4)


def c_round(c) -> bool:
    return c["type"] in ("circle", "ellipse")


def _walk(part, loop):
    """Puntos de un contorno, en su sentido: uno por fila, y de qué arista y parámetro sale cada uno."""
    pts, src = [], []
    for i, ahead in loop:
        a, b = span(part, i)
        t = np.linspace(*((a, b) if ahead else (b, a)), N)
        pts.append(G.curve_points(part["edges"][i]["curve"], t))
        src += [(i, float(x)) for x in t]
    return np.concatenate(pts), src


def _angles(s, pts) -> dict:
    """Las vueltas que se pueden dar: alrededor del eje y, en un toro, alrededor del tubo."""
    if s["type"] == "extrusion":        # la vuelta, por el parámetro del perfil, mirado a lo largo de la extrusión
        c, d = s["curve"], G.unit(np.array(s["d"], float))
        if c_round(c):
            p, (_, _, x, y) = np.array(c["p"]), G._axes(c)
            m = np.linalg.solve(np.stack([x * c["r"], y * c.get("r2", c["r"]), d], 1), (pts - p).T)
            return {"u": np.arctan2(m[1], m[0])}
        q = np.array(c["poles"])
        lo, hi = _range(c)
        t = G.nearest({**c, "poles": (q - np.outer(q @ d, d)).tolist()}, pts - np.outer(pts @ d, d))
        return {"u": _wrap((t - lo) / (hi - lo) * TAU)}
    p, a = np.array(s["p"]), np.array(s["axis"])
    if "x" not in s:
        s["x"] = _across(a)
    x = np.array(s["x"])
    d = pts - p
    out = {"u": np.arctan2(d @ np.cross(a, x), d @ x)}
    if s["type"] == "torus":
        h = d @ a
        out["v"] = np.arctan2(h, np.linalg.norm(d - h[:, None] * a, axis=1) - s["r"])
    return out


def _across(a) -> list:
    k = np.eye(3)[int(np.argmin(np.abs(a)))]
    return G.unit(np.cross(a, k)).tolist()


def _wrap(x):
    return (x + np.pi) % TAU - np.pi


def _turns(ang) -> int:
    return int(round(float(np.sum(_wrap(np.diff(ang, append=ang[:1])))) / TAU))


def _face(part, f) -> None:
    s = f["surface"] = copy.deepcopy(f["surface"])
    walks = [_walk(part, q)[0] for q in f["loops"]]
    if s["type"] == "sphere":
        _aim(s, f, walks)
    ang = [_angles(s, w) for w in walks]
    for way in ang[0]:
        turns = [0 if _through_tip(part, s, q) else _turns(a[way]) for q, a in zip(f["loops"], ang)]
        around = [k for k, t in enumerate(turns) if t]
        if not around:
            continue
        if any(abs(turns[k]) > 1 for k in around) or len(around) > 2 or sum(turns) and len(around) == 2:
            raise CadError("unknown", f"cara de {s['type']} con {len(around)} aros")
        if len(around) == 1 and (way != "u" or s["type"] not in ("cone", "sphere", "revolution")):
            raise CadError("unknown", f"cara de {s['type']} con un solo aro")
        _join(part, f, s, way, around, [a[way] for a in ang])
        return


def _through_tip(part, s, loop) -> bool:
    """Un contorno que pasa por la punta de un cono no lo rodea: ahí no hay ángulo y el salto parecería media vuelta."""
    if s["type"] != "cone":
        return False
    tip = np.array(s["p"]) - np.array(s["axis"]) * s["r"] * s["cos"] / s["sin"]
    ends = [part["edges"][i][k] for i, _ in loop for k in ("a", "b")]
    return any(v is not None and np.linalg.norm(np.array(part["vertices"][v]["p"]) - tip) < 1e-5 for v in ends)


def _aim(s, f, walks) -> None:
    """El eje de una esfera es libre: se pone para que la cara no pase por un polo, o para que el aro lo rodee."""
    c = np.array(s["p"])
    w = walks[0] - c
    m = np.sum(np.cross(w, np.roll(w, -1, 0)), 0) * (-1 if f["flip"] else 1)
    if np.linalg.norm(m) < 1e-9 * s["r"] ** 2:
        return
    m = G.unit(m)
    if len(walks) == 1 and (w @ m).min() > 0.05 * s["r"]:           # menos de media esfera: la cara, en el ecuador
        s["axis"] = _across(m)
        s["x"] = (-m).tolist()
    else:
        s["axis"], s["x"] = m.tolist(), _across(m)


def _join(part, f, s, way, around, ang) -> None:
    rest = [a for k, a in enumerate(ang) if k not in around]
    wants = []                                                     # donde ya hay vértices, para no partir de más
    for k in around:
        for i, ahead in f["loops"][k]:
            v = part["edges"][i]["a"]
            if v is not None:
                wants.append(float(_angles(s, np.array([part["vertices"][v]["p"]]))[way][0]))
    wants = [0.0] if s["type"] == "extrusion" else [*wants, 0.0, *np.linspace(-np.pi, np.pi, 37)]    # su perfil empieza donde empieza
    at = next((u for u in wants if all(_once(ang[k], u) for k in around) and all(_clear(a, u) for a in rest)), None)
    if at is None:
        raise CadError("unknown", f"no hay sitio para la costura de una cara de {s['type']}")
    ends = []
    for k in around:
        ends.append(_cut(part, f, k, s, way, at))
    _turn(s, way, at)
    line = _line(part, s, way, at, ends)
    part["edges"].append({"curve": line, "flip": False, "a": ends[0], "b": ends[-1] if len(ends) == 2 else _tip(part, s, ends[0]), "tol": 0.0})
    n = len(part["edges"]) - 1
    _direct(part, n, f, around, s)
    first = f["loops"][around[0]]
    loop = first + [[n, True]] + (f["loops"][around[1]] if len(around) == 2 else []) + [[n, False]]
    f["loops"] = [loop] + [q for k, q in enumerate(f["loops"]) if k not in around]


def _once(a, u: float) -> bool:
    d = _wrap(a - u)
    d = np.where(np.abs(d) < 1e-7, 0.0, d)
    near = np.abs(d) < 1.5
    cross = [i for i in range(len(d)) if near[i] and near[(i + 1) % len(d)] and d[i] < 0 <= d[(i + 1) % len(d)]]
    back = [i for i in range(len(d)) if near[i] and near[(i + 1) % len(d)] and d[i] >= 0 > d[(i + 1) % len(d)]]
    along = int(np.sum(d == 0)) > 2                                # una arista que va por la propia costura: un punto son dos, dónde acaba y empieza
    return len(cross) + len(back) == 1 and not along


def _clear(a, u: float) -> bool:
    d = _wrap(a - u)
    return bool(np.abs(d).min() > 1e-3 and not any(abs(x) < 1.5 and x * y < 0 and abs(y) < 1.5 for x, y in zip(d, np.roll(d, -1))))


def _cut(part, f, k: int, s, way: str, at: float, again: bool = True) -> int:
    """Deja un vértice del aro `k` en la costura, y el aro empezando en él."""
    loop = f["loops"][k]

    def off(p):
        return float(_wrap(_angles(s, np.asarray(p, float).reshape(1, 3))[way][0] - at))
    size = max(1e-6, float(np.ptp(_walk(part, loop)[0], axis=0).max()))
    for j, (i, ahead) in enumerate(loop):
        v = part["edges"][i]["a" if ahead else "b"]
        if v is not None and abs(off(part["vertices"][v]["p"])) * size < 1e-6:
            f["loops"][k] = loop[j:] + loop[:j]
            return v
    for i, _ in loop:
        c = part["edges"][i]["curve"]
        t = np.linspace(*span(part, i), N)
        d = [off(G.curve_points(c, x)[0]) for x in t]
        for a, b, x, y in zip(t, t[1:], d, d[1:]):
            if again and x * y <= 0 and abs(x) < 1.5 and abs(y) < 1.5:
                for _ in range(60):
                    m = (a + b) / 2
                    z = off(G.curve_points(c, m)[0])
                    a, x, b = (m, z, b) if x * z > 0 else (a, x, m)
                v = _vertex(part, G.curve_points(c, (a + b) / 2)[0])
                _split(part, i, v)
                return _cut(part, f, k, s, way, at, False)
    raise CadError("unknown", "no se encuentra por dónde pasa la costura")


def _split(part, i: int, v: int) -> None:
    """Parte la arista `i` en `v`, en todas las caras que la usan."""
    e = part["edges"][i]
    if e["a"] is None:
        e["a"] = e["b"] = v
        return
    part["edges"].append({**e, "a": v})
    n, e["b"] = len(part["edges"]) - 1, v
    for f in part["faces"]:
        for q in f["loops"]:
            for j, (k, ahead) in enumerate(q):
                if k == i:
                    q[j:j + 1] = [[i, True], [n, True]] if ahead else [[n, False], [i, False]]
                    break


def _rot(axis, ang: float) -> np.ndarray:
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(ang) * k + (1 - np.cos(ang)) * k @ k


def _turn(s, way: str, at: float) -> None:
    """Pone el cero de la superficie en la costura."""
    if way != "u" or s["type"] == "extrusion":
        return
    r = _rot(s["axis"], at)
    if s["type"] == "revolution":       # el perfil gira hasta la costura: ahí está el cero
        c, p = s["curve"], np.array(s["p"])
        mid = G.curve_points(c, np.linspace(*_range(c), 9) if c["type"] == "bspline" else np.linspace(0, 1, 9))
        far = mid[int(np.argmax(np.linalg.norm(np.cross(mid - p, s["axis"]), axis=1)))]
        r = _rot(s["axis"], at - float(_angles(s, far[None])["u"][0]))
        s["curve"] = {**c, **({"poles": ((np.array(c["poles"]) - p) @ r.T + p).tolist()} if c["type"] == "bspline" else
                              {"p": (r @ (np.array(c["p"]) - p) + p).tolist(), **{k: (r @ np.array(c[k])).tolist() for k in ("axis", "x", "d") if k in c}})}
        return
    s["x"] = (r @ np.array(s["x"])).tolist()


def _tip(part, s, ring: int = -1) -> int:
    """La punta donde se cierra una cara de un solo aro."""
    p, a = np.array(s["p"]), np.array(s["axis"])
    if s["type"] == "cone":
        return _vertex(part, p - a * s["r"] * s["cos"] / s["sin"])
    if s["type"] == "sphere":
        return _vertex(part, p + a * s["r"])
    at = _on_axis(part, s, ring)
    if at is not None:
        return _vertex(part, at)
    raise CadError("unknown", "superficie de giro cerrada en punta")


def _on_axis(part, s, ring: int):
    """Donde el perfil de una superficie de giro toca su eje; si lo toca dos veces, la punta más cercana al aro."""
    c, p, a = s["curve"], np.array(s["p"]), np.array(s["axis"])
    if c["type"] == "line":
        return None
    t = np.linspace(*(_range(c) if c["type"] == "bspline" else (0.0, TAU)), 721)

    def off(x):
        return np.linalg.norm(np.cross(G.curve_points(c, x) - p, a), axis=1)
    d, found = off(t), []
    for k in range(len(t)):
        lo, hi = t[max(0, k - 1)], t[min(len(t) - 1, k + 1)]
        if d[k] > d[max(0, k - 1)] or d[k] > d[min(len(t) - 1, k + 1)]:
            continue
        for _ in range(12):
            x = np.linspace(lo, hi, 21)
            j = int(np.argmin(off(x)))
            lo, hi = x[max(0, j - 1)], x[min(20, j + 1)]
        if off(x)[j] < 1e-6:
            q = G.curve_points(c, x[j:j + 1])[0]
            found.append(p + a * float((q - p) @ a))
    q = np.array(part["vertices"][ring]["p"])
    return min(found, key=lambda z: float(np.linalg.norm(z - q)), default=None)


def _line(part, s, way: str, at: float, ends) -> dict:
    if s["type"] == "extrusion":
        q, r = (np.array(part["vertices"][k]["p"]) for k in (ends[0], ends[-1]))
        return {"type": "line", "p": q.tolist(), "d": G.unit(r - q).tolist()}
    a, p = np.array(s["axis"]), np.array(s["p"])
    if s["type"] in ("cylinder", "cone"):
        q = np.array(part["vertices"][ends[0]]["p"])
        r = np.array(part["vertices"][ends[-1]]["p"]) if len(ends) == 2 else np.array(part["vertices"][_tip(part, s)]["p"])
        return {"type": "line", "p": q.tolist(), "d": G.unit(r - q).tolist()}
    if s["type"] == "revolution":
        return s["curve"]
    x = np.array(s["x"])
    if way == "v":                      # la costura de un codo de tubo va a lo largo
        return {"type": "circle", "p": (p + a * s["r2"] * np.sin(at)).tolist(), "axis": a.tolist(), "x": x.tolist(),
                "r": s["r"] + s["r2"] * float(np.cos(at))}
    c = p if s["type"] == "sphere" else p + s["r"] * x
    return {"type": "circle", "p": c.tolist(), "axis": np.cross(x, a).tolist(), "x": x.tolist(),
            "r": s["r"] if s["type"] == "sphere" else s["r2"]}


def _direct(part, n: int, f, around, s) -> None:
    """En una costura curva hay dos caminos entre los aros: el bueno es el que queda del lado de la cara."""
    e = part["edges"][n]
    if e["curve"]["type"] == "line":
        return
    if not c_round(e["curve"]):
        a, b = (_param(e["curve"], part["vertices"][k]["p"]) for k in (e["a"], e["b"]))
        e["flip"] = b < a
        return
    if s["type"] == "sphere" and len(around) == 1:      # del aro al polo, por lo corto
        a, b = (_param(e["curve"], part["vertices"][k]["p"]) for k in (e["a"], e["b"]))
        e["flip"] = bool(_wrap(b - a) < 0)
        return
    q = f["loops"][around[0]]
    i, ahead = q[0]
    a, b = span(part, i)
    a, b = (a, b) if ahead else (b, a)
    p, p2 = G.curve_points(part["edges"][i]["curve"], np.array([a, a + (b - a) * 1e-4]))
    out = G.signed(s, p) if s["type"] != "revolution" else None
    if out is None:
        normal = _normal(s, p)
    else:
        normal = out[1][0]
    left = np.cross(normal * (-1 if f["flip"] else 1), p2 - p)
    t = _param(e["curve"], p)
    c0, c1 = G.curve_points(e["curve"], np.array([t, t + 1e-4]))
    e["flip"] = bool((c1 - c0) @ left < 0)


def _normal(s, p):
    """La normal natural de una superficie de giro en un punto (la de `geom`: curva × giro)."""
    c = s["curve"]
    t = _param(c, p)
    a, b = G.curve_points(c, np.array([t, t + 1e-5]))
    return G.unit(np.cross(b - a, np.cross(np.array(s["axis"]), a - np.array(s["p"]))))
