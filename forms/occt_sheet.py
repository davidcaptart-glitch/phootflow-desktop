"""Leer una chapa plegada (dentro del proceso del motor; solo lo importa `occt_worker`). D-266.

De un sólido saca su espesor y sus dos pieles: las caras planas y cilíndricas de un lado, unidas por aristas tangentes.
Cada cara va en coordenadas propias, vista desde fuera de la chapa: las planas en mm; los pliegues, `f` (0 a 1 a lo largo
del giro) y `z` (mm a lo largo del eje), para que `forms.sheet` les dé el ancho que toque sin volver a preguntar. Lo que no
es chapa que se pueda abrir (conos, embuticiones, bordes biselados) se dice en `odd`, nunca se aproxima aquí.
"""
from __future__ import annotations

import collections
import math

from OCP.BOPTools import BOPTools_AlgoTools3D
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepTools import BRepTools
from OCP.Geom import Geom_TrimmedCurve
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomConvert import GeomConvert
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Vec
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.IntTools import IntTools_Context
from OCP.TopAbs import TopAbs_State
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import sheet as S

SMOOTH = math.cos(math.radians(0.5))              # dos caras siguen si sus normales casi coinciden
SQUARE = math.sin(math.radians(0.2))              # un canto es recto si está a 90° con esta holgura
SAME_T = 0.005                                    # lo que puede variar el espesor, relativo
STEPS = 24                                        # tramos en que se mira una arista curva dentro de un pliegue
TAU = 2 * math.pi


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _unit(a):
    m = math.sqrt(_dot(a, a))
    return tuple(x / m for x in a)


class Face:
    """Una cara de la pieza con lo que hace falta para medirla."""

    def __init__(self, k: int, f):
        self.k, self.f = k, TopoDS.Face(f)
        self.raw = O.BRepAdaptor_Surface(self.f)
        s = O.surface(self.f)
        self.kind = O.SURF.get(s.GetType(), "other")
        self.area = abs(O.area(self.f)[0])
        self.t = None                                          # espesor medido aquí
        self.twin = None                                       # cara de enfrente
        if self.kind == "cylinder":
            c = s.Cylinder()
            self.o, self.d, self.r = O._xyz(c.Axis().Location()), _unit(O._xyz(c.Axis().Direction())), c.Radius()

    def at(self, u: float, v: float):
        """(punto, normal hacia fuera)"""
        p, a, b = gp_Pnt(), gp_Vec(), gp_Vec()
        self.raw.D1(u, v, p, a, b)
        n = O._xyz(a.Crossed(b))
        m = math.sqrt(_dot(n, n))
        if m < 1e-12:
            return O._xyz(p), None
        k = (-1 if self.f.Orientation() == O.REVERSED else 1) / m
        return O._xyz(p), tuple(x * k for x in n)

    def points(self) -> list:
        """Puntos de dentro, para medir el espesor sin caer en un agujero."""
        a, b, c, d = BRepTools.UVBounds_s(self.f)
        out = []
        for i in (0.5, 0.17, 0.83, 0.33, 0.67):
            for j in (0.5, 0.21, 0.79, 0.37, 0.63):
                u, v = a + (b - a) * i, c + (d - c) * j
                if BRepClass_FaceClassifier(self.f, gp_Pnt2d(u, v), 1e-6).State() == TopAbs_State.TopAbs_IN:
                    out.append(self.at(u, v))
                if len(out) == 7:
                    return out
        if not out:
            p, q = gp_Pnt(), gp_Pnt2d()
            BOPTools_AlgoTools3D.PointInFace_s(self.f, p, q, IntTools_Context())
            out.append(self.at(q.X(), q.Y()))
        return out

    def normal(self, p):
        """La normal hacia fuera en un punto de la cara."""
        if self.kind == "plane":
            return self.n
        if self.kind == "cylinder":
            w = _sub(p, self.o)
            h = _dot(w, self.d)
            n = _unit(tuple(a - h * b for a, b in zip(w, self.d)))
            return tuple(-x for x in n) if self.hollow else n
        g = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), O.BRep_Tool.Surface_s(self.f))
        return self.at(*g.LowerDistanceParameters())[1] if g.NbPoints() else None


