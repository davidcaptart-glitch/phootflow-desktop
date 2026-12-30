"""Reconocer extrusiones y cortes en un cuerpo traído (dentro del proceso del motor; D-530, tanda 2). Lo usa `occt_recognize`.

- `cells`: lo que sale o entra de una cara plana con el contorno entero dentro de ella (un resalte, una caja, un hueco pasante). Se quita, se vuelve a
  hacer con su contorno y, si sale lo mismo, vale.
- `whole`: lo que queda, si en una dirección de los ejes todo son tapas y paredes: se corta a cada altura y cada contorno es una extrusión o un corte,
  desde donde empieza hasta donde acaba. Se rehace entero y se compara: si no es lo mismo, se queda como forma.

Un contorno va como en `sketch_guess`: líneas, arcos y círculos exactos. Con otra curva, no se intenta."""
from __future__ import annotations

import collections
import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.TopAbs import TopAbs_WIRE
from OCP.TopoDS import TopoDS

from . import occt_ops as O

NEAR, FLAT = 1e-4, 1e-6                           # mm y seno: la misma altura, la misma dirección
SLABS, PIECES = 40, 40                            # alturas y operaciones como mucho: con más, el desglose no ayuda a nadie
PLANES = (("XY", 0.0), ("XZ", 0.0), ("YZ", 0.0))


def _tidy(v: float) -> float:
    return round(v, 4) + 0.0 if abs(round(v, 4) - v) < 1e-6 else v


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


# ------------------------------------------------------------------ contornos
def _flat(fr, p) -> tuple:
    v = [a - b for a, b in zip(O._xyz(p), fr.o)]
    return _dot(v, fr.x), _dot(v, fr.y)


def outline(wire, face, fr) -> list[dict] | None:
    """Los tramos de un contorno en las medidas de `fr`, en orden; los seguidos de la misma recta o del mismo círculo, en uno. None con otra curva."""
    out, ex = [], BRepTools_WireExplorer(wire, face)
    while ex.More():
        e = ex.Current()
        c = O.curve(e)
        kind = O.CURVE.get(c.GetType())
        ts = c.FirstParameter(), c.LastParameter()
        a, b = (_flat(fr, c.Value(t)) for t in ts)
        back = e.Orientation() == O.REVERSED
        if kind == "line":
            out.append({"k": "line", "a": b if back else a, "b": a if back else b})
        elif kind == "circle":
            g = c.Circle()
            up = _dot(O._xyz(g.Axis().Direction()), fr.n)
            if abs(abs(up) - 1) > FLAT:
                return None
            o, ccw = _flat(fr, g.Location()), (up > 0) != back
            if abs(ts[1] - ts[0]) > 2 * math.pi - 1e-7:
                out.append({"k": "circle", "c": o, "r": g.Radius()})
            else:
                out.append({"k": "arc", "a": b if back else a, "b": a if back else b, "c": o, "r": g.Radius(), "ccw": ccw, "turn": abs(ts[1] - ts[0])})
        else:
            return None
        ex.Next()
    if not out:
        return None
    return _joined(out)


def _goes_on(s: dict, t: dict) -> bool:
    """¿Sigue `t` por la misma recta o el mismo círculo?"""
    if s["k"] != t["k"] or s["k"] == "circle" or math.dist(s["b"], t["a"]) > NEAR:
        return False
    if s["k"] == "line":
        u, v = [[y - x for x, y in zip(q["a"], q["b"])] for q in (s, t)]
        m = math.hypot(*u) * math.hypot(*v)
        return abs(u[0] * v[1] - u[1] * v[0]) < FLAT * m and _dot(u, v) > 0
    return s["k"] == "arc" and math.dist(s["c"], t["c"]) < NEAR and abs(s["r"] - t["r"]) < NEAR and s["ccw"] == t["ccw"]


