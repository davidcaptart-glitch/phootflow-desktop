"""El ajuste entre dos piezas que se imprimen y encajan (`forms.doc`, operación `fit`). Solo en el proceso de OCCT.

Las dos se dibujan a medida, tocándose. Las paredes por las que una entra en la otra se meten `gap` mm en la pieza `body` (si es la que entra, adelgaza; si es la
que recibe, su hueco se agranda); donde apoya, sigue tocando. En la boca, `lead` mm de entrada a `angle` grados.
"""
from __future__ import annotations

import math

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
from OCP.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Mode
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_JoinType
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_Orientation
from OCP.TopoDS import TopoDS

from . import occt_ops as O


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _normals(face) -> list[tuple]:
    """Hacia dónde mira la cara, en nueve sitios."""
    s = O.surface(face)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    out = []
    for a in (0.2, 0.5, 0.8):
        for b in (0.2, 0.5, 0.8):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            s.D1(u0 + a * (u1 - u0), v0 + b * (v1 - v0), p, du, dv)
            n = du.Crossed(dv)
            if n.Magnitude() > 1e-12:
                k = (-1 if face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED else 1) / n.Magnitude()
                out.append((n.X() * k, n.Y() * k, n.Z() * k))
    return out


def _box(shape) -> Bnd_Box:
    b = Bnd_Box()
    BRepBndLib.Add_s(shape, b)
    b.Enlarge(1e-6)
    return b


def touching(a: O.Body, b: O.Body) -> list[int]:
    """Las caras de `a` que apoyan en alguna de `b`."""
    fb = [(f, _box(f), O.surface(f).GetType()) for f, _ in b.faces()]
    out = []
    for i, (f, _) in enumerate(a.faces()):
        x, kind = _box(f), O.surface(f).GetType()
        for g, y, other in fb:
            if other != kind or x.IsOut(y):
                continue
            mk = O.BRepAlgoAPI_Common(f, g)
            if mk.IsDone() and O.subshapes(mk.Shape(), O.FACE) and O.area(mk.Shape())[0] > 1e-6:
                out.append(i)
                break
    return out


def _ways(normals: dict[int, list]) -> list[tuple]:
    """(dirección, paredes, apoyos) posibles: por dónde puede entrar una en otra sin que ninguna cara lo impida. Si en alguna apoya, solo esas."""
    ns = [n for v in normals.values() for n in v]
    tries: list[tuple] = []

    def add(v):
        m = math.sqrt(_dot(v, v))
        if m > 1e-6:
            v = tuple(c / m for c in v)
            if all(abs(abs(_dot(v, w)) - 1) > 1e-9 for w in tries):
                tries.append(v)
    for i, a in enumerate(ns):
        add(a)
        for b in ns[i + 1:]:
            add((a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]))
        if len(tries) > 60:
            break
    out = []
    for v in tries:
        for d in (v, tuple(-c for c in v)):
            got = _sides(normals, d)
            if got and got[0]:
                out.append((d, *got))
    seat = [w for w in out if w[2]]
    return seat or out


def _sides(normals: dict[int, list], d) -> tuple[list, list] | None:
    """(paredes, apoyos) si se entra hacia `d`; None si una cara lo impide."""
    walls, seats = [], []
    for i, ns in normals.items():
        ks = [_dot(n, d) for n in ns]
        if all(abs(k) < 1e-6 for k in ks):
            walls.append(i)
        elif all(k > 1e-6 for k in ks):
            seats.append(i)
        else:
            return None
    return walls, seats


def op_fit(st: O.State, s: dict) -> None:
    a, b, fid, gap = st.body, st.bodies.get(s["to"]), s["id"], s["gap"]
    if a is None or b is None:
        raise O.Lost("La otra pieza del ajuste ya no está")
    if O._common(a, b) > 1e-6 * min(a.volume(), b.volume()):
        raise ValueError("Las dos piezas se meten una en otra: dibújalas a medida, tocándose, y la holgura la pone el ajuste")
    idx = touching(a, b)
    if not idx:
        raise ValueError("Las dos piezas no se tocan por ninguna cara: dibújalas a medida, tocándose, y la holgura la pone el ajuste")
    normals = {i: _normals(TopoDS.Face(a.map.FindKey(i + 1))) for i in idx}
    if s.get("dir") is not None:
        back = isinstance(s["dir"], str) and s["dir"].startswith("-")      # «-Z» = hacia abajo
        d = O._direction(st, s["dir"][1:] if back else s["dir"])[1]
        d = tuple(-x for x in d) if back else d
        got = _sides(normals, d)
        if got is None:
            raise ValueError("Hacia ahí no puede entrar: una cara de la otra pieza se lo impide")
        if not got[0]:
            raise ValueError("Hacia ahí las piezas solo apoyan: no hay paredes que separar")
        walls = got[0]
    else:
        ways = _ways(normals)
        if not ways:
            raise ValueError("No se ve cómo entra una pieza en la otra: elige hacia dónde entra")
        ways.sort(key=lambda w: -_dot(w[0], [q - p for p, q in zip(O.center(a.shape, a.volume()), O.center(b.shape, b.volume()))]))
        d, walls, seats = ways[0]
        if len(ways) > 2 or len(ways) == 2 and (seats or abs(abs(_dot(ways[0][0], ways[1][0])) - 1) > 1e-9):
            raise ValueError("Podría entrar por más de un sitio: elige hacia dónde entra")
    if gap:
        a = _thinner(st, fid, a, walls, gap)
    marks = {f"{fid}/wall"}
    if s["lead"]:
        a = _entry(fid, a, walls if not gap else None, marks, d, s["lead"], s["angle"])
    st.body = a


