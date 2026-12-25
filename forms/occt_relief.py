"""Un dibujo plano puesto sobre una cara, hundido o en relieve (D-386, D-392). Solo en el proceso de OCCT.

El dibujo llega en mm, ya en contornos cerrados (`relief.shapes`). Cada contorno se lleva a dos superficies paralelas a la cara, una por dentro y otra por
fuera, y se cierran con paredes: ese cuerpo se resta o se suma.

- Envolver: el dibujo conserva sus medidas alrededor de la pieza. Solo en lo que se puede desenrollar sin estirarlo: plano, cilindro y cono.
- Recto, como un sello: baja derecho sobre la cara. En cualquiera, mientras la cara no se vuelva de canto.

Qué admite cada cara está medido en `docs/hoja_de_ruta/forms_relieve_caras.md` (`tools/medir_relieve_forms.py`).
"""
from __future__ import annotations

import functools
import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFill import BRepFill
from OCP.BRepLib import BRepLib
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.collections import Array1_gp_Pnt2d
from OCP.Geom import (Geom_ConicalSurface, Geom_CylindricalSurface, Geom_OffsetSurface, Geom_Plane, Geom_SphericalSurface,
                      Geom_ToroidalSurface)
from OCP.Geom2d import Geom2d_BezierCurve
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomAbs import GeomAbs_JoinType
from OCP.GeomAbs import GeomAbs_SurfaceType as ST
from OCP.gp import gp_Ax3, gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_ShapeEnum, TopAbs_State
from OCP.TopoDS import TopoDS

from . import occt_ops as O

SKIN = 0.02                                                    # mm que el cuerpo del dibujo pasa al otro lado de la cara, para que no quede piel
FIT = 5e-4                                                     # mm entre el dibujo y la curva que lo sigue en la cara
FLAT = {ST.GeomAbs_Plane, ST.GeomAbs_Cylinder, ST.GeomAbs_Cone}  # se desenrollan
KIND = {ST.GeomAbs_Plane: "plane", ST.GeomAbs_Cylinder: "cylinder", ST.GeomAbs_Cone: "cone", ST.GeomAbs_Sphere: "sphere", ST.GeomAbs_Torus: "torus"}


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    m = math.sqrt(_dot(a, a))
    if m < 1e-12:
        raise ValueError("Ahí la cara no tiene una dirección clara: ponlo un poco más allá")
    return tuple(c / m for c in a)