def _measure(face: Face, ray, index) -> None:
    """El espesor que hay debajo de la cara y qué cara tiene enfrente, solo si van paralelas."""
    seen = collections.Counter()
    pts = face.points()
    for p, n in pts:
        if n is None:
            continue
        if face.kind == "plane":
            face.n = n
        else:
            w = _sub(p, face.o)
            face.hollow = _dot(n, tuple(a - _dot(w, face.d) * b for a, b in zip(w, face.d))) < 0
        ray.Perform(gp_Lin(gp_Pnt(*p), gp_Dir(*(-x for x in n))), 1e-5, 1e6)
        hits = sorted((ray.WParameter(i), i) for i in range(1, ray.NbPnt() + 1))
        if not hits:
            continue
        w, i = hits[0]
        k = index.FindIndex(ray.Face(i)) - 1
        seen[(round(w, 6), k)] += 1
    face.hits = seen


def _parallel(a: Face, b: Face, t: float) -> bool:
    if a.kind != b.kind:
        return False
    if a.kind == "plane":
        return _dot(a.n, b.n) < -SMOOTH
    if abs(_dot(a.d, b.d)) < SMOOTH or a.hollow == b.hollow:
        return False
    w = _sub(b.o, a.o)
    off = math.sqrt(max(_dot(w, w) - _dot(w, a.d) ** 2, 0.0))
    return off < 0.01 * t + 1e-4 and abs(abs(a.r - b.r) - t) < 0.01 * t + 1e-4


# ---------------------------------------------------------------------------------------------- aristas en coordenadas propias
def _ends(c):
    return O._xyz(c.Value(c.FirstParameter())), O._xyz(c.Value(c.LastParameter()))


def _flat_edge(e, fr: O.Frame) -> dict:
    """Una arista de una cara plana, exacta, en el plano de la cara."""
    def pt(p):
        w = _sub(p, fr.o)
        return [_dot(w, fr.x), _dot(w, fr.y)]
    c = O.curve(e)
    kind = O.CURVE.get(c.GetType())
    a, z = _ends(c)
    if kind == "line":
        return {"type": "line", "a": pt(a), "b": pt(z)}
    if kind == "circle":
        g = c.Circle()
        q = pt(O._xyz(g.Location()))
        span = c.LastParameter() - c.FirstParameter()
        if span >= TAU - 1e-9:
            return {"type": "circle", "c": q, "r": g.Radius()}
        s = pt(a)
        turn = 1 if _dot(O._xyz(g.Axis().Direction()), fr.n) > 0 else -1
        return {"type": "arc", "c": q, "r": g.Radius(), "a0": math.atan2(s[1] - q[1], s[0] - q[0]), "sweep": turn * span}
    r = O.BRepAdaptor_Curve(e)                                 # elipse, B-spline…: su B-spline racional es exacta
    g = Geom_TrimmedCurve(O.BRep_Tool.Curve_s(e, 0.0, 1.0), r.FirstParameter(), r.LastParameter())
    b = GeomConvert.CurveToBSplineCurve_s(g)
    if b.IsPeriodic():
        b.SetNotPeriodic()
    knots = [b.Knot(i) for i in range(1, b.NbKnots() + 1) for _ in range(b.Multiplicity(i))]
    n = b.NbPoles()
    w = [b.Weight(i) for i in range(1, n + 1)] if b.IsRational() else None
    return {"type": "bspline", "degree": b.Degree(), "poles": [pt(O._xyz(b.Pole(i))) for i in range(1, n + 1)], "knots": knots, "weights": w}


