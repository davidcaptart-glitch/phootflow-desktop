"""Reconocer revoluciones y vaciados en un cuerpo traído (dentro del proceso del motor; D-530, tanda 3). Lo usa `occt_recognize`.

- `axis` y `whole`: si toda la forma da la vuelta a un eje paralelo a los del mundo, su medio perfil es un croquis y una revolución lo rehace.
- `shells`: un hueco que sale por una cara dejando alrededor un borde del mismo ancho. Se rellena, se vuelve a vaciar con esa pared y, si sale lo mismo,
  es un vaciado; si no (el fondo es más grueso, por ejemplo), se queda para los cortes.

Como en lo demás, nada vale hasta que al rehacerlo sale lo que había."""
from __future__ import annotations

import collections

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepOffset import BRepOffset_Mode
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GeomAbs import GeomAbs_JoinType
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import occt_prism as PM

NEAR, FLAT = 1e-4, 1e-6
ENOUGH = 0.5                                      # la parte de la pieza que tiene que dar la vuelta al eje para probar
HALF = {0: ("XY", 2, 1.0), 1: ("XY", 2, 1.0), 2: ("XZ", 1, -1.0)}        # {eje: (plano del croquis, coordenada que lo aparta del origen, su signo)}


def _axis_of(look, i: int):
    """(punto, dirección) de una cara que da vueltas; None si no."""
    s, k = look.surf[i], look.kind[i]
    if k == "sphere":
        return O._xyz(s.Sphere().Location()), None
    if k in ("cylinder", "cone", "torus"):
        a = {"cylinder": s.Cylinder, "cone": s.Cone, "torus": s.Torus}[k]().Axis()
        return O._xyz(a.Location()), O._xyz(a.Direction())
    return None


def axis(look) -> tuple | None:
    """(eje del mundo 0-2, por dónde pasa) del que parece torneada la pieza."""
    got = collections.defaultdict(lambda: [0.0, set()])
    for i, k in enumerate(look.kind):
        x = _axis_of(look, i)
        if x is None or x[1] is None:
            continue
        w = next((j for j in range(3) if abs(abs(x[1][j]) - 1) < FLAT), None)
        if w is not None:
            at = tuple(0.0 if j == w else PM._tidy(round(x[0][j], 5)) + 0.0 for j in range(3))
            r = look.surf[i].Cylinder().Radius() if k == "cylinder" else i
            got[w, at][0] += O.area(look.faces[i])[0]
            got[w, at][1].add((k, round(r, 4)))
    good = [(a, key) for key, (a, kinds) in got.items() if len(kinds) > 1 or any(k != "cylinder" for k, _ in kinds)]
    if not good:
        return None
    w, at = max(good)[1]
    area = [O.area(f)[0] for f in look.faces]
    side = [i for i, k in enumerate(look.kind) if k != "plane" or abs(look.normal(i, None)[w]) < 1 - FLAT]      # sin las tapas: una barra doblada las tiene, y no está torneada
    good = all(sum(area[i] for i in xs if _around(look, i, w, at)) > ENOUGH * sum(area[i] for i in xs) for xs in (range(len(area)), side))
    return (w, at) if good else None


def _around(look, i: int, w: int, at: tuple) -> bool:
    if look.kind[i] == "plane":
        return abs(abs(look.normal(i, None)[w]) - 1) < FLAT
    x = _axis_of(look, i)
    return x is not None and (x[1] is None or abs(abs(x[1][w]) - 1) < FLAT) and all(abs(x[0][j] - at[j]) < NEAR for j in range(3) if j != w)


def centered(g: dict, ax: tuple) -> bool:
    """¿Es ese resalte o hueco un círculo alrededor del eje? Va en el perfil de la revolución."""
    lp = g["loop"]
    if len(lp) != 1 or lp[0]["k"] != "circle":
        return False
    fr, (w, at) = g["frame"], ax
    p = [fr.o[k] + fr.x[k] * lp[0]["c"][0] + fr.y[k] * lp[0]["c"][1] for k in range(3)]
    return abs(abs(fr.n[w]) - 1) < FLAT and all(abs(p[j] - at[j]) < NEAR for j in range(3) if j != w)