def _joined(segs: list[dict]) -> list[dict]:
    k = next((i for i in range(len(segs)) if not _goes_on(segs[i - 1], segs[i])), 0)       # se empieza en una esquina de verdad
    segs = segs[k:] + segs[:k]
    out = [dict(segs[0])]
    for s in segs[1:]:
        if _goes_on(out[-1], s):
            out[-1]["b"] = s["b"]
            if s["k"] == "arc":
                out[-1]["turn"] += s["turn"]
        else:
            out.append(dict(s))
    if len(out) == 1 and out[0]["k"] == "arc" and out[0]["turn"] > 2 * math.pi - 1e-6:     # un círculo hecho de trozos
        return [{"k": "circle", "c": out[0]["c"], "r": out[0]["r"]}]
    return out


def _sign(lp: list[dict]) -> tuple:
    """La huella de un contorno: la misma aunque empiece en otro tramo o vaya al revés."""
    def r(p):
        return tuple(round(c, 3) + 0.0 for c in p)
    return tuple(sorted((s["k"], *sorted((r(s["a"]), r(s["b"]))), r(s["c"]) if s["k"] == "arc" else ()) if s["k"] != "circle" else ("circle", r(s["c"]), round(s["r"], 3)) for s in lp))


def wires(face) -> tuple:
    """(el de fuera, los de dentro)"""
    f = TopoDS.Face(face)
    out = BRepTools.OuterWire_s(f)
    return out, [TopoDS.Wire(w) for w in O.subshapes(f, TopAbs_WIRE) if not w.IsSame(out)]


# ------------------------------------------------------------------ hacer
def solid(fr, loops: list, h0: float, h1: float):
    """El bloque de esos contornos (con sus huecos) entre dos alturas de `fr`, hecho igual que en la receta."""
    at = O.Frame(tuple(o + n * h0 for o, n in zip(fr.o, fr.n)), fr.x, fr.n)
    sk = _regions(loops)
    out = None
    for r in sk["regions"]:
        s = BRepPrimAPI_MakePrism(O.region_face(at, sk, r)[0], at.vec(h1 - h0)).Shape()
        out = s if out is None else _bool(BRepAlgoAPI_Fuse, out, s)
    return out


def _regions(loops: list) -> dict:
    """Los contornos y sus huecos como los pide `region_face` (aquí no hay numpy: el croquis de verdad se hace fuera)."""
    es, deep = [], [sum(_within(lp, q) for q in loops if q is not lp) for lp in loops]
    for lp in loops:
        ps = _dots(lp)
        if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ps, ps[1:] + ps[:1])) < 0:           # siempre antihorario
            lp = [{**s, "a": s["b"], "b": s["a"], "ccw": not s.get("ccw")} if s["k"] != "circle" else s for s in reversed(lp)]
        one = []
        for k, s in enumerate(lp):
            e = {"id": str(k), "fwd": True}
            if s["k"] == "line":
                e.update(kind="line", a=s["a"], b=s["b"])
            else:
                a, b = (None, None) if s["k"] == "circle" else (s["a"], s["b"]) if s["ccw"] else (s["b"], s["a"])
                e.update(kind="circle", c=s["c"], r=s["r"], a=a, b=b, fwd=s["k"] == "circle" or bool(s["ccw"]))
            one.append(e)
        es.append(one)
    return {"loops": es, "regions": [{"outer": i, "holes": [j for j, d in enumerate(deep) if d == n + 1 and _within(loops[j], loops[i])]} for i, n in enumerate(deep) if n % 2 == 0]}


def _bool(op, a, b):
    mk = op(a, b)
    if not mk.IsDone():
        raise ValueError("No se puede")
    return mk.Shape()