class Bend:
    """Las coordenadas (f, z) de una cara cilíndrica vista desde fuera."""

    def __init__(self, face: Face, edges: list):
        self.face = face
        self.x = _unit(_cross(face.d, (1, 0, 0) if abs(face.d[0]) < 0.9 else (0, 1, 0)))
        self.y = _cross(face.d, self.x)
        self.side = -1 if face.hollow else 1
        arcs = []
        for e in edges:
            c = O.BRepAdaptor_Curve(e)
            a, z = c.FirstParameter(), c.LastParameter()
            q = [self._angle(O._xyz(c.Value(a + (z - a) * k / 256))) for k in range(257)]
            for m in range(1, 257):
                q[m] = q[m - 1] + (q[m] - q[m - 1] + math.pi) % TAU - math.pi
            arcs.append((min(q), max(q)))
        arcs = sorted((a % TAU, a % TAU + z - a) for a, z in arcs)
        end, gap, start = max(z for _, z in arcs) - TAU, -1.0, 0.0
        for a, z in arcs:                                      # el hueco más grande que no toca ninguna arista: por ahí empieza
            if a - end > gap:
                gap, start = a - end, a
            end = max(end, z)
        self.closed = gap < 1e-4
        self.u0, self.angle = start, TAU - max(gap, 0.0)

    def _angle(self, p) -> float:
        w = _sub(p, self.face.o)
        return math.atan2(_dot(w, self.y), _dot(w, self.x))

    def at(self, p, near=None):
        """(f, z); `near` = la f del punto anterior, para no saltar una vuelta."""
        u = (self._angle(p) - self.u0 + 1e-7) % TAU - 1e-7
        f = u / self.angle
        if near is not None:
            turn = TAU / self.angle
            f += round((near - f) / turn) * turn if self.side > 0 else round((1 - near - f) / turn) * turn
        return (f if self.side > 0 else 1 - f), _dot(_sub(p, self.face.o), self.face.d)

    def edge(self, e) -> dict:
        c = O.curve(e)
        a, z = c.FirstParameter(), c.LastParameter()
        mid = self.at(O._xyz(c.Value((a + z) / 2)))
        n = STEPS // 2
        up, dn = [mid], [mid]
        for k in range(1, n + 1):                              # del centro hacia los lados: en los extremos hay dos valores posibles
            h = (z - a) / 2 * k / n
            up.append(self.at(O._xyz(c.Value((a + z) / 2 + h)), up[-1][0]))
            dn.append(self.at(O._xyz(c.Value((a + z) / 2 - h)), dn[-1][0]))
        p = dn[:0:-1] + up
        r, (A, B) = self.face.r * self.angle, (p[0], p[-1])
        L = math.hypot((B[0] - A[0]) * r, B[1] - A[1])
        if L > 1e-7:                                           # sigue el eje, lo cruza a escuadra o va en hélice: recta al abrir
            off = max(abs((q[0] - A[0]) * r * (B[1] - A[1]) - (q[1] - A[1]) * (B[0] - A[0]) * r) / L for q in p)
            if off < 1e-6:
                return {"type": "line", "a": list(A), "b": list(B)}
        return {"type": "curve", "pts": [list(q) for q in p]}


# ---------------------------------------------------------------------------------------------- la chapa
def _thickness(faces: list) -> float | None:
    """El espesor que más superficie tiene."""
    got = collections.defaultdict(float)
    for f in faces:
        for (w, k), n in f.hits.items():
            if k >= 0 and _parallel(f, faces[k], w):
                got[w] += f.area * n / sum(f.hits.values())
    if not got:
        return None
    best = max(got, key=lambda w: sum(a for x, a in got.items() if abs(x - w) <= SAME_T * w))
    near = [(x, a) for x, a in got.items() if abs(x - best) <= SAME_T * best]
    return sum(x * a for x, a in near) / sum(a for _, a in near)


def read(shape) -> dict:
    """{t, volume, skins: [piel, piel], odd: […]}; `skins` va de la que tiene más superficie a la que menos."""
    body = O.unify(O.Body(shape))
    shape = body.shape
    faces = [Face(i, f) for i, (f, _) in enumerate(body.faces())]
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(shape, 1e-6)
    for f in faces:
        f.hits, f.n, f.hollow = collections.Counter(), None, False
        if f.kind in ("plane", "cylinder"):
            _measure(f, ray, body.map)
    ok = [f for f in faces if f.hits]
    t = _thickness(faces)
    if t is None and any(f.kind == "cone" for f in faces):
        raise ValueError("Es una chapa cónica: de momento solo se despliegan caras planas y pliegues cilíndricos")
    if t is None or not ok:
        raise ValueError("No se ve ninguna chapa: no hay dos caras paralelas con material entre ellas")
    for f in ok:
        for (w, k), _n in f.hits.most_common():
            if k >= 0 and abs(w - t) <= max(SAME_T * t, 2e-3) and _parallel(f, faces[k], w):
                f.t, f.twin = w, k
                break
    near = collections.defaultdict(list)                       # cara -> [(arista, la otra, sigue)]
    for e, i, j in body.edges():
        c = O.BRepAdaptor_Curve(e)
        p = O._xyz(c.Value((c.FirstParameter() + c.LastParameter()) / 2))
        a, b = (faces[k].normal(p) for k in (i, j))
        cos = _dot(a, b) if a and b else 0.0
        near[i].append((e, j, cos))
        near[j].append((e, i, cos))
    skins, used = [], set()
    first = max((f for f in ok if f.t), key=lambda f: (f.kind == "plane", f.area), default=None)
    if first is None:
        raise ValueError("No se ve ninguna chapa")
    local: dict = {}
    for start in (first.k, first.twin):
        s = _skin(faces, near, start, used)
        local.update(s.pop("local"))
        skins.append(s)
    odd = _odd(faces, near, used, t, local)
    return {"t": t, "volume": O.volume(shape), "area": sum(f.area for f in faces), "skins": skins, "odd": odd,
            "faces": len(faces)}