def _thinner(st: O.State, fid: str, a: O.Body, walls: list[int], gap: float) -> O.Body:
    no = ValueError(f"No cabe una holgura de {gap:g} mm en esas paredes".replace(".", ","))
    try:
        mk = BRepOffset_MakeOffset()
        mk.Initialize(a.shape, 0.0, 1e-5, BRepOffset_Mode.BRepOffset_Skin, False, False, GeomAbs_JoinType.GeomAbs_Intersection, False, False)
        for i in walls:
            mk.SetOffsetOnFace(TopoDS.Face(a.map.FindKey(i + 1)), -gap)
        mk.MakeOffsetShape()
        shape = mk.Shape() if mk.IsDone() else None
    except Exception:                                          # noqa: BLE001 - StdFail, Standard_Failure
        shape = None
    if shape is None or shape.IsNull():
        raise no
    solids = O.subshapes(shape, O.SOLID)
    if not solids:
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        shells = O.subshapes(shape, O.TopAbs_ShapeEnum.TopAbs_SHELL)
        if len(shells) != 1:
            raise no
        shape = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shells[0])).Solid()
    new = O.Body(shape)
    for i, (f, ns) in enumerate(a.faces()):
        for g in O.items(mk.Generated(f)) or O.items(mk.Modified(f)) or [f]:
            new.tag(g, [*ns, f"{fid}/wall"] if i in walls else ns)
    if new.volume() < 0:
        new = O._turned(new)
    skin = sum(a.area(i)[0] for i in walls) * gap
    if not new.ok() or not all(new.names) or not 0.3 * skin < a.volume() - new.volume() < 3 * skin:
        raise no
    # cada pared, a su distancia de donde estaba
    was = O._compound([a.map.FindKey(i + 1) for i in walls])
    now = [f for f, ns in new.faces() if f"{fid}/wall" in ns]
    if len(now) < len(walls) or abs(O.BRepExtrema_DistShapeShape(was, O._compound(now)).Value() - gap) > 1e-5:
        raise no
    return new


def _middle(e) -> tuple:
    c = O.curve(e)
    return O._xyz(c.Value((c.FirstParameter() + c.LastParameter()) / 2))


def _entry(fid: str, a: O.Body, walls, marks: set, d, lead: float, angle: float) -> O.Body:
    """La entrada: en cada arista de la boca, un chaflán largo por la pared y de pocos grados."""
    side = set(walls) if walls is not None else {i for i, ns in enumerate(a.names) if marks & set(ns)}
    look = {}

    def front(i):
        if i not in look:
            f = TopoDS.Face(a.map.FindKey(i + 1))
            look[i] = O.surface(f).GetType() == O.ST.GeomAbs_Plane and all(_dot(n, d) > 1 - 1e-9 for n in _normals(f))
        return look[i]
    rims = [(e, i if i in side else j) for e, i, j in a.edges() if (i in side) != (j in side) and front(j if i in side else i)]
    # la boca está al final de la pared; en el fondo de un hueco, la pared empieza
    rims = [(e, i) for e, i in rims if _dot(_middle(e), d) > _dot(a.area(i)[1], d)]
    if not rims:
        raise ValueError("No hay una boca recta en la que hacer la entrada")
    no = ValueError(f"No cabe una entrada de {lead:g} mm en esas paredes: hazla más corta".replace(".", ","))
    try:
        mk = BRepFilletAPI_MakeChamfer(a.shape)
        for e, i in rims:
            if not mk.Contour(e):
                mk.Add(lead, lead * math.tan(math.radians(angle)), e, TopoDS.Face(a.map.FindKey(i + 1)))
        mk.Build()
        done = mk.IsDone()
    except Exception:                                          # noqa: BLE001 - StdFail, Standard_Failure
        done = False
    if not done:
        raise no
    new = O.carry(a, mk, mk.Shape())
    for k in ([e for e, _ in rims], O.subshapes(a.shape, O.VERTEX)):
        for x in k:
            for g in O.items(mk.Generated(x)):
                new.tag(g, [f"{fid}/entry"])
    if not new.ok() or not all(new.names) or new.volume() >= a.volume():
        raise no
    return new