class Ground:
    """La cara donde va el dibujo, vista desde su punto de apoyo."""

    def __init__(self, face, at, up=None, angle: float = 0.0, way: str = "wrap"):
        self.face = TopoDS.Face(face)
        s = O.surface(face)
        self.type = s.GetType()
        self.kind = KIND.get(self.type, "free")
        P = gp_Pnt(*at)
        ax = {ST.GeomAbs_Cylinder: lambda: s.Cylinder().Position(), ST.GeomAbs_Cone: lambda: s.Cone().Position(),
              ST.GeomAbs_Sphere: lambda: s.Sphere().Position(), ST.GeomAbs_Torus: lambda: s.Torus().Position()}.get(self.type)
        if ax:                                                 # la costura, al lado contrario del dibujo
            a = ax()
            o, z = O._xyz(a.Location()), O._xyz(a.Direction())
            if not a.Direct():
                z = tuple(-c for c in z)
            d = tuple(p - q for p, q in zip(at, o))
            d = tuple(c - _dot(d, z) * k for c, k in zip(d, z))
            self.ax = gp_Ax3(a.Location(), gp_Dir(*z), gp_Dir(*(-c for c in _unit(d))))
        if self.type == ST.GeomAbs_Plane:
            pl = s.Plane()
            self.pl = pl.Position()
        elif self.type == ST.GeomAbs_Cylinder:
            self.R = s.Cylinder().Radius()
        elif self.type == ST.GeomAbs_Cone:
            c = s.Cone()
            self.R, self.half = c.RefRadius(), c.SemiAngle()
            if not c.Position().Direct():
                self.half = -self.half
        elif self.type == ST.GeomAbs_Sphere:
            self.R = s.Sphere().Radius()
        elif self.type == ST.GeomAbs_Torus:
            self.R, self.r = s.Torus().MajorRadius(), s.Torus().MinorRadius()
        self.free = BRep_Tool.Surface_s(self.face)
        self.surf = self.sheet(0.0)
        pr = GeomAPI_ProjectPointOnSurf(P, self.surf)
        if not pr.NbPoints():
            raise ValueError("Ese punto no está sobre la cara")
        self.u, self.v = pr.LowerDistanceParameters()
        p, du, dv = self.d1(self.surf, self.u, self.v)
        self.o = p
        n = _unit(_cross(du, dv))
        self.flip = 1.0
        if _dot(n, self._outward()) < 0:
            n, self.flip = tuple(-c for c in n), -1.0
        self.n = n
        up = self._up(up)
        x = _cross(up, n)
        c, z = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        self.x = tuple(a * c + b * z for a, b in zip(x, up))
        self.y = _cross(n, self.x)
        self.way = "wrap" if way == "wrap" and self.type in FLAT else "straight"
        if self.type == ST.GeomAbs_Plane:
            self.way = "wrap"
        self._hits: dict = {}

    def _up(self, want):
        """Hacia dónde es «arriba» en el dibujo: a lo largo de la pieza en un cilindro o un cono; en lo demás, lo que se diga o el eje Z (o Y)."""
        for d in (want, O._xyz(self.ax.Direction()) if self.type in (ST.GeomAbs_Cylinder, ST.GeomAbs_Cone) else None, (0, 0, 1), (0, 1, 0)):
            if d is None:
                continue
            k = _dot(d, self.n)
            r = tuple(a - k * b for a, b in zip(d, self.n))
            if _dot(r, r) > 0.02 * _dot(d, d):
                if d is not want and next((c for c in reversed(r) if abs(c) > 1e-6), 1) < 0:      # siempre igual, mire hacia donde mire el eje
                    r = tuple(-c for c in r)
                return _unit(r)
        raise ValueError("Ahí la cara no tiene una dirección clara")

    def _outward(self):
        """Hacia fuera de la pieza, con la cara de verdad."""
        s = BRep_Tool.Surface_s(self.face)
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*self.o), s)
        _, du, dv = self.d1(s, *pr.LowerDistanceParameters())
        n = _unit(_cross(du, dv))
        return tuple(-c for c in n) if self.face.Orientation() == O.REVERSED else n

    @staticmethod
    def d1(s, u, v):
        p, a, b = gp_Pnt(), gp_Vec(), gp_Vec()
        s.D1(u, v, p, a, b)
        return O._xyz(p), O._xyz(a), O._xyz(b)

    def sheet(self, h: float):
        """La superficie a `h` mm hacia fuera, con los mismos parámetros (u, v)."""
        h = h * getattr(self, "flip", 1.0)
        t = self.type
        if t == ST.GeomAbs_Plane:
            a = gp_Ax3(self.pl.Location(), self.pl.Direction(), self.pl.XDirection())
            return Geom_Plane(gp_Ax3(gp_Pnt(*(o + h * d for o, d in zip(O._xyz(a.Location()), O._xyz(a.Direction())))), a.Direction(), a.XDirection()))
        if t in (ST.GeomAbs_Cylinder, ST.GeomAbs_Sphere, ST.GeomAbs_Torus, ST.GeomAbs_Cone):
            small = self.R + h * math.cos(self.half) if t == ST.GeomAbs_Cone else (self.r if t == ST.GeomAbs_Torus else self.R) + h
            if small <= 1e-4:
                raise ValueError("Tan hondo se pasa del centro de la pieza")
            if t == ST.GeomAbs_Cylinder:
                return Geom_CylindricalSurface(self.ax, small)
            if t == ST.GeomAbs_Sphere:
                return Geom_SphericalSurface(self.ax, small)
            if t == ST.GeomAbs_Torus:
                return Geom_ToroidalSurface(self.ax, self.R, small)
            z = O._xyz(self.ax.Direction())
            o = gp_Pnt(*(c - h * math.sin(self.half) * d for c, d in zip(O._xyz(self.ax.Location()), z)))
            return Geom_ConicalSurface(gp_Ax3(o, self.ax.Direction(), self.ax.XDirection()), self.half, small)
        return self.free if not h else Geom_OffsetSurface(self.free, h)

    # -- del dibujo a la cara
    def exact(self) -> bool:
        """¿Vale con llevar los puntos de control de cada curva?"""
        return self.way == "wrap" and self.type in (ST.GeomAbs_Plane, ST.GeomAbs_Cylinder)

    def uv(self, p, h: float, surf) -> tuple[float, float]:
        d = tuple(self.x[k] * p[0] + self.y[k] * p[1] for k in range(3))
        if self.way != "wrap":
            return self._drop(p, d, h, surf)
        _, du, dv = self.d1(self.surf, self.u, self.v)
        a, b = _dot(d, _unit(du)), _dot(d, _unit(dv))          # mm a lo ancho y a lo largo
        if self.type == ST.GeomAbs_Plane:
            return self.u + a, self.v + b
        if self.type == ST.GeomAbs_Cylinder:
            return self.u + a / self.R, self.v + b
        k = math.sin(self.half)                                 # el cono se abre como un abanico desde su punta
        far = self.R / k + self.v
        s = 1.0 if far > 0 else -1.0
        r = math.hypot(abs(far) + s * b, a)
        if abs(far) + s * b <= 1e-6:
            raise ValueError("El dibujo pasa de la punta del cono")
        t = math.atan2(a, abs(far) + s * b)
        return self.u + t / abs(k), s * r - self.R / k

    def _drop(self, p, d, h, surf):
        """Dónde cae, derecho, un punto del dibujo."""
        near = self._hits.setdefault(h, [((0.0, 0.0), (self.u, self.v))])
        q0, (u, v) = min(near[-24:] + near[:1], key=lambda x: math.dist(x[0], p))
        n, steps = self.n, max(1, math.ceil(math.dist(q0, p) / 2.0))
        for i in range(1, steps + 1):
            q = [a + (b - a) * i / steps for a, b in zip(q0, p)]
            P = tuple(self.o[k] + self.x[k] * q[0] + self.y[k] * q[1] for k in range(3))
            for _ in range(30):
                s, du, dv = self.d1(surf, u, v)
                w = tuple(a - b for a, b in zip(P, s))
                a, b, c, e = _dot(du, self.x), _dot(dv, self.x), _dot(du, self.y), _dot(dv, self.y)
                det = a * e - b * c
                size = math.sqrt(_dot(du, du) * _dot(dv, dv))
                if abs(det) < 0.17 * size:                     # a menos de 10° de canto
                    raise ValueError("Recto no llega: la cara se vuelve de canto debajo del dibujo. Hazlo más pequeño")
                r, t = _dot(w, self.x), _dot(w, self.y)
                gu, gv = (r * e - b * t) / det, (a * t - c * r) / det
                u, v = u + gu, v + gv
                if math.hypot(r, t) < 1e-9:
                    break
            else:
                raise ValueError("Recto no llega a toda la cara. Hazlo más pequeño")
        near.append((tuple(p), (u, v)))
        return u, v

    def covers(self, uv) -> bool:
        """¿Está ese sitio del dibujo dentro de la cara?"""
        if self.surf is not self.free:
            p = self.surf.Value(*uv)
            uv = GeomAPI_ProjectPointOnSurf(p, self.free).LowerDistanceParameters()
        return BRepClass_FaceClassifier(self.face, gp_Pnt2d(*uv), 1e-6).State() != TopAbs_State.TopAbs_OUT


