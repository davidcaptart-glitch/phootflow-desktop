"""Reconocer tubos, barridos y transiciones en un cuerpo traído (dentro del proceso del motor; D-530, tanda 4). Lo usa `occt_recognize`.

Solo la forma entera, y solo donde se ve sin dudas:
- `_tube`: cilindros y roscos del mismo grueso, uno detrás de otro, entre dos tapas; macizo o hueco. En un plano, su recorrido es un croquis; si no, puntos con sus codos.
- `_sweep`: la misma sección de una tapa a la otra por rectas y arcos seguidos. El recorrido pasa por una esquina de la forma.
- `_loft`: dos tapas paralelas y, entre ellas, caras que van rectas de una a otra.

Se descarta aquí lo que no cuadra por su volumen; si de verdad rehace la pieza lo dice, como siempre, la comparación de `recognize`."""
from __future__ import annotations

import collections
import math

from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import occt_prism as PM

NEAR, FLAT = 1e-4, 1e-6
MANY = 400                                        # tramos: más que eso no es un recorrido
PLANES = {0: "YZ", 1: "XZ", 2: "XY"}


def whole(look, finds=None) -> list[dict]:
    for find in finds or (_tube, _sweep, _loft):
        try:
            got = find(look)
        except Exception:                                      # noqa: BLE001 - lo que no se puede medir, se queda como forma
            continue
        if got:
            return [{**got, "op": "new", "n": 1, "key": "whole"}]
    return []


def way(look) -> list[dict]:
    """Solo si es un tubo o un barrido entero, y no una extrusión: se mira antes que nada."""
    return [] if PM.ways(look) else whole(look, (_tube, _sweep))


def _axis(n) -> int | None:
    return next((k for k in range(3) if abs(abs(n[k]) - 1) < FLAT), None)


def _add(a, b, k: float = 1.0) -> tuple:
    return tuple(x + k * y for x, y in zip(a, b))


def _cross(a, b) -> tuple:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _unit(a) -> tuple:
    m = math.sqrt(PM._dot(a, a))
    return tuple(x / m for x in a)


def _spin(v, n, w: float) -> tuple:
    """`v`, girado `w` alrededor de `n` (unidad)."""
    c, s, d = math.cos(w), math.sin(w), PM._dot(v, n)
    x = _cross(n, v)
    return tuple(c * v[k] + s * x[k] + (1 - c) * d * n[k] for k in range(3))


def _way(s: dict, end: str) -> tuple:
    return _unit(_add(s["b"], s["a"], -1)) if s["k"] == "line" else _unit(_cross(s["n"], _add(s[end], s["c"], -1)))


def _turned(s: dict) -> dict:
    return {**s, "a": s["b"], "b": s["a"], **({"n": tuple(-x for x in s["n"])} if s["k"] == "arc" else {})}


def _flat_on(path: list) -> tuple | None:
    """(plano del mundo, a qué distancia) si todo el recorrido va por él."""
    for w, name in PLANES.items():
        ps = [p for s in path for p in (s["a"], s["b"])]
        if all(abs(p[w] - ps[0][w]) < NEAR for p in ps) and all(s["k"] == "line" or _axis(s["n"]) == w for s in path):
            return name, PM._tidy(-ps[0][w] if name == "XZ" else ps[0][w])
    return None


def _drawn(path: list, name: str, off: float) -> list[dict]:
    fr = O.world_frame(name, off)
    out = []
    for s in path:
        a, b = (PM._flat(fr, gp_Pnt(*s[k])) for k in "ab")
        out.append({"k": "line", "a": a, "b": b} if s["k"] == "line" else {"k": "arc", "a": a, "b": b, "c": PM._flat(fr, gp_Pnt(*s["c"])), "ccw": PM._dot(s["n"], fr.n) > 0})
    return out