def _skin(faces, near, start: int, used: set) -> dict:
    order, seen, links, odd = [start], {start}, [], []
    for i in order:                                            # crece mientras se recorre
        for e, j, cos in near[i]:
            if cos < SMOOTH:
                continue
            if faces[j].t is None:
                odd.append({"kind": faces[j].kind, "face": j, "at": _mid(e), "on": i, "e": e})
                continue
            if j not in seen:
                seen.add(j)
                order.append(j)
            if i < j:
                links.append((e, i, j))
    used |= seen
    out, local = [], {}
    for i in order:
        f = faces[i]
        own = [e for e in O.subshapes(f.f, O.EDGE) if not O.BRep_Tool.Degenerated_s(TopoDS.Edge(e))]
        own = [TopoDS.Edge(e) for e in own]
        seam = [e for e in own if O.BRep_Tool.IsClosed_s(e, f.f)]
        own = [e for e in own if not any(e.IsSame(x) for x in seam)]
        d = {"face": i, "kind": f.kind, "area": f.area}
        if f.kind == "plane":
            fr = O.Frame(f.points()[0][0], _any(f.n), f.n)
            local[i] = lambda e, fr=fr: _flat_edge(e, fr)
        else:
            b = Bend(f, own)
            local[i] = b.edge
            d.update(axis=[list(f.o), list(f.d)], r=f.r, hollow=f.hollow, angle=b.angle, closed=b.closed or bool(seam),
                     mid=[math.cos(b.u0 + b.angle / 2) * x + math.sin(b.u0 + b.angle / 2) * y for x, y in zip(b.x, b.y)])
        d["edges"] = []
        for e in own:
            j, cos = next(((j, cos) for x, j, cos in near[i] if x.IsSame(e)), (-1, 0.0))
            if cos >= SMOOTH and j in seen:
                continue
            d["edges"].append({**local[i](e), "at": _mid(e), "square": abs(cos) < SQUARE or cos >= SMOOTH, "wall": faces[j].kind if j >= 0 else ""})
        out.append(d)
    for o in odd:
        o["edge"] = local[o["on"]](o.pop("e"))
    return {"local": local, "faces": out, "odd": odd, "links": [{"a": i, "b": j, "ea": local[i](e), "eb": local[j](e), "at": _mid(e)} for e, i, j in links]}


def _any(n):
    x = (1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0)
    k = _dot(x, n)
    return _unit(tuple(a - k * b for a, b in zip(x, n)))


def _mid(e) -> list:
    c = O.BRepAdaptor_Curve(e)
    return list(O._xyz(c.Value((c.FirstParameter() + c.LastParameter()) / 2)))


def _odd(faces, near, used: set, t: float, local: dict) -> list:
    """Trozos de chapa del mismo espesor a los que se llega por una arista viva: un pliegue sin radio."""
    out, seen = [], set()
    for f in faces:
        if f.k in used or f.t is None or f.twin in used or f.k in seen or f.area < t * t:
            continue
        for e, j, _cos in near[f.k]:
            if j in used and faces[j].t:
                seen |= {f.k, f.twin}
                out.append({"kind": "sharp", "face": f.k, "at": _mid(e), "on": j, "edge": local[j](e)})
                break
    return out


def _sheet(data, d, progress) -> dict:
    """{steps, body?} → la chapa leída."""
    st, failed, _ = O.run(data["steps"], progress)
    if failed:
        raise ValueError(failed[0]["message"])
    b = st.bodies.get(data.get("body") or st.first)
    if b is None:
        raise ValueError("La pieza no tiene volumen")
    solids = O.subshapes(b.shape, O.SOLID)
    if len(solids) != 1:
        raise ValueError(f"Son {len(solids)} sólidos sueltos: la chapa tiene que ser una sola pieza")
    return read(solids[0])


def _unfold(data, d, progress) -> dict:
    """Desplegar no necesita OCCT, pero aquí tiene plazo y se puede cancelar (`forms.sheet.unfold_in`)."""
    return S.unfold(**data)


OPS = {"sheet": _sheet, "unfold": _unfold}