def whole(look, ax: tuple, quick, alike) -> list[dict]:
    """La forma entera, como una revolución; vacío si no se puede."""
    w, at = ax
    if not all(_around(look, i, w, at) for i in range(len(look.faces))):
        return []
    name, away, sign = HALF[w]
    off = PM._tidy(sign * at[away])
    fr = O.world_frame(name, off)
    try:
        big = O._reach(look.shape) + max(abs(c) for c in at) + 1
        flat = w == 0                                          # el eje va tumbado en el croquis; si no, de pie
        x0 = PM._flat(fr, gp_Pnt(*at))[1 if flat else 0]
        lo = O.Frame(tuple(o + (y if flat else x) * x0 for o, x, y in zip(fr.o, fr.x, fr.y)), fr.x, fr.n)
        far = 2 * big
        box = (-far, far, 0.0, far) if flat else (0.0, far, -far, far)
        got = PM._bool(BRepAlgoAPI_Common, BRepBuilderAPI_MakeFace(lo.plane(), *box).Face(), look.shape)
        loops = []
        fs = O.subshapes(got, O.FACE)
        if len(fs) != 1:
            return []
        out, ins = PM.wires(fs[0])
        for x in (out, *ins):
            lp = PM.outline(x, TopoDS.Face(fs[0]), fr)
            if lp is None:
                return []
            loops.append(lp)
        d = tuple(1.0 if j == w else 0.0 for j in range(3))
        sk = PM._regions(loops)
        made = BRepPrimAPI_MakeRevol(O.region_face(fr, sk, sk["regions"][0])[0], gp_Ax1(gp_Pnt(*at), gp_Dir(*d))).Shape()
        if O.volume(made) < 0:
            made = made.Reversed()
        if len(sk["regions"]) != 1 or not alike(quick(made), quick(O.unify(O.Body(look.shape)).shape)):
            return []
        if abs(O.volume(PM._bool(BRepAlgoAPI_Cut, made, look.shape))) > 1e-5 * O.volume(made):
            return []
    except Exception:                                          # noqa: BLE001 - lo que OCCT no puede, se queda como forma
        return []
    vs = [p[0 if flat else 1] for s in loops[0] for p in ((s["a"], s["b"]) if s["k"] != "circle" else ((s["c"][0] - s["r"], s["c"][1] - s["r"]), (s["c"][0] + s["r"], s["c"][1] + s["r"])))]
    ends = [(PM._tidy(v), PM._tidy(x0)) if flat else (PM._tidy(x0), PM._tidy(v)) for v in (min(vs), max(vs))]
    return [{"type": "revolve", "op": "new", "plane": name, "offset": off, "loops": loops, "axis": ends, "size": 360, "n": 1, "key": "whole"}]


# ------------------------------------------------------------------ vaciados
def shells(look) -> dict[float, list]:
    """{grueso de la pared: [{faces, at, n, rim}]}: huecos con un borde igual de ancho por todo alrededor."""
    out = collections.defaultdict(list)
    for i, k in enumerate(look.kind):
        if k != "plane":
            continue
        rim, ins = PM.wires(look.faces[i])
        if len(ins) != 1:
            continue
        t = _wide(ins[0], rim)
        if t is None:
            continue
        got = _pocket(look, i, ins[0])
        if got:
            out[round(t, 4)].append({"faces": sorted(got), "at": tuple(O.area(look.faces[i])[1]), "n": look.normal(i, None), "rim": i})
    return out


def _wide(inner, rim) -> float | None:
    """Lo que hay del hueco al borde, si es igual en todas partes."""
    first = None
    for e in O.subshapes(inner, O.EDGE):
        c = O.curve(TopoDS.Edge(e))
        a, b = c.FirstParameter(), c.LastParameter()
        for x in (0.0, 0.25, 0.5, 0.75):
            d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(c.Value(a + x * (b - a))).Vertex(), rim)
            if not d.IsDone() or first is not None and abs(d.Value() - first) > 1e-3:
                return None
            first = d.Value() if first is None else first
    return first if first and first > 0.01 else None


def _pocket(look, i: int, wire) -> set | None:
    """Las caras de dentro; None si por ahí se sale fuera de la pieza."""
    m = O.ShapeMap()
    for e, _a, _b in look.edges:
        m.Add(e)
    start = {m.FindIndex(e) - 1 for e in O.subshapes(wire, O.EDGE)} - {-1}
    got, todo = set(), [look.other(e, i) for e in start]
    while todo:
        j = todo.pop()
        if j in got:
            continue
        if j == i or len(got) > 400:
            return None
        got.add(j)
        todo += [look.other(e, j) for e in look.near[j] if e not in start]
    return got if len(got) > 1 else None                       # un tubo no tiene fondo


def thick(shape, face, t: float):
    """La forma, vaciada dejando esa pared y abierta por esa cara; None si no cabe. Igual que la operación «Vaciar»."""
    for every in (False, True):
        try:
            fs = O.List_TopoDS_Shape()
            fs.Append(face)
            mk = BRepOffsetAPI_MakeThickSolid()
            mk.MakeThickSolidByJoin(shape, fs, -t, 1e-4, BRepOffset_Mode.BRepOffset_Skin, every, False, GeomAbs_JoinType.GeomAbs_Intersection)
            if mk.IsDone() and O.valid(mk.Shape()) and 0 < O.volume(mk.Shape()) < O.volume(shape):
                return mk.Shape()
        except Exception:                                      # noqa: BLE001
            continue
    return None


def try_shells(look, was: tuple, gs: list, t: float, strip, heirs, quick, alike) -> dict | None:
    if len(gs) != 1:                                           # cada vaciado es de la pieza entera: de uno en uno
        return None
    g = gs[0]
    got = strip(look.shape, [look.faces[j] for j in g["faces"]])
    if got is None:
        return None
    shape, mk = got
    top = heirs(mk, look.faces[g["rim"]])
    again = thick(shape, top[0], t) if len(top) == 1 else None
    if again is None or not alike(quick(again), was):
        return None
    return {"shape": shape, "mk": mk, "op": {"type": "shell", "size": t, "n": 1, "normal": g["n"], "at": [tuple(O.area(top[0])[1])]}}