def bez(seg, t: float):
    if len(seg) == 2:
        return tuple(a + (b - a) * t for a, b in zip(*seg))
    s = 1 - t
    w = (s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t)
    return tuple(sum(k * p[i] for k, p in zip(w, seg)) for i in (0, 1))


DEG = 7
NODES = [0.5 - 0.5 * math.cos(math.pi * i / DEG) for i in range(DEG + 1)]


@functools.lru_cache(1)
def _solver() -> list[list[float]]:
    """La matriz que da los puntos de control de una curva de grado `DEG` a partir de sus puntos en `NODES`."""
    n = DEG + 1
    m = [[math.comb(DEG, j) * t ** j * (1 - t) ** (DEG - j) for j in range(n)] + [float(i == k) for k in range(n)] for i, t in enumerate(NODES)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        m[c] = [x / m[c][c] for x in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [r[n:] for r in m]


def _poles(g: Ground, seg, h: float, surf) -> list:
    if g.exact():
        return [g.uv(p, h, surf) for p in seg]
    q = [g.uv(bez(seg, t), h, surf) for t in NODES]
    return [tuple(sum(w * x[k] for w, x in zip(row, q)) for k in (0, 1)) for row in _solver()]


def split(g: Ground, loop, sheets) -> list:
    """El contorno partido en trozos que una sola curva sigue a menos de `FIT` en cada superficie. Los mismos trozos para todas: las dos curvas
    de una pared tienen que ir al mismo paso o la pared se cruza consigo misma."""
    out, todo = [], [(s, 0) for s in reversed(loop)]
    while todo:
        seg, deep = todo.pop()
        ok = True
        for h, surf in () if g.exact() else sheets:
            P = _poles(g, seg, h, surf)
            for t in (0.03, 0.28, 0.5, 0.72, 0.97):
                c = tuple(sum(math.comb(DEG, j) * t ** j * (1 - t) ** (DEG - j) * P[j][k] for j in range(DEG + 1)) for k in (0, 1))
                if surf.Value(*c).Distance(surf.Value(*g.uv(bez(seg, t), h, surf))) > FIT:
                    ok = False
        if ok or deep > 6:
            out.append(seg)
        else:
            a, b = _halves(seg)
            todo += [(b, deep + 1), (a, deep + 1)]
    return out


def _halves(seg):
    def mid(a, b):
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if len(seg) == 2:
        m = mid(*seg)
        return (seg[0], m), (m, seg[1])
    a, b, c = mid(seg[0], seg[1]), mid(seg[1], seg[2]), mid(seg[2], seg[3])
    d, e = mid(a, b), mid(b, c)
    m = mid(d, e)
    return (seg[0], a, d, m), (m, e, c, seg[3])


def _loop(g: Ground, loop, h: float, surf) -> list:
    verts, out = [BRepBuilderAPI_MakeVertex(surf.Value(*g.uv(s[0], h, surf))).Vertex() for s in loop], []
    for i, seg in enumerate(loop):
        q = _poles(g, seg, h, surf)
        P = Array1_gp_Pnt2d(1, len(q))
        for k, x in enumerate(q, 1):
            P.SetValue(k, gp_Pnt2d(*x))
        m = BRepBuilderAPI_MakeEdge(Geom2d_BezierCurve(P), surf, verts[i], verts[(i + 1) % len(verts)], 0.0, 1.0)
        if not m.IsDone():
            raise ValueError("Una línea del dibujo no se puede llevar a la cara")
        BRepLib.BuildCurves3d_s(m.Edge())
        out.append(m.Edge())
    return out


def tool(g: Ground, region: dict, low: float, high: float, fid: str, k: int):
    """El cuerpo de una mancha del dibujo, de `low` a `high` mm de la cara."""
    sheets, caps, walls = [], [], []
    both = [(h, g.sheet(h)) for h in (low, high)]
    parts = [split(g, lp, both) for lp in (region["outer"], *region["holes"])]
    for h, surf in both:
        loops = [_loop(g, lp, h, surf) for lp in parts]
        mk = None
        for i, es in enumerate(loops):
            w = BRepBuilderAPI_MakeWire()
            for e in es if g.flip > 0 else reversed(es):       # en una cara que mira hacia dentro, el dibujo va del revés para la superficie
                w.Add(e if g.flip > 0 else TopoDS.Edge(e.Reversed()))
            if not w.IsDone():
                raise ValueError("Un contorno del dibujo no se cierra")
            if mk is None:
                mk = BRepBuilderAPI_MakeFace(surf, w.Wire(), True)
            else:
                mk.Add(w.Wire())
        if not mk.IsDone():
            raise ValueError("Un contorno del dibujo no da una cara")
        caps.append(mk.Face())
        sheets.append([e for es in loops for e in es])
    sew = BRepBuilderAPI_Sewing(1e-3)
    for f in caps:
        sew.Add(f)
    for a, b in zip(*sheets):
        walls.append(BRepFill.Face_s(a, b))
        sew.Add(walls[-1])
    sew.Perform()
    shells = O.subshapes(sew.SewedShape(), TopAbs_ShapeEnum.TopAbs_SHELL)
    if len(shells) != 1 or sew.NbFreeEdges():
        raise ValueError("El dibujo no cierra sobre esa cara")
    solid = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shells[0])).Solid()
    BRepLib.OrientClosedSolid_s(solid)
    b = O.Body(solid)
    for f, name in ((caps[0], "low"), (caps[1], "high"), *((w, "side") for w in walls)):
        b.tag(sew.ModifiedSubShape(f), [f"{fid}/{name}/{k}"])
    return b


