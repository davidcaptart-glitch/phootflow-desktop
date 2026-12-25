"""Partir un cuerpo por un plano (`forms.doc`, operación `split`). Solo en el proceso de OCCT.

El lado hacia el que mira el plano es un cuerpo nuevo, que se llama como la operación; el otro sigue siendo el de antes. Con `keep` se queda solo uno.
"""
from __future__ import annotations

import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.GC import GC_MakeArcOfCircle
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import pegs as PG
from .occt_gear import plane_frame


def op_split(st: O.State, s: dict) -> None:
    old, fid = st.body, s["id"]
    if old is None:
        raise ValueError("No hay nada que partir")
    fr = plane_frame(st, s["plane"], s["offset"])
    side = lambda p: sum((a - o) * n for a, o, n in zip(p, fr.o, fr.n))  # noqa: E731
    c = O.center(old.shape, old.volume())
    mid = [sum((a - o) * u for a, o, u in zip(c, fr.o, v)) for v in (fr.x, fr.y)]
    r = 2 * O._reach(old.shape)
    tool = BRepBuilderAPI_MakeFace(fr.plane(), mid[0] - r, mid[0] + r, mid[1] - r, mid[1] + r).Face()
    a, b = O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
    a.Append(old.shape)
    b.Append(tool)
    mk = BRepAlgoAPI_Splitter()
    mk.SetArguments(a)
    mk.SetTools(b)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido partir el cuerpo por ahí")
    sides: dict[bool, list] = {True: [], False: []}
    for x in O.subshapes(mk.Shape(), O.SOLID):                 # el centro de un trozo cae en su lado
        sides[side(O.center(x, O.volume(x))) > 0].append(x)
    if not sides[True] or not sides[False]:
        raise ValueError("El plano no corta el cuerpo: pasa por fuera")
    made = {}
    for front, xs in sides.items():
        new = O.Body(xs[0] if len(xs) == 1 else O._compound(xs))
        for f, ns in old.faces():
            for g in O.items(mk.Modified(f)) or [f]:
                new.tag(g, ns)
        for g in O.items(mk.Modified(tool)) or [tool]:
            new.tag(g, [f"{fid}/cut"])
        new.marks = []
        made[front] = new
    v = old.volume()
    if abs(made[True].volume() + made[False].volume() - v) > 1e-6 * v or not all(x.ok() and all(x.names) for x in made.values()):
        raise ValueError("El motor no sabe partir este cuerpo por ahí: los trozos no cuadran con él")
    was = len(O.subshapes(old.shape, O.SOLID))
    for front, xs in sides.items():
        if len(xs) > was and not s["pieces"] and s["keep"] in ("both", "front" if front else "back"):
            raise ValueError(f"De un lado salen {len(xs)} trozos sueltos. Si es lo que quieres, marca «Aceptar trozos sueltos»")
    if s["pegs"]:
        (_tailed if s["pegs"]["kind"] == "dovetail" else _joined)(st, s, fr, made)
    k = st.focus
    if s["keep"] != "both":
        st.body = made[s["keep"] == "front"]
        return
    st.body = made[False]
    st.bodies[fid] = made[True]
    st.threads[fid] = [dict(m) for m in st.marks]              # cada rosca es de quien conserve su pared (`threads`)
    _hand_over(st, k, fid, made, side)


def _rings(b: O.Body, fid: str, fr: O.Frame) -> list:
    """El borde de la sección, en medidas de su plano."""
    from OCP.BRepTools import BRepTools_WireExplorer
    out = []
    for f, ns in b.faces():
        if f"{fid}/cut" not in ns:
            continue
        for w in O.subshapes(f, O.TopAbs_ShapeEnum.TopAbs_WIRE):
            ring, ex = [], BRepTools_WireExplorer(TopoDS.Wire(w), TopoDS.Face(f))
            while ex.More():
                e = ex.Current()
                c = O.curve(e)
                n = 1 if c.GetType() == O.CT.GeomAbs_Line else 32
                a, z = c.FirstParameter(), c.LastParameter()
                ts = [a + (z - a) * i / n for i in range(n)]
                if e.Orientation() == O.TopAbs_Orientation.TopAbs_REVERSED:
                    ts = [z - (z - a) * i / n for i in range(n)]
                for t in ts:
                    w3 = [p - o for p, o in zip(O._xyz(c.Value(t)), fr.o)]
                    ring.append((sum(p * q for p, q in zip(w3, fr.x)), sum(p * q for p, q in zip(w3, fr.y))))
                ex.Next()
            out.append(ring)
    return out


