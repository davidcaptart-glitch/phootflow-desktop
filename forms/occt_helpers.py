"""Dónde están los planos, ejes y puntos auxiliares (`forms.helpers`). Solo en el proceso de OCCT; no toca ningún cuerpo."""
from __future__ import annotations

import math

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAbs import GeomAbs_CurveType as CT
from OCP.GeomAbs import GeomAbs_SurfaceType as ST
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopoDS import TopoDS

from . import occt_ops as O

EPS = 1e-9


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b, k: float = 1.0):
    return tuple(x + k * y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a, why: str):
    m = math.sqrt(_dot(a, a))
    if m < EPS:
        raise ValueError(why)
    return tuple(c / m for c in a)


def frame(n, at, x=None) -> O.Frame:
    """El plano que pasa por `at` mirando a `n`. Como en una cara: el origen es el del mundo proyectado, para que un croquis no salte al cambiar la pieza."""
    n = tuple(round(c) + 0.0 if abs(c - round(c)) < 1e-12 else c for c in n)
    want = x or ((1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0))
    return O.Frame(tuple(c * _dot(at, n) for c in n), _unit(_add(want, n, -_dot(want, n)), "El plano no tiene una dirección clara"), n)


# ------------------------------------------------------------------ los apoyos
def _aux(st, x: dict, *kinds) -> dict:
    h = st.helpers.get(x["helper"])
    if h is None:
        raise O.Lost("El auxiliar en el que se apoya ya no está")
    if h["kind"] not in kinds:
        raise ValueError("Ese auxiliar no sirve de apoyo aquí")
    return h


def _face(st, x: dict):
    b = st.at(x["face"])
    got = O.find_faces(b, st.kin, x["face"])
    return b, [TopoDS.Face(b.map.FindKey(i + 1)) for i in got]


def _edge(st, ref: dict):
    got = O.find_edges(st.at(ref), st.kin, ref)
    if len(got) > 1:
        near = ref.get("near")
        if near is None:
            raise O.Doubt("Su arista ahora podría ser más de una")
        got = sorted(got, key=lambda e: math.dist(O._edge_info(e)["mid"], near))
    return TopoDS.Edge(got[0])


def plane(st, x) -> tuple[O.Frame, tuple]:
    """(plano, un punto suyo para enseñarlo)."""
    if isinstance(x, str) and x in ("XY", "XZ", "YZ"):
        return O.world_frame(x, 0.0), (0.0, 0.0, 0.0)
    if isinstance(x, dict) and "helper" in x:
        h = _aux(st, x, "plane")
        return O.Frame(tuple(h["o"]), tuple(h["x"]), tuple(h["n"])), tuple(h["c"])
    if isinstance(x, dict) and "face" in x:
        _, fs = _face(st, x)
        frs = [O.face_frame(f) for f in fs]
        if any(math.dist(f.o, frs[0].o) > 1e-7 or math.dist(f.n, frs[0].n) > EPS for f in frs[1:]):
            raise O.Doubt("Su cara ahora podría ser más de una")
        return frs[0], O.area(fs[0])[1]
    raise ValueError("Ahí hace falta una cara plana o un plano")


def line(st, x) -> tuple[tuple, tuple, tuple]:
    """(un punto, dirección, punto para enseñarlo) de un eje."""
    if isinstance(x, dict) and "helper" in x:
        h = _aux(st, x, "axis")
        return tuple(h["o"]), tuple(h["n"]), tuple(h["c"])
    if isinstance(x, str) and x in ("X", "Y", "Z") or isinstance(x, dict) and ("edge" in x or "face" in x):
        p, u = O._direction(st, x)
        if isinstance(x, str):
            return p, u, p
        at = O._edge_info(_edge(st, x["edge"]))["mid"] if "edge" in x else O.area(_face(st, x)[1][0])[1]
        return p, u, _add(p, u, _dot(_sub(at, p), u))
    raise ValueError("Ahí hace falta un eje, una arista o un agujero")


def point(st, x) -> tuple:
    if isinstance(x, dict):
        if "at" in x:
            return tuple(x["at"])
        if "helper" in x:
            return tuple(_aux(st, x, "point")["o"])
        if "corner" in x:
            a, b = ([(p.X(), p.Y(), p.Z()) for c in [BRepAdaptor_Curve(_edge(st, r))] for p in (c.Value(c.FirstParameter()), c.Value(c.LastParameter()))]
                    for r in x["corner"])
            both = [p for p in a if any(math.dist(p, q) < 1e-6 for q in b)]
            if not both:
                raise O.Lost("La esquina ya no existe: sus aristas no se tocan")
            return min(both, key=lambda p: math.dist(p, x["near"])) if x.get("near") else both[0]
        if "edge" in x:
            return O._edge_info(_edge(st, x["edge"]))["mid"]
        if "face" in x:
            _, fs = _face(st, x)
            s = O.surface(fs[0])
            at = O.area(fs[0])[1]
            if s.GetType() == ST.GeomAbs_Cylinder:             # en un agujero, el centro está en su eje
                p, u = O._xyz(s.Cylinder().Axis().Location()), O._xyz(s.Cylinder().Axis().Direction())
                return _add(p, u, _dot(_sub(at, p), u))
            return at
    raise ValueError("Ahí hace falta un punto")


# ------------------------------------------------------------------ cada manera
def _offset(st, s):
    fr, c = plane(st, s["on"][0])
    return O.Frame(_add(fr.o, fr.n, s["distance"]), fr.x, fr.n), _add(c, fr.n, s["distance"])