# ------------------------------------------------------------------ la operación
def _flat(loop, n: int = 6) -> list:
    return [bez(s, i / k) for s in loop for k in (1 if len(s) == 2 else n,) for i in range(k)]


def _rounds(face) -> tuple[list, list[list]]:
    """El borde de fuera y el de cada agujero, en puntos."""
    face = TopoDS.Face(face)
    outer = BRepTools.OuterWire_s(face)
    rim, holes = [], []
    for w in O.subshapes(face, TopAbs_ShapeEnum.TopAbs_WIRE):
        ps = []
        for e in O.subshapes(w, O.EDGE):
            if BRep_Tool.Degenerated_s(TopoDS.Edge(e)):
                continue
            c = BRepAdaptor_Curve(TopoDS.Edge(e))
            a, z = c.FirstParameter(), c.LastParameter()
            n = 1 if c.GetType().name == "GeomAbs_Line" else 24
            ps += [O._xyz(c.Value(a + (z - a) * i / n)) for i in range(n + 1)]
        if w.IsSame(outer):
            rim = ps
        else:
            holes.append(ps)
    return rim, holes


def _span(g: Ground, rim) -> tuple[list[float], list[float]]:
    """La cara en mm del dibujo, desde el punto de apoyo: ([x mínima, y mínima], [x máxima, y máxima]). En lo curvo, desenrollada si se puede."""
    if g.type in (ST.GeomAbs_Cylinder, ST.GeomAbs_Cone):
        ps = []
        for p in rim:
            u, v = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), g.surf).LowerDistanceParameters()
            r = g.R + (v if g.type == ST.GeomAbs_Cone else 0) * math.sin(getattr(g, "half", 0.0))
            ps.append(((u - g.u) * r, v - g.v))
        whole = 2 * math.pi * min(abs(g.R + (v if g.type == ST.GeomAbs_Cone else 0) * math.sin(getattr(g, "half", 0.0))) for v in (g.v,))
        _, du, dv = g.d1(g.surf, g.u, g.v)
        a, b = _unit(du), _unit(dv)
        out = [(x * _dot(a, g.x) + y * _dot(b, g.x), x * _dot(a, g.y) + y * _dot(b, g.y)) for x, y in ps]
        us = [p[0] for p in ps]
        if max(us) - min(us) > 0.955 * whole:                  # da la vuelta entera: el borde no dice dónde acaba
            vs = [p[1] for p in ps]
            c = [(x, y) for x in (-whole / 2, whole / 2) for y in (min(vs), max(vs))]
            out = [(x * _dot(a, g.x) + y * _dot(b, g.x), x * _dot(a, g.y) + y * _dot(b, g.y)) for x, y in c]
    else:
        out = [tuple(_dot([a - b for a, b in zip(p, g.o)], d) for d in (g.x, g.y)) for p in rim]
    if not out:
        return [-1e4, -1e4], [1e4, 1e4]
    return [min(p[k] for p in out) for k in (0, 1)], [max(p[k] for p in out) for k in (0, 1)]