# ------------------------------------------------------------------ tubos
def _tube(look) -> dict | None:
    if sum(k == "plane" for k in look.kind) != 2 or "torus" not in look.kind or any(k not in ("plane", "cylinder", "torus") for k in look.kind):
        return None
    r = [None if k == "plane" else look.surf[i].Cylinder().Radius() if k == "cylinder" else look.surf[i].Torus().MinorRadius() for i, k in enumerate(look.kind)]
    sizes = []
    for x in sorted((x for x in r if x), reverse=True):
        if not sizes or sizes[-1] - x > NEAR:
            sizes.append(x)
    if len(sizes) > 2:
        return None
    got = collections.defaultdict(list)
    for i, x in enumerate(r):
        if x and abs(x - sizes[0]) < NEAR:
            ends = _rims(look, i, x)
            if len(ends) != 2:
                return None
            got[tuple(sorted(tuple(round(c, 3) + 0.0 for c in p) for p in ends))].append((i, ends))
    legs = []
    for xs in got.values():
        i, (a, b) = xs[0]
        if look.kind[i] == "cylinder":
            legs.append({"k": "line", "a": a, "b": b})
            continue
        t = look.surf[i].Torus()
        c, n = O._xyz(t.Location()), O._xyz(t.Axis().Direction())
        w = sum(O.area(look.faces[j])[0] for j, _ in xs) / (2 * math.pi * sizes[0] * t.MajorRadius())      # exacto (Pappus): dice si va por el camino corto o por el largo
        n = next((m for m in (n, tuple(-x for x in n)) if math.dist(_add(c, _spin(_add(a, c, -1), m, w)), b) < 10 * NEAR and _passes(_add(a, c, -1), _add(look._real(i)[0], c, -1), m, w)), None)
        if n is None:
            return None
        legs.append({"k": "arc", "a": a, "b": b, "c": c, "n": n, "angle": w, "r": t.MajorRadius()})
    path = _in_row(legs)
    if path is None:
        return None
    out = {"type": "tube", "size": 2 * sizes[0], "wall": sizes[0] - sizes[1] if len(sizes) > 1 else None}
    flat = _flat_on(path)
    if flat:
        return {**out, "plane": flat[0], "offset": flat[1], "loops": [_drawn(path, *flat)]}
    ps, bends = [path[0]["a"]], []
    for s in path:
        if s["k"] == "arc":
            if s["angle"] > math.pi * 0.95:                    # sus dos rectas no se juntan
                return None
            ps.append(_add(s["a"], _way(s, "a"), s["r"] * math.tan(s["angle"] / 2)))
            bends.append(s["r"])
    return {**out, "points": [[PM._tidy(x) for x in p] for p in (*ps, path[-1]["b"])], "bends": bends}


def _passes(a, p, n, w: float) -> bool:
    """Girando `w` desde `a`, ¿se pasa por delante de `p`? En media vuelta justa es lo que dice hacia qué lado va."""
    return math.atan2(PM._dot(_cross(a, p), n), PM._dot(a, p)) % (2 * math.pi) < w


def _rims(look, i: int, r: float) -> list[tuple]:
    """Los centros de los círculos con los que empieza y acaba ese tramo."""
    out = []
    s = look.surf[i]
    for e in O.subshapes(look.faces[i], O.EDGE):
        c = O.curve(TopoDS.Edge(e))
        if O.CURVE.get(c.GetType()) != "circle" or abs(c.Circle().Radius() - r) > NEAR:
            continue
        p = O._xyz(c.Circle().Location())
        if look.kind[i] == "torus" and abs(math.dist(p, O._xyz(s.Torus().Location())) - s.Torus().MajorRadius()) > NEAR:
            continue                                           # el corte por el que OCCT cierra la cara
        if not any(math.dist(p, q) < NEAR for q in out):
            out.append(p)
    return out


def _in_row(legs: list) -> list | None:
    """Los tramos en fila, de una punta a la otra y sin picos."""
    if len(legs) > MANY:
        return None
    ends = [(i, k, s[k]) for i, s in enumerate(legs) for k in "ab"]
    free = [(p, i, k) for i, k, p in ends if sum(math.dist(p, q) < 10 * NEAR for _i, _k, q in ends) == 1]
    if len(free) != 2:
        return None
    _p, i, k = min(free)
    left, out = dict(enumerate(legs)), []
    while i is not None:
        s = left.pop(i)
        s = s if k == "a" else _turned(s)
        if out and PM._dot(_way(out[-1], "b"), _way(s, "a")) < 1 - 1e-7:
            return None
        out.append(s)
        i, k = next(((j, m) for j, x in left.items() for m in "ab" if math.dist(x[m], s["b"]) < 10 * NEAR), (None, "a"))
    return None if left else out


# ------------------------------------------------------------------ barridos
def _sweep(look) -> dict | None:
    flat = [i for i, k in enumerate(look.kind) if k == "plane"]
    area = {i: O.area(look.faces[i]) for i in flat}
    vol, best = O.volume(look.shape), None
    lines = _lines(look)
    if lines is None or not any(x["k"] == "arc" for x in lines):
        return None
    for i in flat:
        n = look.normal(i, None)
        w = _axis(n)
        if w is None or not any(j != i and abs(area[j][0] - area[i][0]) < 1e-5 * area[i][0] for j in flat):
            continue
        fr0 = O.face_frame(look.faces[i])
        inn = tuple(-x for x in n)
        for e in O.subshapes(look.faces[i], O.EDGE):
            for k in "ab":
                x = _edge(e)
                if x is None:
                    return None
                path = _follow(lines, x[k], inn, look, i)
                on = _flat_on(path) if path and any(s["k"] == "arc" for s in path) else None
                if on is None or not _same_volume(path, area[i], O.world_frame(*on).n, vol):
                    continue
                rs = [s["r"] for s in path if s["k"] == "arc"]
                cost = sum(abs(round(r, 2) - r) > 1e-5 for r in rs), len(path), round(sum(rs), 4), tuple(round(c, 4) for c in path[0]["a"])
                if best is None or cost < best[0]:
                    best = cost, i, path, on, fr0.o[w]
    if best is None:
        return None
    _c, i, path, on, at = best
    name = PLANES[_axis(look.normal(i, None))]
    off = PM._tidy(-at if name == "XZ" else at)
    loops = _outlines(look.faces[i], O.world_frame(name, off))
    if loops is None:
        return None
    return {"type": "sweep", "size": sum(s["r"] * s["angle"] if s["k"] == "arc" else math.dist(s["a"], s["b"]) for s in path), "plane": name, "offset": off, "loops": loops,
            "path": {"plane": on[0], "offset": on[1], "loops": [_drawn(path, *on)]}}