def _tilt(st, s):
    fr, _ = plane(st, s["on"][0])
    p, u, c = line(st, s["on"][1])
    if abs(_dot(u, fr.n)) > 1e-6:
        raise ValueError("Para inclinarlo, la arista tiene que ir a lo largo de la cara")
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*p), gp_Dir(*u)), math.radians(s["angle"]))
    return frame(O._xyz(gp_Vec(*fr.n).Transformed(t)), p, u), c


def _three(st, s):
    a, b, c = (point(st, x) for x in s["on"])
    n = _unit(_cross(_sub(b, a), _sub(c, a)), "Los tres puntos están en línea: con ellos no sale un plano")
    big = max(n, key=abs)
    return frame(n if big > 0 else tuple(-k for k in n), a), tuple(sum(k) / 3 for k in zip(a, b, c))


def _middle(st, s):
    (f, c), (g, d) = (plane(st, x) for x in s["on"])
    m = tuple((a + b) / 2 for a, b in zip(c, d))
    gn = g.n if _dot(f.n, g.n) > 0 else tuple(-k for k in g.n)
    if math.dist(f.n, gn) < 1e-9:                              # paralelas
        at = tuple((a + b) / 2 for a, b in zip(_add((0, 0, 0), f.n, _dot(c, f.n)), _add((0, 0, 0), f.n, _dot(d, f.n))))
        return frame(f.n, at, f.x), _add(m, f.n, _dot(_sub(at, m), f.n))
    u = _unit(_cross(f.n, gn), "")
    # la recta donde se cruzan
    k1, k2, k = _dot(c, f.n), _dot(d, gn), _dot(f.n, gn)
    a, b = (k1 - k2 * k) / (1 - k * k), (k2 - k1 * k) / (1 - k * k)
    p = _add(_add((0, 0, 0), f.n, a), gn, b)
    n = _unit(_sub(f.n, gn) if _dot(f.n, g.n) < 0 else tuple(x + y for x, y in zip(f.n, gn)), "")
    return frame(n, p, u), _add(m, n, _dot(_sub(p, m), n))


def _front(st, s):
    x = s["on"][0]
    if not isinstance(x, dict) or "edge" not in x:
        raise ValueError("Ahí hace falta una arista")
    c = BRepAdaptor_Curve(_edge(st, x["edge"]))
    return along(c, s["t"], s["from"])


def along(c, t: float, start=None) -> tuple[O.Frame, tuple]:
    """El plano de frente a una curva, a `t` de su largo desde la punta más cercana a `start`. Su origen está en la curva."""
    a, z = c.FirstParameter(), c.LastParameter()
    back = start is not None and math.dist(O._xyz(c.Value(z)), start) < math.dist(O._xyz(c.Value(a)), start) - 1e-9
    k = 1 - t if back else t
    u = a if k <= 0 else z if k >= 1 else GCPnts_AbscissaPoint(c, GCPnts_AbscissaPoint.Length_s(c) * k, a).Parameter()
    p, v = gp_Pnt(), gp_Vec()
    c.D1(u, p, v)
    n = _unit(O._xyz(v), "Ahí el recorrido no tiene una dirección clara")
    n = tuple(-q for q in n) if back else n
    fr = frame(n, O._xyz(p))
    return O.Frame(O._xyz(p), fr.x, fr.n), O._xyz(p)


def _two(st, s):
    a, b = (point(st, x) for x in s["on"])
    return a, _unit(_sub(b, a), "Los dos puntos son el mismo"), tuple((x + y) / 2 for x, y in zip(a, b))


def _round(st, s):
    x = s["on"][0]
    if isinstance(x, dict) and "edge" in x:
        c = O.curve(_edge(st, x["edge"]))
        if c.GetType() == CT.GeomAbs_Circle:
            return O._xyz(c.Circle().Location())
    if isinstance(x, dict) and "face" in x:
        return point(st, x)
    raise ValueError("Ahí hace falta una cara o una arista redonda")


PLANE = {"offset": _offset, "tilt": _tilt, "three": _three, "middle": _middle, "front": _front}


def where(st, s: dict) -> dict:
    if s["kind"] == "plane":
        fr, c = PLANE[s["how"]](st, s)
        return {"kind": "plane", **fr.as_list(), "c": list(c)}
    if s["kind"] == "axis":
        o, n, c = _two(st, s) if s["how"] == "two" else line(st, s["on"][0])
        return {"kind": "axis", "o": list(o), "n": list(n), "c": list(c)}
    p = list(_round(st, s) if s["how"] == "center" else point(st, s["on"][0]))
    return {"kind": "point", "o": p, "c": p}


def _home(st, s: dict) -> str:
    """El cuerpo que lo sostiene: si después se mueve, va con él."""
    for x in s["on"]:
        if isinstance(x, dict):
            if "helper" in x and x["helper"] in st.helpers:
                return st.helpers[x["helper"]]["body"]
            ref = x.get("face") or x.get("edge") or (x["corner"][0] if x.get("corner") else None)
            if ref:
                return ref.get("body") or st.first
    return ""


def op_helper(st, s: dict) -> None:
    lost = ""
    if s["how"] == "fixed":
        got = s["last"]
    else:
        try:
            got = where(st, s)
        except (O.Lost, O.Doubt) as e:
            if s["last"] is None:
                raise
            got, lost = s["last"], str(e)                      # se queda donde estaba: lo que cuelga de él no se rompe
    st.helpers[s["id"]] = {**got, "body": "" if lost else _home(st, s), "lost": lost}


def moved(h: dict, tr) -> dict:
    p = lambda v: list(O._xyz(gp_Pnt(*v).Transformed(tr)))  # noqa: E731
    d = lambda v: list(O._xyz(gp_Vec(*v).Transformed(tr)))  # noqa: E731
    return {**h, **{k: p(h[k]) for k in ("o", "c") if k in h}, **{k: d(h[k]) for k in ("x", "y", "n") if k in h}}