def _inside(p, loop) -> bool:
    on = False
    for a, b in zip(loop, loop[1:] + loop[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            on = not on
    return on


def _turned(regs: list[dict], deg: float) -> list[tuple]:
    """Los puntos de los contornos con el dibujo ya girado, en los ejes de la cara."""
    c, n = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(p[0] * c - p[1] * n, p[0] * n + p[1] * c) for r in regs for p in _flat(r["outer"])]


def seat(st, s: dict):
    """(apoyo ya en su sitio, la cara): la cara tocada o, si ahora está en trozos, el que queda más cerca."""
    b = st.body
    if b is None:
        raise ValueError("No hay pieza donde ponerlo")
    faces = [TopoDS.Face(b.map.FindKey(i + 1)) for i in O.find_faces(b, st.kin, s["face"])]
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*s["at"])).Vertex()
    face = faces[0] if len(faces) == 1 else min(faces, key=lambda f: BRepExtrema_DistShapeShape(v, f).Value())
    g = Ground(face, s["at"], None, 0.0, s["way"])
    if s["center"]:
        lo, hi = _span(g, _rounds(face)[0])
        mid = [(a + b) / 2 for a, b in zip(lo, hi)]
        if g.type in FLAT or g.type == ST.GeomAbs_Plane:
            w = Ground(face, s["at"], None, 0.0, "wrap")
            g = Ground(face, O._xyz(w.surf.Value(*w.uv(mid, 0.0, w.surf))), None, 0.0, s["way"])
    move = list(s["move"])
    if s["center"] and any(s["to"]):                           # pegado a un borde: lo sigue aunque la cara crezca
        lo, hi = _span(g, _rounds(face)[0])
        pts = _turned(s["shapes"], s["angle"])
        for k, way in enumerate(s["to"]):
            if way:
                move[k] += lo[k] + s["gap"] - min(p[k] for p in pts) if way < 0 else hi[k] - s["gap"] - max(p[k] for p in pts)
    if s["angle"] or any(move):
        g = Ground(face, O._xyz(g.surf.Value(*g.uv(move, 0.0, g.surf))), None, s["angle"], s["way"])
    return g, face