def _peg(st: O.State, name: str, fr: O.Frame, kind: str, r: float, flat: float, h: float, tip: float) -> O.Body:
    """Un cilindro de `h` mm hacia donde mira `fr`, con un lado plano a `flat` del eje; `tip` = lo que se achaflana la punta."""
    if kind == "flat":
        y = math.sqrt(r * r - flat * flat)
        a, b = fr.pt((flat, y)), fr.pt((flat, -y))
        es = [("round", BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(a, fr.pt((-r, 0)), b).Value()).Edge()), ("flat", BRepBuilderAPI_MakeEdge(b, a).Edge())]
    else:
        es = [("round", BRepBuilderAPI_MakeEdge(O.gp_Circ(fr.axis((0, 0)), r)).Edge())]
    w, made = BRepBuilderAPI_MakeWire(), []
    for k, e in es:
        w.Add(e)
        made.append((k, w.Edge()))
    b = O.prism(name, BRepBuilderAPI_MakeFace(fr.plane(), w.Wire(), True).Face(), made, fr.vec(h), st.kin, {})
    if tip:
        end = next(i for i, ns in enumerate(b.names) if f"{name}/end" in ns)
        mk = O.BRepFilletAPI_MakeChamfer(b.shape)
        rim = [e for e, i, j in b.edges() if end in (i, j)]
        for e in rim:
            mk.Add(tip, e)
        mk.Build()
        new = O.carry(b, mk, mk.Shape())
        for e in rim:
            for g in O.items(mk.Generated(e)):
                new.tag(g, [f"{name}/tip"])
        b = new
    return b


def _tail(st: O.State, name: str, at: O.Frame, half: float, wide: float, h: float, long: float) -> O.Body:
    """La cola de milano, de largo sobrado: en `at`, x = a lo ancho y n = hacia dentro; desliza por y."""
    f = O.Frame(tuple(o - c * long for o, c in zip(at.o, at.y)), at.x, at.y)      # se dibuja de canto; aquí la «y» es −n
    ps = [f.pt((x, y)) for x, y in ((-half, 0), (half, 0), (wide, -h), (-wide, -h))]
    w, made = BRepBuilderAPI_MakeWire(), []
    for k, a, b in (("neck", 0, 1), ("right", 1, 2), ("end", 2, 3), ("left", 3, 0)):
        w.Add(BRepBuilderAPI_MakeEdge(ps[a], ps[b]).Edge())
        made.append((k, w.Edge()))
    b = O.prism(name, BRepBuilderAPI_MakeFace(f.plane(), w.Wire(), True).Face(), made, f.vec(2 * long), st.kin, {})
    return O._turned(b) if b.volume() < 0 else b


def _outline(at: O.Frame, half: float, wide: float, h: float) -> list:
    """El borde de la cola en mitad de la pieza, sin el cuello."""
    q = [at.pt((x, 0), y) for x, y in ((half, 0), (wide, h), (-wide, h), (-half, 0))]
    return [BRepBuilderAPI_MakeEdge(a, b).Edge() for a, b in zip(q, q[1:])]