# ------------------------------------------------------------------ lo que entra o sale de una cara
def cells(look) -> dict[tuple, list]:
    """{(cara plana, "add" o "cut", alto o None si la atraviesa): [{faces, at, n, loop}]}"""
    found = collections.defaultdict(list)
    m = O.ShapeMap()
    for e, _a, _b in look.edges:
        m.Add(e)
    inner: dict[int, list[set]] = {}
    keep: dict[int, list] = {}
    for i, k in enumerate(look.kind):
        if k == "plane":
            ws = wires(look.faces[i])[1]
            if ws:
                keep[i] = ws
                inner[i] = [{m.FindIndex(e) - 1 for e in O.subshapes(w, O.EDGE)} - {-1} for w in ws]
    done = set()
    for i, ws in keep.items():
        fr = O.face_frame(look.faces[i])
        for w, es in zip(ws, inner[i]):
            got, out = _flood(look, i, es, inner)
            if got is None or tuple(sorted(got)) in done:
                continue
            x = _straight(look, got, fr)
            if x is None:
                continue
            h, end = x
            lp = outline(w, TopoDS.Face(look.faces[i]), fr)
            if lp is None or h is None and end is None:
                continue
            done.add(tuple(sorted(got)))
            what = "cut" if h is None or h < 0 else "add"
            key = tuple(round(c, 5) + 0.0 for c in fr.n), round(_dot(fr.o, fr.n), 4), what, None if h is None else round(abs(h), 4)
            c = O.area(BRepBuilderAPI_MakeFace(fr.plane(), w).Face())[1]
            ends = {round(_dot([a - b for a, b in zip(O.face_frame(look.faces[j]).o, fr.o)], fr.n), 4) for j in out if abs(_dot(look.normal(j, None), fr.n)) > 1 - FLAT}
            found[key].append({"exit": ends.pop() if len(ends) == 1 and h is None else None, "faces": sorted(got), "at": tuple(c), "frame": fr, "loop": lp, "deep": h})
    return found


def _flood(look, i: int, es: set, inner: dict):
    """(las caras que cuelgan de ese contorno, sin pasar a otra cara por un hueco suyo; aquellas en las que acaba). None si se sale de él."""
    got, todo, out = set(), [], set()
    for e in es:
        j = look.other(e, i)
        if j == i:
            return None, out
        todo.append(j)
    while todo:
        j = todo.pop()
        if j in got:
            continue
        if j == i or look.kind[j] not in ("plane", "cylinder") or len(got) > 200:
            return None, out
        got.add(j)
        for e in look.near[j]:
            if e in es:
                continue
            k = look.other(e, j)
            if k in inner and any(e in s for s in inner[k]):       # la atraviesa: acaba en un hueco de la otra cara
                out.add(k)
                continue
            if j in inner and any(e in s for s in inner[j]):       # ella tiene otra cosa encima: antes se quita esa
                return None, out
            todo.append(k)
    return got, out


def _straight(look, faces: set, fr):
    """(alto con signo o None, la tapa) si todo son paredes rectas y, como mucho, una tapa."""
    h, end, walls = None, None, 0
    for j in faces:
        if look.kind[j] == "cylinder":
            if abs(abs(_dot(O._xyz(look.surf[j].Cylinder().Axis().Direction()), fr.n)) - 1) > FLAT:
                return None
            walls += 1
            continue
        c = _dot(look.normal(j, None), fr.n)
        if abs(c) < FLAT:
            walls += 1
        elif c > 1 - FLAT and end is None:
            f2 = O.face_frame(look.faces[j])
            h, end = _dot([a - b for a, b in zip(f2.o, fr.o)], fr.n), j
            if abs(h) < NEAR:
                return None
        else:
            return None
    return (h, end if end is not None else -1) if walls else None


def try_cells(look, was: tuple, gs: list, strip, quick, alike) -> dict | None:
    got = strip(look.shape, [look.faces[i] for g in gs for i in g["faces"]])
    if got is None:
        return None
    shape, mk = got
    fr, deep = gs[0]["frame"], gs[0]["deep"]
    ends = {g["exit"] for g in gs}
    for deep in [deep] if deep is not None else [None, *(x for x in ends if len(ends) == 1 and x is not None and x < -NEAR)]:      # de lado a lado, o solo esa pared
        got = _again(shape, was, gs, fr, deep, quick, alike)
        if got:
            return {"shape": shape, "mk": mk, "op": {"type": "add" if deep is not None and deep > 0 else "cut", "size": deep and abs(deep), "n": len(gs), "normal": tuple(fr.n), "at": [fr.o],
                                                     "frame": fr.as_list(), "loops": [g["loop"] for g in gs], "distance": deep}}
    return None