def review(g: Ground, face, st, s: dict, regs: list[dict], low: float) -> dict:
    """Lo que hay que saber antes de hacerlo: si cabe, qué agujeros pisa y cuánto material queda debajo."""
    rim, holes = _rounds(face)
    lo, hi = _span(g, rim)
    pts = [p for r in regs for p in _flat(r["outer"])]
    a, b = [min(p[k] for p in pts) for k in (0, 1)], [max(p[k] for p in pts) for k in (0, 1)]
    out = {"kind": g.kind, "way": g.way, "deep": s["deep"], "depth": s["depth"], "size": [b[k] - a[k] for k in (0, 1)], "face": [hi[k] - lo[k] for k in (0, 1)],
           "frame": {"o": list(g.o), "x": list(g.x), "y": list(g.y), "n": list(g.n)}, "holes": 0, "past": False, "left": None,
           "span": [lo, hi], "near": [], "around": 0}
    out["past"] = any(a[k] < lo[k] - 1e-6 or b[k] > hi[k] + 1e-6 for k in (0, 1))
    flat = g.type == ST.GeomAbs_Plane
    loops = [[_flat(lp) for lp in (r["outer"], *r["holes"])] for r in regs]
    for h in holes:
        if not flat or len(h) < 3:
            continue
        q = [tuple(_dot([c - d for c, d in zip(p, g.o)], ax) for ax in (g.x, g.y)) for p in h]
        if len(out["near"]) < 300:
            out["near"].append([min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)])
        if min(p[0] for p in q) > b[0] or max(p[0] for p in q) < a[0] or min(p[1] for p in q) > b[1] or max(p[1] for p in q) < a[1]:
            continue
        m = (sum(p[0] for p in q) / len(q), sum(p[1] for p in q) / len(q))
        q.sort(key=lambda p: math.atan2(p[1] - m[1], p[0] - m[0]))
        if any(sum(_inside(p, lp) for lp in r) % 2 for p in q for r in loops) or any(_inside(p, q) for r in loops for p in r[0]):
            out["around" if s["around"] else "holes"] += 1
    step = max(1, len(pts) // 160)
    if not out["past"]:
        off = [p for p in pts[::step] if not g.covers(g.uv(p, 0.0, g.surf))]
        out["past"] = bool(off) and not out["holes"] and not out["around"]
    if s["deep"]:
        ray, left = IntCurvesFace_ShapeIntersector(), []
        ray.Load(st.body.shape, 1e-6)
        for p in pts[::max(1, len(pts) // 40)]:
            surf = g.sheet(low)
            if (out["around"] or out["holes"]) and not g.covers(g.uv(p, 0.0, g.surf)):
                continue                                       # cae en un agujero: ahí no se graba
            u, v = g.uv(p, low, surf)
            q, du, dv = g.d1(surf, u, v)
            n = _unit(_cross(du, dv))
            n = n if _dot(n, g.n) < 0 else tuple(-c for c in n)
            ray.Perform(gp_Lin(gp_Pnt(*(c - 1e-4 * d for c, d in zip(q, n))), gp_Dir(*n)), 0.0, 1e6)
            ds = [ray.WParameter(i) for i in range(1, ray.NbPnt() + 1)]
            inside = len({round(x, 5) for x in ds}) % 2
            left.append(max(0.0, min(ds) - 1e-4) if ds and inside else 0.0)
        out["left"] = min(left, default=None)
    out["box"] = _frame(g, a, b, SKIN if s["deep"] else s["depth"])
    return out


def _frame(g: Ground, a, b, h: float) -> list | None:
    """El marco del dibujo sobre la cara: cuatro lados en puntos, para enseñarlo y tirar de él."""
    try:
        surf = g.sheet(h)
        cs = [(a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1])]
        n = 1 if g.type == ST.GeomAbs_Plane else 12
        return [[O._xyz(surf.Value(*g.uv(tuple(p + (q - p) * i / n for p, q in zip(c, d)), h, surf))) for i in range(n + 1)] for c, d in zip(cs, cs[1:] + cs[:1])]
    except ValueError:
        return None


def op_relief(st, s: dict) -> None:
    g, face = seat(st, s)
    regs = s["shapes"]
    low, high = (-s["depth"], SKIN) if s["deep"] else (-SKIN, s["depth"])
    if g.kind in ("cylinder", "cone") and g.way == "wrap":
        wide = max(abs(p[0]) for r in regs for p in _flat(r["outer"]))
        if wide > 0.97 * math.pi * abs(g.R + (g.v * math.sin(g.half) if g.kind == "cone" else 0)):
            raise ValueError("Da la vuelta entera y se pisa a sí mismo. Hazlo más pequeño")
    info = review(g, face, st, s, regs, low)
    st.reliefs = {**st.reliefs, s["id"]: {**info, "body": st.focus}}
    try:
        _apply(st, s, g, regs, low, high, info, face)
    except ValueError as e:
        e.info = info                                          # aunque no salga, la tarjeta puede decir por qué y ofrecer el arreglo
        raise


def _columns(g: Ground, face, air: float, low: float, high: float, fid: str) -> list:
    """Una columna por agujero de una cara plana, `air` mm más ancha: lo que hay dentro no se toca."""
    out, outer = [], BRepTools.OuterWire_s(TopoDS.Face(face))
    for w in O.subshapes(face, TopAbs_ShapeEnum.TopAbs_WIRE):
        if w.IsSame(outer):
            continue
        disc = BRepBuilderAPI_MakeFace(TopoDS.Wire(w), True)
        best, big = None, abs(O.area(disc.Face())[0]) if disc.IsDone() else 0.0
        for d in (air, -air) if disc.IsDone() else ():         # crece hacia fuera sea cual sea el sentido del borde
            mk = BRepOffsetAPI_MakeOffset(disc.Face(), GeomAbs_JoinType.GeomAbs_Arc)
            mk.Perform(d)
            for x in O.subshapes(mk.Shape(), TopAbs_ShapeEnum.TopAbs_WIRE) if mk.IsDone() and not mk.Shape().IsNull() else ():
                f = BRepBuilderAPI_MakeFace(TopoDS.Wire(x), True)
                if f.IsDone() and abs(O.area(f.Face())[0]) > big:
                    best, big = f.Face(), abs(O.area(f.Face())[0])
        if best is None:
            raise ValueError("No se puede rodear ese agujero. Mueve el dibujo")
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(*(c * (low - 1) for c in g.n)))
        solid = TopoDS.Solid(BRepPrimAPI_MakePrism(BRepBuilderAPI_Transform(best, t, True).Shape(), gp_Vec(*(c * (high - low + 2) for c in g.n))).Shape())
        BRepLib.OrientClosedSolid_s(solid)                     # el borde de un agujero va al revés: sin esto, la columna puede salir del revés
        b = O.Body(solid)
        for i in range(b.map.Extent()):
            b.tag(b.map.FindKey(i + 1), [f"{fid}/around/{len(out)}"])
        out.append(b)
    return out


def _apply(st, s: dict, g: Ground, regs, low: float, high: float, info: dict, face) -> None:
    tools = [tool(g, r, low, high, s["id"], i) for i, r in enumerate(regs)]
    if info["around"]:
        cols = _columns(g, face, s["around"], low, high, s["id"])
        tools = [b for b in (O._boolean(BRepAlgoAPI_Cut, b, cols) for b in tools) if O.subshapes(b.shape, O.SOLID)]
        if not tools:
            raise ValueError("Todo el dibujo cae en los agujeros: muévelo")
    if st.dry is not None:
        st.dry += tools
        return
    was = len(O.subshapes(st.body.shape, O.SOLID))
    try:
        new = O._boolean(BRepAlgoAPI_Cut if s["deep"] else BRepAlgoAPI_Fuse, st.body, tools)
    except ValueError:
        raise ValueError("No se ha podido hacer sobre esa cara. Muévelo un poco o hazlo más pequeño") from None
    if abs(new.volume() - st.body.volume()) < 1e-9:
        raise ValueError("El dibujo no toca la pieza")
    if len(O.subshapes(new.shape, O.SOLID)) > was:
        raise ValueError("Rompería la pieza en trozos: hazlo menos hondo" if s["deep"] else "Una parte se quedaría en el aire: muévelo o hazlo más pequeño")
    if not new.ok(st.body):
        raise ValueError("Ahí se sale de la cara y no se puede hacer. Hazlo más pequeño" if info["past"] or info["holes"]
                         else "No sale un sólido bueno sobre esa cara. Muévelo un poco o cambia su tamaño")
    st.home[s["id"]] = st.focus
    st.tools[s["id"]] = [*st.tools.get(s["id"], ()), *(("cut" if s["deep"] else "add", b) for b in tools)]
    st.body = new