def _tailed(st: O.State, s: dict, fr: O.Frame, made: dict) -> None:
    """Colas de milano: salen del material del otro trozo, así que montadas dejan la pieza como estaba, salvo la holgura."""
    fid, p, gap = s["id"], s["pegs"], s["pegs"]["gap"]
    front = p["on"] == "back"
    host, other = made[front], made[not front]
    rings = _rings(host, fid, fr)
    skin = O._compound([f for f, ns in host.faces() if f"{fid}/cut" not in ns])
    n = fr.n if front else tuple(-c for c in fr.n)
    long = 2 * O._reach(host.shape) + 1
    tan, cos = math.tan(math.radians(p["angle"])), math.cos(math.radians(p["angle"]))
    asked = any(p[k] is not None for k in ("diameter", "depth", "at", "count"))
    best = None
    for t in PG.tails(p, rings, PG.field(rings)):
        w, h, half = math.radians(t["dir"]), t["depth"], t["diameter"] / 2
        slide = [fr.x[i] * math.cos(w) + fr.y[i] * math.sin(w) for i in range(3)]
        x = (slide[1] * n[2] - slide[2] * n[1], slide[2] * n[0] - slide[0] * n[2], slide[0] * n[1] - slide[1] * n[0])
        spots = [O.Frame(O._xyz(fr.pt(q)), x, n) for q in t["at"]]
        hole = (half + gap / cos, half + gap / cos + (h + gap) * tan, h + gap)
        wall, look = math.inf, BRepClass3d_SolidClassifier(host.shape)
        lines = [_outline(a, *hole) for a in spots]
        for a in spots:
            for q in ((hole[0], 1e-3), (-hole[0], 1e-3), (hole[1], hole[2]), (-hole[1], hole[2])):
                look.Perform(a.pt((q[0], 0), q[1]), 1e-7)
                if look.State() != O.TopAbs_State.TopAbs_IN:
                    wall = -1.0
        for i, es in enumerate(lines):
            for e in es:                                       # de arriba (el corte) no cuenta: solo la piel de la pieza y las otras colas
                wall = min(wall, O.BRepExtrema_DistShapeShape(e, skin).Value(), *(O.BRepExtrema_DistShapeShape(e, g).Value() for m in lines[:i] for g in m))
        if wall > 1e-6 and (best is None or wall > best[0] + 1e-9):
            best = (wall, t, spots, half, h, hole)
        if wall >= PG.WALL - 1e-6:
            break
    if best is None or not asked and best[0] < PG.WALL / 2:
        raise ValueError("No cabe una cola de milano en esa sección" + (": hazla más pequeña, pon menos o parte por otro sitio" if asked else ": usa clavijas o parte por otro sitio"))
    wall, t, spots, half, h, hole = best
    if wall < PG.WALL - 1e-6:
        st.notes.append(f"Alrededor del encaje quedan {PG.mm(wall)} mm de pared: es poco y se puede romper")
    v0, v1 = host.volume(), other.volume()
    holes = [_tail(st, f"{fid}/hole{i}", a, *hole, long) for i, a in enumerate(spots, 1)]
    keys = [O._boolean(O.BRepAlgoAPI_Common, _tail(st, f"{fid}/peg{i}", a, half, half + h * tan, h, long), [host]) for i, a in enumerate(spots, 1)]
    if any(len(O.subshapes(b.shape, O.SOLID)) != 1 for b in keys):
        raise ValueError("Una cola de milano no puede deslizar por ahí: la pieza tiene huecos en su camino. Cambia hacia dónde desliza o usa clavijas")
    gone = sum(O._common(host, b) for b in holes)
    made[front] = O._boolean(O.BRepAlgoAPI_Cut, host, holes)
    made[not front] = O.unify(O._boolean(O.BRepAlgoAPI_Fuse, other, keys))
    if len(O.subshapes(made[front].shape, O.SOLID)) > len(O.subshapes(host.shape, O.SOLID)):
        raise ValueError("Esa cola de milano parte la pieza en dos: hazla menos profunda")
    if abs(v0 - gone - made[front].volume()) > 1e-6 * v0 or abs(v1 + sum(b.volume() for b in keys) - made[not front].volume()) > 1e-6 * v1 \
            or not all(x.ok() and all(x.names) for x in made.values()):
        raise ValueError("El motor no sabe hacer el encaje en ese corte")
    st.pegs[fid] = {**t, "count": len(t["at"]), "gap": gap, "wall": wall, "thin": wall < PG.WALL - 1e-6, "on": p["on"]}