def _edge(e) -> dict | None:
    c = O.curve(TopoDS.Edge(e))
    k = O.CURVE.get(c.GetType())
    t0, t1 = c.FirstParameter(), c.LastParameter()
    a, b = O._xyz(c.Value(t0)), O._xyz(c.Value(t1))
    if k == "line":
        return {"k": "line", "a": a, "b": b}
    if k == "circle":
        g = c.Circle()
        return {"k": "arc", "a": a, "b": b, "c": O._xyz(g.Location()), "n": O._xyz(g.Axis().Direction()), "angle": t1 - t0, "r": g.Radius()}
    return None


def _lines(look) -> list | None:
    out = [_edge(e) for e, _a, _b in look.edges]
    return None if None in out or len(out) > 4 * MANY else out


def _follow(lines: list, p, way, look, start: int) -> list | None:
    """Desde una esquina de la tapa, por las aristas que siguen sin pico, hasta otra tapa igual de ancha."""
    out, used = [], set()
    while len(out) < MANY:
        nxt = None
        for k, s in enumerate(lines):
            if k in used or math.dist(s["a"], s["b"]) < NEAR:
                continue
            for x in (s, _turned(s)):
                if math.dist(x["a"], p) < NEAR and PM._dot(_way(x, "a"), way) > 1 - 1e-7:
                    nxt = k, x
        if nxt is None:
            break
        used.add(nxt[0])
        out.append(nxt[1])
        p, way = nxt[1]["b"], _way(nxt[1], "b")
    ok = out and any(j != start and k == "plane" and PM._dot(look.normal(j, None), way) > 1 - FLAT and abs(PM._dot(_add(p, O.face_frame(look.faces[j]).o, -1), way)) < NEAR
                     for j, k in enumerate(look.kind))
    return _short(out) if ok else None


def _short(path: list) -> list:
    """Los tramos seguidos de la misma recta o del mismo arco, en uno."""
    out = [dict(path[0])]
    for s in path[1:]:
        p = out[-1]
        if s["k"] == p["k"] == "line":
            p["b"] = s["b"]
        elif s["k"] == p["k"] and math.dist(s["c"], p["c"]) < NEAR and PM._dot(s["n"], p["n"]) > 0:
            p.update(b=s["b"], angle=p["angle"] + s["angle"])
        else:
            out.append(dict(s))
    return out


def _same_volume(path: list, area: tuple, up, vol: float) -> bool:
    """Área por lo que recorre su centro: exacto si la sección es la misma en todo el camino."""
    side = _cross(up, _way(path[0], "a"))                      # hacia la izquierda, yendo por el recorrido
    off = PM._dot(_add(area[1], path[0]["a"], -1), side)
    run = sum(math.dist(s["a"], s["b"]) if s["k"] == "line" else s["angle"] * (s["r"] - off * (1 if PM._dot(s["n"], up) > 0 else -1)) for s in path)
    return abs(run * area[0] - vol) < 1e-5 * vol


def _outlines(face, fr) -> list | None:
    out, ins = PM.wires(face)
    loops = [PM.outline(x, face, fr) for x in (out, *ins)]
    return None if None in loops else loops


# ------------------------------------------------------------------ transiciones
def _loft(look) -> dict | None:
    lines = _lines(look)
    if lines is None:
        return None
    for w, name in PLANES.items():
        caps = [i for i, k in enumerate(look.kind) if k == "plane" and _axis(look.normal(i, None)) == w]
        if len(caps) != 2 or look.normal(caps[0], None)[w] * look.normal(caps[1], None)[w] > 0:
            continue
        caps.sort(key=lambda i: O.face_frame(look.faces[i]).o[w])
        touch = [{look.other(e, i) for e in look.near[i]} for i in caps]
        if touch[0] != touch[1] or len(touch[0]) != len(look.faces) - 2:
            continue
        if any(s["k"] != "line" for s, (_e, a, b) in zip(lines, look.edges) if a not in caps and b not in caps):      # de una tapa a la otra, rectas
            continue
        secs = []
        for i in caps:
            at = O.face_frame(look.faces[i]).o[w]
            off = PM._tidy(-at if name == "XZ" else at)
            loops = _outlines(look.faces[i], O.world_frame(name, off))
            if loops is None:
                break
            secs.append({"plane": name, "offset": off, "loops": loops})
        if len(secs) == 2 and [len(x) for x in secs[0]["loops"]] == [len(x) for x in secs[1]["loops"]]:
            return {"type": "loft", "size": abs(secs[1]["offset"] - secs[0]["offset"]), "sections": secs}
    return None