def _again(shape, was: tuple, gs: list, fr, deep, quick, alike) -> bool:
    try:
        far = -O._reach(shape) - max(abs(c) for c in fr.o) if deep is None else deep
        tool = solid(fr, [g["loop"] for g in gs], 0.0, far)
        again = _bool(BRepAlgoAPI_Fuse if deep is not None and deep > 0 else BRepAlgoAPI_Cut, shape, tool)
        if not alike(quick(again), was):
            if not alike(quick(O.unify(O.Body(again)).shape), was):
                return False
    except Exception:                                          # noqa: BLE001 - lo que OCCT no puede, se queda como forma
        return False
    return True


# ------------------------------------------------------------------ lo que queda, entero
def ways(look) -> list[str]:
    """Los planos en los que toda la forma son tapas y paredes, del que tiene más tapa al que menos."""
    good = []
    for name, _ in PLANES:
        n, cap = O.world_frame(name, 0.0).n, 0.0
        for j, k in enumerate(look.kind):
            if k == "plane":
                c = abs(_dot(look.normal(j, None), n))
                if c > 1 - FLAT:
                    cap += O.area(look.faces[j])[0]
                elif c > FLAT:
                    break
            elif k != "cylinder" or abs(abs(_dot(O._xyz(look.surf[j].Cylinder().Axis().Direction()), n)) - 1) > FLAT:
                break
        else:
            good.append((-cap, name))
    return [n for _, n in sorted(good)]


def whole(look, quick, alike) -> list[dict]:
    """Las extrusiones y cortes que hacen la forma entera, en orden; vacío si no se puede. De las direcciones que valen, la de menos operaciones."""
    best = None
    for name in ways(look):
        try:
            ops = _stack(look, name)
        except Exception:                                      # noqa: BLE001
            continue
        if ops and (best is None or _cost(ops) < _cost(best[1])):
            best = name, ops
    if best is None:
        return []
    name, ops = best
    fr = O.world_frame(name, 0.0)
    try:
        made = _build(fr, ops)
    except Exception:                                          # noqa: BLE001
        return []
    if made is None or not alike(quick(O.unify(O.Body(made)).shape), quick(O.unify(O.Body(look.shape)).shape)):
        return []
    if abs(O.volume(_bool(BRepAlgoAPI_Cut, made, look.shape))) > 1e-5 * O.volume(made):    # mismo volumen y además en el mismo sitio
        return []
    return [{"type": "cut" if o["op"] == "cut" else "extrude", "op": o["op"], "plane": name, "offset": o["from"], "distance": o["to"] - o["from"], "loops": o["loops"],
             "size": abs(o["to"] - o["from"]), "n": 1, "key": "whole"} for o in ops]


def _cost(ops: list) -> tuple:
    return len(ops), sum(len(lp) for o in ops for lp in o["loops"])


def _stack(look, name: str) -> list[dict]:
    fr = O.world_frame(name, 0.0)
    hs: list[float] = []
    for j, k in enumerate(look.kind):
        if k == "plane" and abs(_dot(look.normal(j, None), fr.n)) > 1 - FLAT:
            h = _dot(O.face_frame(look.faces[j]).o, fr.n)
            if not any(abs(h - x) < NEAR for x in hs):
                hs.append(h)
    hs = [_tidy(h) for h in sorted(hs)]
    if not 2 <= len(hs) <= SLABS + 1:
        return []
    big = O._reach(look.shape) + max(abs(h) for h in hs) + 1
    runs: dict[tuple, dict] = {}                               # {(por dentro o por fuera, huella): {loop, k0, k1}} de los que siguen abiertos
    done = []
    for k, (a, b) in enumerate(zip(hs, hs[1:])):
        now = {}
        for lp, hole in _slice(look.shape, fr, (a + b) / 2, big):
            now[hole, _sign(lp)] = lp
        for key in [x for x in runs if x not in now]:
            done.append(runs.pop(key))
        for (hole, s), lp in now.items():
            runs.setdefault((hole, s), {"loop": lp, "hole": hole, "k0": k})["k1"] = k + 1
    done += runs.values()
    outs = collections.defaultdict(list)
    for r in done:
        outs[r["hole"], r["k0"], r["k1"]].append(r["loop"])
    ops = []
    for (hole, a, b), lps in outs.items():
        if not hole:
            ops.append({"op": "add", "from": hs[a], "to": hs[b], "loops": lps + outs.get((True, a, b), [])})       # el hueco que va de lado a lado, en su croquis
    for (hole, a, b), lps in outs.items():
        if hole and (False, a, b) not in outs:
            for r in done:                                     # lo que queda de pie dentro del hueco, sin cortar
                if not r["hole"] and r["k0"] <= a and r["k1"] >= b and any(_within(r["loop"], lp) for lp in lps):
                    lps = [*lps, r["loop"]]
            top = b == len(hs) - 1 or a != 0
            ops.append({"op": "cut", "from": hs[b if top else a], "to": hs[a if top else b], "loops": lps})
    return ops if len(ops) <= PIECES else []