def _joined(st: O.State, s: dict, fr: O.Frame, made: dict) -> None:
    """Las clavijas en un trozo y sus agujeros en el otro."""
    fid, p, gap = s["id"], s["pegs"], s["pegs"]["gap"]
    front = p["on"] == "back"                                  # el que lleva los agujeros es el de delante
    rings = _rings(made[front], fid, fr)
    spots = PG.field(rings)
    host = made[front]
    skin = O._compound([f for f, ns in host.faces() if f"{fid}/cut" not in ns])
    way = O.Frame(fr.o, fr.x, fr.n) if front else O.Frame(fr.o, tuple(-c for c in fr.x), tuple(-c for c in fr.n))      # hacia dentro del que los lleva
    asked = p["diameter"] is not None or p["depth"] is not None or p["at"] is not None
    best = None
    for t in PG.tries(p, spots):
        r, h = t["diameter"] / 2, t["depth"]
        holes = []
        for i, (x, y) in enumerate(t["at"], 1):
            at = O.Frame(O._xyz(fr.pt((x, y))), way.x, way.n)
            holes.append((at, _peg(st, f"{fid}/hole{i}", at, t["kind"], r + gap, PG.FLAT * r + gap, h + gap, 0)))
        # dentro del todo: no asoma por ningún lado
        if any(abs(O._common(host, b) / b.volume() - 1) > 1e-6 for _, b in holes):
            continue
        wall = min(O.BRepExtrema_DistShapeShape(b.shape, skin).Value() for _, b in holes)
        near = min((O.BRepExtrema_DistShapeShape(a.shape, b.shape).Value() for i, (_, a) in enumerate(holes) for _, b in holes[:i]), default=wall)
        wall = min(wall, near)
        if best is None or wall > best[0] + 1e-9:
            best = (wall, t, holes)
        if wall >= PG.WALL - 1e-6:
            break
    if best is None or best[0] < 1e-6 or not asked and best[0] < PG.WALL / 2:
        what = f"de Ø {PG.mm(p['diameter'])} mm " if p["diameter"] else ""
        raise ValueError(f"No cabe un encaje {what}en esa sección" + (": hazlo más pequeño, pon menos o parte por otro sitio" if asked or p["count"] else ": parte por otro sitio"))
    wall, t, holes = best
    if wall < PG.WALL - 1e-6:
        st.notes.append(f"Alrededor del encaje quedan {PG.mm(wall)} mm de pared: es poco y se puede romper")
    r, h = t["diameter"] / 2, t["depth"]
    pegs = [_peg(st, f"{fid}/peg{i}", at, t["kind"], r, PG.FLAT * r, h, min(1.0, r / 4, h / 4)) for i, (at, _) in enumerate(holes, 1)]
    other = made[not front]
    v0, v1 = host.volume(), other.volume()
    made[front] = O._boolean(O.BRepAlgoAPI_Cut, host, [b for _, b in holes])
    made[not front] = O._boolean(O.BRepAlgoAPI_Fuse, other, pegs)
    if abs(v0 - made[front].volume() - sum(b.volume() for _, b in holes)) > 1e-6 * v0 or abs(made[not front].volume() - v1 - sum(b.volume() for b in pegs)) > 1e-6 * v1 \
            or not all(x.ok() and all(x.names) for x in made.values()):
        raise ValueError("El motor no sabe hacer el encaje en ese corte")
    st.pegs[fid] = {**t, "count": len(t["at"]), "gap": gap, "wall": wall, "thin": wall < PG.WALL - 1e-6, "on": p["on"]}


def _hand_over(st: O.State, k: str, fid: str, made: dict, side) -> None:
    """Lo que solo queda en el trozo nuevo pasa a ser suyo: sus operaciones, y lo que lleva encima."""
    has = {front: {n.split("/", 1)[0] for ns in b.names for n in ns} for front, b in made.items()}
    for op, home in list(st.home.items()):
        if home == k and op != k and op in has[True] and op not in has[False]:
            st.home[op] = fid
    st.home[fid] = fid
    for op, g in list(st.gems.items()):
        if g["body"] == k and g["at"] and all(side(x["o"]) > 0 for x in g["at"]):
            st.gems[op] = {**g, "body": fid}
    for op, r in list(st.reliefs.items()):
        if r["body"] == k and side(r["frame"]["o"]) > 0:
            st.reliefs[op] = {**r, "body": fid}
    for op, h in list(st.helpers.items()):
        if h["body"] == k and side(h["c"]) > 0:
            st.helpers[op] = {**h, "body": fid}
