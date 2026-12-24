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
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Sewing)
from OCP.BRepFill import BRepFill
from OCP.BRepLib import BRepLib
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.collections import Array1_gp_Pnt2d
from OCP.Geom import (Geom_ConicalSurface, Geom_CylindricalSurface, Geom_OffsetSurface, Geom_Plane, Geom_SphericalSurface,
                      Geom_ToroidalSurface)
from OCP.Geom2d import Geom2d_BezierCurve
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomAbs import GeomAbs_SurfaceType as ST
from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Pnt2d, gp_Vec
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
                if d is not want and _dot(d, (0, 0, 1)) < -1e-9:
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