def _within(lp: list[dict], around: list[dict]) -> bool:
    """¿Está un contorno dentro del otro? (no se cruzan: basta un punto)"""
    ps, s = _dots(around), lp[0]
    x, y = (s["c"][0] + s["r"], s["c"][1]) if s["k"] == "circle" else s["a"]
    on = False
    for (ax, ay), (bx, by) in zip(ps, ps[1:] + ps[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            on = not on
    return on


def _dots(around: list[dict]) -> list[tuple]:
    ps = []
    for s in around:
        if s["k"] == "line":
            ps.append(s["a"])
            continue
        c, r = s["c"], s["r"]
        a0, turn = (0.0, 2 * math.pi) if s["k"] == "circle" else (math.atan2(s["a"][1] - c[1], s["a"][0] - c[0]), s["turn"] * (1 if s["ccw"] else -1))
        ps += [(c[0] + r * math.cos(a0 + turn * i / 32), c[1] + r * math.sin(a0 + turn * i / 32)) for i in range(32)]
    return ps


def _slice(shape, fr, h: float, big: float) -> list[tuple]:
    """Los contornos de la forma a esa altura: [(contorno, ¿es un hueco?)]"""
    at = O.Frame(tuple(o + n * h for o, n in zip(fr.o, fr.n)), fr.x, fr.n)
    got = _bool(BRepAlgoAPI_Common, BRepBuilderAPI_MakeFace(at.plane(), -big, big, -big, big).Face(), shape)
    out = []
    for f in O.subshapes(got, O.FACE):
        o, ins = wires(f)
        for w, hole in [(o, False), *((w, True) for w in ins)]:
            lp = outline(w, TopoDS.Face(f), fr)
            if lp is None:
                raise ValueError("Una curva que no es recta ni círculo")
            out.append((lp, hole))
    if not out:
        raise ValueError("Ahí no hay nada")
    return out


def _build(fr, ops: list):
    """La forma, rehecha. Ordena `ops`: el bloque más grande primero, cada uno tocando a los de antes, y los cortes al final."""
    adds = [(solid(fr, o["loops"], o["from"], o["to"]), o) for o in ops if o["op"] == "add"]
    adds.sort(key=lambda x: -O.volume(x[0]))
    cuts = sorted((o for o in ops if o["op"] == "cut"), key=lambda o: -abs(o["to"] - o["from"]))
    body, first = adds.pop(0)
    order = [{**first, "op": "new"}]
    while adds:
        for i, (s, o) in enumerate(adds):
            got = _bool(BRepAlgoAPI_Fuse, body, s)
            if len(O.subshapes(got, O.SOLID)) == 1:
                body = O.unify(O.Body(got)).shape
                order.append(o)
                del adds[i]
                break
        else:
            return None                                        # algo se apoya solo en lo que falta
    for o in cuts:
        body = _bool(BRepAlgoAPI_Cut, body, solid(fr, o["loops"], o["from"], o["to"]))
    if len(O.subshapes(body, O.SOLID)) != 1:
        return None
    ops[:] = order + cuts
    return body


